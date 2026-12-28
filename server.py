"""Máy chủ RPC hỗ trợ mô phỏng lỗi một lần khi bật --enable-chaos."""

import argparse
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler

from travel2pc.chaos.faults import FaultInjector
from travel2pc.coordinator.service import Coordinator
from travel2pc.resources.participant import Participant
from travel2pc.shared.config import DEFAULT_URLS, HOST
from travel2pc.shared.rpc import LoopbackHTTPServer


def watch_parent(server):
    """Chỉ tiến trình cha giữ đầu ghi của đường ống. Khi cha dừng đột ngột, hệ điều hành đóng đầu ghi."""
    try:
        os.read(0, 1)
    finally:
        server.shutdown()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument('role', choices=['coordinator', 'participant'])
    p.add_argument('--port', type=int, required=True)
    p.add_argument('--db', required=True)
    p.add_argument(
        '--coordinator', default=DEFAULT_URLS['coordinator'], help='Coordinator URL for RM recovery'
    )
    p.add_argument('--airline', default=DEFAULT_URLS['airline'])
    p.add_argument('--hotel', default=DEFAULT_URLS['hotel'])
    p.add_argument('--capacity', type=int, default=5)
    p.add_argument('--enable-chaos', action='store_true')
    p.add_argument('--watch-parent', action='store_true', help=argparse.SUPPRESS)
    a = p.parse_args()
    faults = FaultInjector(a.enable_chaos)
    hook = faults.trigger
    app = (
        Coordinator(a.db, {'airline': a.airline, 'hotel': a.hotel}, hook)
        if a.role == 'coordinator'
        else Participant(a.db, a.capacity)
    )

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if size > 65536:
                    raise ValueError('Request too large')
                d = json.loads(self.rfile.read(size))
                action = self.path.strip('/')
                if not isinstance(d, dict):
                    raise ValueError('JSON object required')
                if action == 'health':
                    out = {'ok': True, 'role': a.role, 'pid': os.getpid()}
                elif action == 'fault':
                    out = faults.arm(d)
                else:
                    hook('before_' + action)
                    out = app.handle(action, d)
                    hook('after_' + action)
            except Exception as exc:
                out = {'error': str(exc)}
            b = json.dumps(out).encode()
            try:
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(b)))
                self.end_headers()
                self.wfile.write(b)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args):
            pass

    with LoopbackHTTPServer((HOST, a.port), Handler) as server:
        if a.watch_parent:
            threading.Thread(target=watch_parent, args=(server,), daemon=True).start()
        # Chụp danh sách trước khi nhận prepare mới. RM sạch không cần chạy nền.
        pending = app.prepared_transactions() if isinstance(app, Participant) else set()

        def recovery(pending):
            while isinstance(app, Coordinator) or pending:
                try:
                    if isinstance(app, Coordinator):
                        app.recover()
                    else:
                        pending = app.recover(a.coordinator, pending)
                except Exception as exc:
                    print('Recovery error:', exc, flush=True)
                time.sleep(0.5)

        if isinstance(app, Coordinator) or pending:
            threading.Thread(target=recovery, args=(pending,), daemon=True).start()
        print(f'{a.role} listening on {HOST}:{a.port}', flush=True)
        server.serve_forever(poll_interval=0.1)


if __name__ == '__main__':
    main()
