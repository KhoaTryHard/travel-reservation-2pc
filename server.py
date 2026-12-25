"""RPC transport and explicit opt-in, one-shot chaos hooks for local demos."""

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from travel2pc.chaos.faults import FaultInjector
from travel2pc.coordinator.service import Coordinator
from travel2pc.resources.participant import Participant
from travel2pc.shared.config import DEFAULT_URLS, HOST


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument('role', choices=['coordinator', 'participant'])
    p.add_argument('--port', type=int, required=True)
    p.add_argument('--db', required=True)
    p.add_argument('--airline', default=DEFAULT_URLS['airline'])
    p.add_argument('--hotel', default=DEFAULT_URLS['hotel'])
    p.add_argument('--capacity', type=int, default=5)
    p.add_argument('--enable-chaos', action='store_true')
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
                    out = {'ok': True, 'role': a.role}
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

    if a.role == 'coordinator':

        def recovery():
            while True:
                try:
                    app.recover()
                except Exception as exc:
                    print('Recovery error:', exc, flush=True)
                time.sleep(0.5)

        threading.Thread(target=recovery, daemon=True).start()
    print(f'{a.role} listening on 127.0.0.1:{a.port}', flush=True)
    ThreadingHTTPServer((HOST, a.port), Handler).serve_forever()


if __name__ == '__main__':
    main()
