"""CLI for transaction primitives, concurrent bookings and fault injection."""
import argparse
import json
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor

from common import rpc, RpcError


def book(url, token, airline='DEFAULT', hotel='DEFAULT'):
    """Keep the retry identity even when either RPC response is lost."""
    payload = {'airline': airline, 'hotel': hotel}
    tx = None
    try:
        begun = rpc(url, 'begin', {'token': token, **payload}, timeout=30)
        tx = begun['tx']
        return rpc(url, 'end', {'tx': tx}, timeout=30)
    except RpcError as exc:
        return {'error': str(exc), 'token': token, 'payload': payload, 'tx': tx,
                'outcome_unknown': True,
                'hint': 'Retry using the SAME token and payload or query status; do not assume abort.'}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['begin', 'end', 'abort', 'status', 'snapshot', 'book', 'load', 'fault'])
    p.add_argument('--url', default='http://127.0.0.1:8000')
    p.add_argument('--token')
    p.add_argument('--tx')
    p.add_argument('--airline', default='DEFAULT')
    p.add_argument('--hotel', default='DEFAULT')
    p.add_argument('--count', type=int, default=10)
    p.add_argument('--workers', type=int, default=4)
    p.add_argument('--point', default='after_prepare')
    p.add_argument('--mode', choices=['crash', 'delay'], default='crash')
    p.add_argument('--seconds', type=float, default=3)
    a = p.parse_args(argv)
    if a.action in ('book', 'begin') and (not a.token or len(a.token) > 128):
        p.error('--token is required (1..128 characters); reuse it for retries')
    if a.action == 'load' and not (1 <= a.count <= 50 and 1 <= a.workers <= 8):
        p.error('load requires count 1..50 and workers 1..8')
    try:
        if a.action == 'book':
            result = book(a.url, a.token, a.airline, a.hotel)
        elif a.action == 'load':
            tokens = [str(uuid.uuid4()) for _ in range(a.count)]
            # Written before any RPC; stdout remains one JSON result array.
            print(json.dumps({'requests': [{'token': token, 'airline': a.airline,
                                           'hotel': a.hotel} for token in tokens]}),
                  file=sys.stderr, flush=True)
            with ThreadPoolExecutor(max_workers=a.workers) as pool:
                result = list(pool.map(lambda token: book(a.url, token, a.airline, a.hotel), tokens))
        else:
            result = rpc(a.url, a.action, vars(a), timeout=30)
    except RpcError as exc:
        result = {'error': str(exc), 'token': a.token, 'tx': a.tx,
                  'payload': {'airline': a.airline, 'hotel': a.hotel},
                  'outcome_unknown': True,
                  'hint': 'Retry using the SAME token/payload; do not assume abort.'}
    print(json.dumps(result, ensure_ascii=True, indent=2), flush=True)
    rows = result if isinstance(result, list) else [result]
    return 1 if any('error' in row for row in rows) else 0


if __name__ == '__main__':
    raise SystemExit(main())
