"""Local dashboard API, independent of business processes; standard library only."""

from __future__ import annotations

import copy
import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Callable
from urllib.parse import unquote

from travel2pc.shared.config import DEFAULT_URLS, FAULT_POINTS, NAMES
from travel2pc.shared.contracts import (
    ApiError,
    LifecycleError,
    LifecycleManager,
    UpstreamError,
)
from travel2pc.shared.rpc import rpc_transport

from .load import LoadManager


def text_field(data: dict, key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value or len(value) > 128:
        raise ApiError(400, 'invalid_input', f'{key} must be a nonempty string, max 128 characters')
    return value


def normalized_transaction(row: dict) -> dict:
    row = copy.deepcopy(row)
    for key in ('payload', 'ack'):
        if isinstance(row.get(key), str):
            row[key] = json.loads(row[key])
    if not isinstance(row.get('payload'), dict) or not isinstance(row.get('ack'), list):
        raise ValueError('Invalid transaction payload/ack')
    if len(set(row['ack'])) != len(row['ack']) or any(
        name not in ('airline', 'hotel') for name in row['ack']
    ):
        raise ValueError('Invalid participant ACK')
    if row.get('state') not in ('ACTIVE', 'PREPARING', 'COMMITTED', 'ABORTED'):
        raise ValueError('Invalid transaction state')
    row['complete'] = set(row['ack']) == {'airline', 'hotel'}
    return row


class DashboardAPI:
    def __init__(
        self,
        urls: dict | None = None,
        transport: Callable = rpc_transport,
        manager: LifecycleManager | None = None,
    ) -> None:
        self.urls = dict(DEFAULT_URLS if urls is None else urls)
        if set(self.urls) != set(NAMES):
            raise ValueError('Exactly three fixed services required')
        self.transport = transport
        self.cache: dict[str, dict] = {}
        self.node_locks = {name: threading.Lock() for name in NAMES}
        self.manager = manager
        self._load = LoadManager(lambda data: self.book(data))

    @property
    def loads(self) -> dict:
        return self._load.loads

    @property
    def active_load(self) -> str | None:
        return self._load.active_load

    def start_load(self, data: dict) -> dict:
        return self._load.start_load(data)

    def load_status(self, run_id: str) -> dict:
        return self._load.load_status(run_id)

    def _call(self, name: str, action: str, data: dict, deadline: float) -> dict:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise UpstreamError('timeout', 'Upstream deadline exceeded')
        return self.transport(self.urls[name], action, data, timeout=remaining)

    def _node(self, name: str) -> dict:
        with self.node_locks[name]:
            deadline = time.monotonic() + 2
            try:
                health = self._call(name, 'health', {}, deadline)
                expected_role = 'coordinator' if name == 'coordinator' else 'participant'
                if health.get('ok') is not True or health.get('role') != expected_role:
                    raise UpstreamError('protocol_error', 'Unexpected service health/role')
                snapshot = copy.deepcopy(self._call(name, 'snapshot', {}, deadline))
                required = (
                    ('transactions', 'events')
                    if name == 'coordinator'
                    else ('inventory', 'reservations', 'locks', 'events')
                )
                if any(not isinstance(snapshot.get(key), list) for key in required):
                    raise ValueError('Invalid snapshot lists')
                if any(not isinstance(row, dict) for key in required for row in snapshot[key]):
                    raise ValueError('Invalid snapshot rows')
                if name == 'coordinator':
                    snapshot['transactions'] = [
                        normalized_transaction(row) for row in snapshot['transactions']
                    ]
                result = {
                    'health': health,
                    'snapshot': snapshot,
                    'last_success_at': datetime.now(timezone.utc).isoformat(),
                    'stale': False,
                    'error': None,
                }
                self.cache[name] = copy.deepcopy(result)
            except (UpstreamError, ValueError, TypeError, KeyError) as exc:
                result = copy.deepcopy(
                    self.cache.get(
                        name, {'health': None, 'snapshot': None, 'last_success_at': None}
                    )
                )
                result.update(
                    stale=True,
                    error={
                        'code': exc.code if isinstance(exc, UpstreamError) else 'protocol_error',
                        'message': str(exc),
                    },
                )
            result['lifecycle'] = {'state': 'unmanaged', 'managed': False}
            result['url'] = self.urls[name]
            return result

    def overview(self) -> dict:
        with ThreadPoolExecutor(max_workers=3) as pool:
            nodes = dict(zip(NAMES, pool.map(self._node, NAMES)))
        if self.manager is not None:
            try:
                lifecycle = self.manager.snapshot()
                for name in NAMES:
                    if not isinstance(lifecycle[name], dict):
                        raise ValueError('Invalid lifecycle record')
                for name in NAMES:
                    nodes[name]['lifecycle'] = copy.deepcopy(lifecycle[name])
            except Exception as exc:
                for node in nodes.values():
                    node['lifecycle'] = {
                        'state': 'failed',
                        'managed': False,
                        'error': str(exc),
                        'pid': None,
                    }
        return {'nodes': nodes}

    def transaction(self, tx: str) -> dict:
        text_field({'tx': tx}, 'tx')
        nodes = self.overview()['nodes']
        transaction = None
        for name, node in nodes.items():
            snap = node['snapshot']
            if snap is None:
                continue
            keys = (
                ('transactions', 'events')
                if name == 'coordinator'
                else ('reservations', 'locks', 'events')
            )
            for key in keys:
                snap[key] = [row for row in snap[key] if row.get('tx') == tx]
            if name == 'coordinator' and snap['transactions']:
                transaction = snap['transactions'][0]
        result = {'tx': tx, 'transaction': transaction, 'nodes': nodes}
        if nodes['coordinator']['stale']:
            error = nodes['coordinator']['error']
            raise ApiError(
                504 if error['code'] == 'timeout' else 502,
                error['code'],
                error['message'],
                **result,
            )
        if transaction is None:
            raise ApiError(404, 'not_found', 'Unknown transaction', **result)
        return result

    def book(self, data: dict) -> dict:
        payload = {key: text_field(data, key) for key in ('token', 'airline', 'hotel')}
        deadline = time.monotonic() + 30
        tx = None
        try:
            begun = self._call('coordinator', 'begin', payload, deadline)
            tx = begun['tx']
            result = normalized_transaction(self._call('coordinator', 'end', {'tx': tx}, deadline))
            return result
        except UpstreamError as exc:
            if (
                exc.code == 'rpc_error'
                and str(exc) == 'Idempotency token reused with different payload'
            ):
                raise ApiError(409, 'token_conflict', str(exc), token=payload['token']) from exc
            raise ApiError(
                504 if exc.code == 'timeout' else 502,
                exc.code,
                str(exc),
                token=payload['token'],
                payload={k: payload[k] for k in ('airline', 'hotel')},
                tx=tx,
                outcome_unknown=True,
            ) from exc

        except (KeyError, ValueError, TypeError) as exc:
            raise ApiError(
                502,
                'protocol_error',
                str(exc),
                token=payload['token'],
                payload={k: payload[k] for k in ('airline', 'hotel')},
                tx=tx,
                outcome_unknown=True,
            ) from exc

    def fault(self, data: dict) -> dict:
        name = data.get('service')
        if not isinstance(name, str) or name not in NAMES:
            raise ApiError(404, 'not_found', 'Unknown service')
        point, mode, seconds = data.get('point'), data.get('mode'), data.get('seconds', 3)
        if point not in FAULT_POINTS[name] or mode not in ('crash', 'delay'):
            raise ApiError(400, 'invalid_input', 'Invalid fault point or mode for service')
        if (
            type(seconds) not in (int, float)
            or not math.isfinite(seconds)
            or not 0 <= seconds <= 30
        ):
            raise ApiError(400, 'invalid_input', 'seconds must be finite, 0..30')
        try:
            return self._call(
                name,
                'fault',
                {'point': point, 'mode': mode, 'seconds': seconds},
                time.monotonic() + 2,
            )
        except UpstreamError as exc:
            raise ApiError(504 if exc.code == 'timeout' else 502, exc.code, str(exc)) from exc

    def service(self, name: str, action: str) -> dict:
        if name not in NAMES or action not in ('start', 'stop', 'restart'):
            raise ApiError(404, 'not_found', 'Unknown service/action')
        if self.manager is None:
            raise ApiError(503, 'lifecycle_unavailable', 'Lifecycle manager is not connected')
        try:
            result = self.manager.control(name, action)
            if not isinstance(result, dict):
                raise ValueError('Invalid lifecycle result')
            return result
        except LifecycleError:
            raise
        except Exception as exc:
            raise ApiError(503, 'lifecycle_unavailable', str(exc)) from exc

    def dispatch(self, method: str, path: str, data: dict) -> tuple[int, dict]:
        if method == 'GET' and path == '/api/overview':
            return 200, self.overview()
        if method == 'GET' and path.startswith('/api/transactions/'):
            return 200, self.transaction(unquote(path.removeprefix('/api/transactions/')))
        if method == 'POST' and path == '/api/bookings':
            return 200, self.book(data)
        if method == 'POST' and path == '/api/faults':
            return 200, self.fault(data)
        if method == 'POST' and path.startswith('/api/services/'):
            parts = path.split('/')
            if len(parts) == 5:
                return 200, self.service(parts[3], parts[4])
        if method == 'POST' and path == '/api/load':
            return 202, self.start_load(data)
        if method == 'GET' and path.startswith('/api/load/'):
            return 200, self.load_status(path.removeprefix('/api/load/'))
        raise ApiError(404, 'not_found', 'Unknown API route')
