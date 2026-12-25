"""Single coordinator, durable decisions, idempotent replay and ACK tracking."""

import json
import threading
import uuid
from pathlib import Path
from typing import Callable

from travel2pc.shared.database import EVENTS, db, event
from travel2pc.shared.rpc import RpcError, rpc

from .recovery import abort_undecided, deliver_decision


class Coordinator:
    def __init__(
        self,
        path: str | Path,
        participants: dict[str, str],
        hook: Callable[[str], None] = lambda point: None,
    ) -> None:
        self.path = Path(path)
        self.participants = participants
        self.hook = hook
        self.mutex = threading.RLock()
        with db(path) as c:
            c.execute(EVENTS)
            c.execute(
                'CREATE TABLE IF NOT EXISTS transactions(tx TEXT PRIMARY KEY, token TEXT UNIQUE, payload TEXT, state TEXT, ack TEXT)'
            )
            abort_undecided(c)

    def read(self, tx: str) -> dict:
        with db(self.path) as c:
            row = c.execute('SELECT * FROM transactions WHERE tx=?', (tx,)).fetchone()
            if not row:
                raise ValueError('Unknown transaction')
            result = dict(row)
            result['ack'] = json.loads(result['ack'])
            result['payload'] = json.loads(result['payload'])
            result['complete'] = len(result['ack']) == len(self.participants)
            return result

    def decision(self, tx: str, state: str) -> None:
        with db(self.path) as c:
            c.execute('UPDATE transactions SET state=? WHERE tx=?', (state, tx))
            event(c, tx, state)

    def deliver(self, tx: str) -> dict:
        r = self.read(tx)
        if r['state'] not in ('COMMITTED', 'ABORTED'):
            return r
        deliver_decision(self.path, self.participants, r, self.hook)
        return self.read(tx)

    def recover(self) -> None:
        with self.mutex:
            with db(self.path) as c:
                ids = [
                    r[0]
                    for r in c.execute(
                        "SELECT tx FROM transactions WHERE state IN ('COMMITTED','ABORTED')"
                    )
                ]
            for tx in ids:
                if not self.read(tx)['complete']:
                    self.deliver(tx)

    def begin_transaction(self, d: dict) -> dict:
        """Một token gắn với đúng một payload và một mã giao dịch."""
        token = d.get('token')
        payload = {name: d.get(name, 'DEFAULT') for name in self.participants}
        if not isinstance(token, str) or not token or len(token) > 128:
            raise ValueError('token required, max 128 characters')
        if any(not isinstance(v, str) or not v or len(v) > 128 for v in payload.values()):
            raise ValueError('Invalid resource')
        encoded = json.dumps(payload, sort_keys=True)
        with db(self.path) as c:
            old = c.execute('SELECT * FROM transactions WHERE token=?', (token,)).fetchone()
            if old:
                if old['payload'] != encoded:
                    raise ValueError('Idempotency token reused with different payload')
                tx = old['tx']
            else:
                tx = str(uuid.uuid4())
                c.execute(
                    'INSERT INTO transactions VALUES (?,?,?,?,?)',
                    (tx, token, encoded, 'ACTIVE', '[]'),
                )
                event(c, tx, 'ACTIVE')
        return self.read(tx)

    def end_transaction(self, tx: str) -> dict:
        """Giữ mutex từ lúc kiểm tra quyết định tới khi gửi xong pha 2."""
        with self.mutex:
            r = self.read(tx)
            if r['state'] in ('COMMITTED', 'ABORTED'):
                return self.deliver(tx)
            self.decision(tx, 'PREPARING')
            votes = []
            for name, url in self.participants.items():
                try:
                    votes.append(
                        rpc(url, 'prepare', {'tx': tx, 'resource': r['payload'][name]})['vote']
                    )
                except RpcError:
                    votes.append(False)
            self.hook('after_votes')
            self.decision(tx, 'COMMITTED' if all(votes) else 'ABORTED')
            self.hook('after_decision')
            return self.deliver(tx)

    def abort(self, tx: str) -> dict:
        with self.mutex:
            if self.read(tx)['state'] not in ('COMMITTED', 'ABORTED'):
                self.decision(tx, 'ABORTED')
            return self.deliver(tx)

    def handle(self, action: str, d: dict) -> dict:
        if action == 'snapshot':
            with db(self.path) as c:
                return {
                    'transactions': [dict(r) for r in c.execute('SELECT * FROM transactions')],
                    'events': [dict(r) for r in c.execute('SELECT * FROM events')],
                }
        if action == 'begin':
            return self.begin_transaction(d)
        tx = d.get('tx')
        if action == 'status':
            return self.read(tx)
        if action == 'end':
            return self.end_transaction(tx)
        if action == 'abort':
            return self.abort(tx)
        raise ValueError('Unknown coordinator action')
