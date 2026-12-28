"""Ranh giới giữa hai lượt demo và vòng đời các node do dashboard tạo."""

import argparse
import io
import os
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

import run_dashboard
from service_ports import service_ports
from travel2pc.lifecycle.manager import ProcessManager
from travel2pc.shared.contracts import LifecycleError
from travel2pc.shared.rpc import rpc


class DashboardRunTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / 'data'
        self.logs = Path(tmp.name) / 'logs'
        self.ports = service_ports()
        self.manager = ProcessManager(data_dir=self.data, log_dir=self.logs, ports=self.ports)
        self.addCleanup(self.manager.close_all)

    def test_redirected_windows_output_does_not_interrupt_autostart(self):
        manager = Mock()
        with io.TextIOWrapper(io.BytesIO(), encoding='cp1252') as output:
            with patch('sys.stdout', output):
                run_dashboard.autostart(manager)
        self.assertEqual(
            manager.control.call_args_list,
            [call(name, 'start') for name in run_dashboard.START_ORDER],
        )

    def test_node_releases_port_when_dashboard_pipe_disappears(self):
        self.manager.control('hotel', 'start')
        proc = self.manager._state['hotel']['proc']
        # Cùng EOF mà hệ điều hành tạo khi tiến trình cha bị kill, không chạy finally.
        self.assertIsNotNone(proc.stdin)
        proc.stdin.close()
        self.assertEqual(proc.wait(timeout=5), 0)
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(('127.0.0.1', self.ports['hotel']))
            probe.listen()

    def test_busy_participant_prevents_mixed_cluster(self):
        with socket.socket() as external:
            external.bind(('127.0.0.1', self.ports['hotel']))
            external.listen()
            with self.assertRaises(LifecycleError) as caught:
                run_dashboard.autostart(self.manager)
            self.assertEqual(caught.exception.code, 'port_busy')
            self.assertIn(str(self.ports['hotel']), str(caught.exception))
            self.assertFalse(self.data.exists())
            self.assertTrue(all(not n['pid'] for n in self.manager.snapshot().values()))
            with socket.create_connection(external.getsockname(), timeout=1):
                pass

    def test_wrong_pid_cannot_satisfy_startup_health_check(self):
        # Một tiến trình khác cùng vai trò chiếm cổng ngay sau bước kiểm tra.
        other = {'ok': True, 'role': 'participant', 'pid': os.getpid()}
        self.manager.start_timeout = 0.3
        with patch('travel2pc.lifecycle.manager.rpc', return_value=other):
            with self.assertRaises(LifecycleError) as caught:
                self.manager.control('airline', 'start')
        self.assertEqual(caught.exception.code, 'start_timeout')
        self.assertIsNone(self.manager.snapshot()['airline']['pid'])

    def test_fresh_uses_new_databases_and_keeps_previous_run(self):
        args = argparse.Namespace(
            base_port=8000,
            fresh=True,
            data_dir=self.data,
            log_dir=self.logs,
        )

        def launch():
            manager = run_dashboard.build_manager(args)
            manager.ports.update(self.ports)  # dùng lại cùng bộ cổng riêng của test
            return manager

        with launch() as first:
            run_dashboard.autostart(first)
            url = first.urls['coordinator']
            tx = rpc(url, 'begin', {'token': 'first'})['tx']
            self.assertTrue(rpc(url, 'end', {'tx': tx})['complete'])
        with launch() as second:
            self.assertNotEqual(first.data_dir, second.data_dir)
            self.assertNotEqual(first.log_dir, second.log_dir)
            self.assertEqual(second.data_dir.name, second.log_dir.name)
            run_dashboard.autostart(second)
            self.assertEqual(rpc(url, 'snapshot')['transactions'], [])
            for name in ('airline', 'hotel'):
                snap = rpc(second.urls[name], 'snapshot')
                self.assertEqual(snap['inventory'][0]['available'], 5)
                self.assertEqual(snap['locks'], [])
                self.assertEqual(snap['reservations'], [])
        args.fresh, args.data_dir, args.log_dir = False, first.data_dir, first.log_dir
        with launch() as old:
            run_dashboard.autostart(old)
            self.assertEqual(rpc(url, 'status', {'tx': tx})['state'], 'COMMITTED')
            self.assertEqual(rpc(old.urls['hotel'], 'snapshot')['inventory'][0]['available'], 4)

    def test_repeated_stop_signals_do_not_interrupt_cleanup(self):
        handlers = {}
        stopped = []

        def interrupt(*_):
            handlers[run_dashboard.signal.SIGINT]()

        def cleanup():
            interrupt()
            stopped.append(True)

        with (
            patch.object(run_dashboard.signal, 'signal', side_effect=handlers.__setitem__),
            patch.object(run_dashboard, 'create_http_server') as server,
            patch.object(run_dashboard, 'build_manager', return_value=self.manager),
            patch.object(self.manager, 'close_all', side_effect=cleanup),
            patch('sys.argv', ['run_dashboard.py', '--no-autostart']),
        ):
            server.return_value.handle_request.side_effect = interrupt
            server.return_value.serve_forever.side_effect = interrupt
            run_dashboard.main()
        self.assertEqual(stopped, [True])
