"""Kiểm tra việc gửi lại cùng mã yêu cầu và xử lý lỗi của từng lần đặt khi chạy đồng thời."""

import contextlib
import io
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from rpc_cluster import RpcCluster

import client
from travel2pc.shared.config import PROJECT_ROOT
from travel2pc.shared.rpc import RpcError


class ClientTests(unittest.TestCase):
    def test_missing_token_and_invalid_load_never_send_rpc(self):
        for args in (
            ['book'],
            ['begin'],
            ['book', '--token', ''],
            ['load', '--count', '0'],
            ['load', '--workers', '9'],
        ):
            with (
                self.subTest(args=args),
                patch('travel2pc.client.cli.rpc') as call,
                patch('travel2pc.client.booking.rpc') as booking_rpc,
            ):
                with (
                    contextlib.redirect_stderr(io.StringIO()),
                    self.assertRaises(SystemExit) as caught,
                ):
                    client.main(args)
                self.assertEqual(caught.exception.code, 2)
                call.assert_not_called()
                booking_rpc.assert_not_called()

    def test_lost_begin_response_keeps_retry_payload(self):
        with patch('travel2pc.client.booking.rpc', side_effect=RpcError('lost begin reply')):
            result = client.book('http://local', 'keep-token', 'FLIGHT', 'ROOM')
        self.assertEqual(result['token'], 'keep-token')
        self.assertEqual(result['payload'], {'airline': 'FLIGHT', 'hotel': 'ROOM'})
        self.assertIsNone(result['tx'])
        self.assertTrue(result['outcome_unknown'])

    def test_load_keeps_all_results_and_prints_manifest_before_requests(self):
        out, err = io.StringIO(), io.StringIO()

        def transport(url, action, data, timeout):
            manifest = json.loads(err.getvalue())['requests']
            if action == 'begin':
                self.assertIn(data['token'], [r['token'] for r in manifest])
                return {'tx': data['token']}
            if data['tx'] == manifest[0]['token']:
                raise RpcError('lost commit ACK')
            return {'tx': data['tx'], 'state': 'COMMITTED'}

        with (
            patch('travel2pc.client.booking.rpc', side_effect=transport),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = client.main(['load', '--count', '3', '--workers', '2'])
        rows = json.loads(out.getvalue())
        self.assertEqual(code, 1)
        self.assertEqual(len(rows), 3)
        self.assertEqual(sum(r.get('state') == 'COMMITTED' for r in rows), 2)
        self.assertEqual(rows[0]['tx'], rows[0]['token'])
        self.assertTrue(rows[0]['outcome_unknown'])


class RealClientTests(unittest.TestCase):
    def test_retry_after_durable_commit_preserves_tx_and_inventory(self):
        cluster = RpcCluster(self)
        cluster.fault('coordinator', 'after_decision')
        command = [
            sys.executable,
            str(PROJECT_ROOT / 'client.py'),
            'book',
            '--url',
            cluster.urls['coordinator'],
            '--token',
            'cli-retry',
        ]
        failed = subprocess.run(command, capture_output=True, text=True, timeout=40)
        unknown = json.loads(failed.stdout)
        self.assertEqual(failed.returncode, 1)
        self.assertEqual(unknown['token'], 'cli-retry')
        self.assertIsNotNone(unknown['tx'])
        cluster.stop('coordinator')
        cluster.start('coordinator')
        cluster.settled(unknown['tx'], 'COMMITTED')
        retry = subprocess.run(command, capture_output=True, text=True, timeout=40)
        self.assertEqual(retry.returncode, 0)
        self.assertEqual(json.loads(retry.stdout)['tx'], unknown['tx'])
        self.assertEqual(len(cluster.call('snapshot')['transactions']), 1)
        for name in ('airline', 'hotel'):
            self.assertEqual(cluster.capacity(name), 4)
