"""Kiểm thử toàn bộ giao dịch 2PC, từ đặt chỗ đến phục hồi sau sự cố."""

import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rpc_cluster import RpcCluster

from travel2pc.shared.rpc import RpcError


class SystemTests(unittest.TestCase):
    def setUp(self):
        self.cluster = RpcCluster(self)

    def test_success_and_duplicate_end(self):
        tx = self.cluster.begin()
        self.cluster.end(tx)
        self.cluster.end(tx)
        self.cluster.settled(tx, 'COMMITTED')
        self.assertEqual(self.cluster.capacity('airline'), 4)
        self.assertEqual(self.cluster.capacity('hotel'), 4)

    def test_invalid_hotel_aborts_both(self):
        tx = self.cluster.begin(hotel='MISSING')
        self.cluster.end(tx)
        self.cluster.settled(tx, 'ABORTED')
        self.assertEqual(self.cluster.capacity('airline'), 5)

    def test_token_conflict(self):
        tx = self.cluster.begin()
        self.assertEqual(self.cluster.begin(), tx)
        with self.assertRaises(RpcError):
            self.cluster.begin(hotel='OTHER')

    def test_concurrent_same_token(self):
        with ThreadPoolExecutor(8) as pool:
            ids = list(pool.map(lambda _: self.cluster.begin(), range(16)))
        self.assertEqual(len(set(ids)), 1)
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(self.cluster.end, ids))
        self.assertEqual(self.cluster.capacity('hotel'), 4)

    def test_concurrent_bookings_no_overselling(self):
        def book(i):
            return self.cluster.end(self.cluster.begin(str(i)))

        with ThreadPoolExecutor(8) as pool:
            out = list(pool.map(book, range(12)))
        self.assertEqual(sum(r['state'] == 'COMMITTED' for r in out), 5)
        self.assertEqual(self.cluster.capacity('airline'), 0)
        self.assertEqual(self.cluster.capacity('hotel'), 0)

    def test_explicit_abort(self):
        tx = self.cluster.begin()
        self.cluster.call('abort', {'tx': tx})
        self.cluster.settled(tx, 'ABORTED')
        self.assertEqual(self.cluster.end(tx)['state'], 'ABORTED')

    def test_participant_crash_after_prepare(self):
        tx = self.cluster.begin()
        self.cluster.fault('hotel', 'after_prepare')
        self.cluster.end(tx)
        self.cluster.stop('hotel')
        self.cluster.start('hotel')
        self.cluster.settled(tx, 'ABORTED')
        self.assertEqual(self.cluster.capacity('airline'), 5)

    def test_coordinator_crash_before_decision_blocks_then_aborts(self):
        tx = self.cluster.begin()
        self.cluster.fault('coordinator', 'after_votes')
        with self.assertRaises(RpcError):
            self.cluster.end(tx)
        self.cluster.stop('coordinator')
        time.sleep(0.6)
        for name in ('airline', 'hotel'):
            self.assertEqual(self.cluster.call('status', {'tx': tx}, name)['state'], 'PREPARED')
            self.cluster.stop(name)
            self.cluster.start(name)
            self.assertEqual(self.cluster.call('status', {'tx': tx}, name)['state'], 'PREPARED')
        self.cluster.start('coordinator')
        self.cluster.settled(tx, 'ABORTED')

    def test_coordinator_crash_after_decision_replays_commit(self):
        tx = self.cluster.begin()
        self.cluster.fault('coordinator', 'after_decision')
        with self.assertRaises(RpcError):
            self.cluster.end(tx)
        self.cluster.stop('coordinator')
        self.cluster.start('coordinator')
        self.cluster.settled(tx, 'COMMITTED')
        self.assertEqual(self.cluster.capacity('hotel'), 4)

    def test_coordinator_crash_after_one_ack(self):
        tx = self.cluster.begin()
        self.cluster.fault('coordinator', 'after_ack_airline')
        with self.assertRaises(RpcError):
            self.cluster.end(tx)
        self.cluster.stop('coordinator')
        self.cluster.start('coordinator')
        self.cluster.settled(tx, 'COMMITTED')
        self.assertEqual(self.cluster.capacity('airline'), 4)

    def test_lost_commit_ack_replay(self):
        tx = self.cluster.begin()
        self.cluster.fault('hotel', 'after_commit')
        self.cluster.end(tx)
        self.cluster.stop('hotel')
        self.cluster.start('hotel')
        self.cluster.settled(tx, 'COMMITTED')
        self.assertEqual(self.cluster.capacity('hotel'), 4)

    def test_timeout_and_late_prepare_tombstone(self):
        tx = self.cluster.begin()
        self.cluster.fault('hotel', 'before_prepare', 'delay', 3)
        self.cluster.end(tx)
        time.sleep(1.3)
        self.cluster.settled(tx, 'ABORTED')
        self.assertEqual(self.cluster.capacity('hotel'), 5)
        self.assertEqual(self.cluster.call('snapshot', name='hotel')['locks'], [])

    def test_persistent_lock_conflict(self):
        self.assertTrue(self.cluster.call('prepare', {'tx': 'x'}, 'airline')['vote'])
        self.cluster.stop('airline')
        self.cluster.start('airline')
        self.assertFalse(self.cluster.call('prepare', {'tx': 'y'}, 'airline')['vote'])
        self.cluster.call('abort', {'tx': 'x'}, 'airline')
        self.assertTrue(self.cluster.call('prepare', {'tx': 'z'}, 'airline')['vote'])

    def test_reject_opposite_decision(self):
        tx = self.cluster.begin()
        self.cluster.end(tx)
        with self.assertRaises(RpcError):
            self.cluster.call('abort', {'tx': tx}, 'hotel')
        self.assertEqual(self.cluster.call('abort', {'tx': tx})['state'], 'COMMITTED')


if __name__ == '__main__':
    unittest.main(verbosity=2)
