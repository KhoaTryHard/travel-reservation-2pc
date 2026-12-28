"""Kiểm tra RM đang ở PREPARED khi Coordinator chỉ trả lời truy vấn trạng thái."""

import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from service_ports import service_ports

from travel2pc.lifecycle.manager import ProcessManager
from travel2pc.resources.participant import Participant
from travel2pc.shared.rpc import RpcError, rpc


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / 'hotel.db'
        Participant(self.db).prepare('t', 'DEFAULT')
        self.rm = Participant(self.db)

    def test_unavailable_or_undecided_coordinator_keeps_lock(self):
        replies = [
            RpcError('timeout'),
            {'tx': 't', 'state': 'ACTIVE'},
            {'tx': 't', 'state': 'PREPARING'},
            {'tx': 'other', 'state': 'COMMITTED'},
        ]
        with patch('travel2pc.resources.participant.rpc', side_effect=replies):
            for _ in replies:
                self.assertEqual(self.rm.recover('http://coordinator', {'t'}), {'t'})
                snapshot = self.rm.handle('snapshot', {})
                self.assertEqual(snapshot['locks'][0]['tx'], 't')
                self.assertEqual(snapshot['inventory'][0]['available'], 5)

    def test_commit_replayed_while_waiting_for_status(self):
        def status(*args):
            Participant(self.db).commit('t')
            return {'tx': 't', 'state': 'COMMITTED'}

        with patch('travel2pc.resources.participant.rpc', side_effect=status):
            self.assertEqual(self.rm.recover('http://coordinator', {'t'}), set())
        snapshot = self.rm.handle('snapshot', {})
        self.assertEqual(snapshot['inventory'][0]['available'], 4)
        self.assertEqual(snapshot['locks'], [])
        self.assertEqual([e['state'] for e in snapshot['events']], ['PREPARED', 'COMMITTED'])

    def test_abort_then_late_replay_does_not_touch_new_reservation(self):
        reply = {'tx': 't', 'state': 'ABORTED'}
        with patch('travel2pc.resources.participant.rpc', return_value=reply):
            self.assertFalse(self.rm.recover('http://coordinator', {'t'}))
        self.assertTrue(self.rm.prepare('new', 'DEFAULT')['vote'])
        self.rm.abort('t')
        snapshot = self.rm.handle('snapshot', {})
        self.assertEqual(snapshot['inventory'][0]['available'], 5)
        self.assertEqual(snapshot['locks'][0]['tx'], 'new')

    def test_restarted_process_queries_custom_port_without_replay(self):
        # Máy chủ chỉ trả lời status để kiểm tra RM có tự hỏi quyết định hay không.
        queries = []

        class StatusOnly(BaseHTTPRequestHandler):
            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                queries.append((self.path, data))
                state = 'PREPARING' if len(queries) == 1 else 'COMMITTED'
                result = json.dumps({'tx': 't', 'state': state}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(result)

            def log_message(self, *args):
                pass

        ports = service_ports()
        with HTTPServer(('127.0.0.1', ports['coordinator']), StatusOnly) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with ProcessManager(
                    ports=ports, data_dir=self.root, log_dir=self.root / 'logs'
                ) as manager:
                    manager.control('hotel', 'start')
                    deadline = time.monotonic() + 8
                    while True:
                        snap = rpc(manager.urls['hotel'], 'snapshot')
                        if snap['reservations'][0]['state'] == 'COMMITTED':
                            break
                        if time.monotonic() >= deadline:
                            self.fail(f'No decision after queries {queries}')
                        time.sleep(0.05)
                    self.assertEqual(queries, [('/status', {'tx': 't'})] * 2)
                    self.assertEqual(snap['locks'], [])
                    self.assertEqual(snap['inventory'][0]['available'], 4)
            finally:
                server.shutdown()
                thread.join()
