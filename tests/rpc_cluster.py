"""Isolated RPC services for integration tests, including crash/restart scenarios."""

import tempfile
import time
from pathlib import Path
from unittest import TestCase

from service_ports import service_ports

from travel2pc.lifecycle.manager import ProcessManager
from travel2pc.shared.config import START_ORDER
from travel2pc.shared.rpc import rpc


class RpcCluster:
    def __init__(self, case: TestCase):
        self.case = case
        temp = tempfile.TemporaryDirectory()
        case.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.manager = ProcessManager(
            ports=service_ports(), data_dir=root / 'data', log_dir=root / 'logs'
        )
        # Register before the first start, including partial startup failures.
        case.addCleanup(self.manager.close_all)
        self.urls = self.manager.urls
        for name in START_ORDER:
            self.start(name)

    def start(self, name):
        self.manager.control(name, 'start')

    def stop(self, name):
        self.manager.control(name, 'stop')

    def call(self, action, data=None, name='coordinator'):
        return rpc(self.urls[name], action, data, timeout=15)

    def begin(self, token='t', **kw):
        return self.call('begin', dict(token=token, **kw))['tx']

    def end(self, tx):
        return self.call('end', {'tx': tx})

    def fault(self, name, point, mode='crash', seconds=3):
        self.call('fault', dict(point=point, mode=mode, seconds=seconds), name)

    def settled(self, tx, state):
        for _ in range(100):
            r = self.call('status', {'tx': tx})
            if r['complete']:
                self.case.assertEqual(r['state'], state)
                for name in ('airline', 'hotel'):
                    self.case.assertEqual(self.call('status', {'tx': tx}, name)['state'], state)
                return
            time.sleep(0.1)
        self.case.fail('Recovery did not complete')

    def capacity(self, name):
        return self.call('snapshot', name=name)['inventory'][0]['available']
