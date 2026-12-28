"""Kiểm tra lựa chọn kịch bản từ dòng lệnh mà không khởi động dịch vụ."""

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import demo_team


class DemoCommandTests(unittest.TestCase):
    def run_demo(self, *args):
        with (
            patch.object(demo_team, 'ProcessManager') as manager,
            patch.object(demo_team, 'check_participants') as checks,
            patch.object(demo_team, 'team_scenarios') as team,
            redirect_stdout(io.StringIO()),
        ):
            demo_team.main(list(args))
            cluster = manager.return_value.__enter__.return_value
            checks.assert_called_once_with(cluster)
            manager.return_value.__exit__.assert_called_once()
            return manager, team

    def test_default_runs_team_and_forwards_ports(self):
        manager, team = self.run_demo('--base-port', '19200', '--port', '19280')
        self.assertEqual(
            manager.call_args.kwargs['ports'],
            {'coordinator': 19200, 'airline': 19201, 'hotel': 19202},
        )
        team.assert_called_once()
        self.assertEqual(team.call_args.args[1], 19280)

    def test_participant_only_skips_dashboard_and_load(self):
        _, team = self.run_demo('--participant-only')
        team.assert_not_called()
