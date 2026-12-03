import unittest
import os
import sys
import time
import threading
import subprocess

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from lock_manager import (
    acquire_lock,
    release_lock,
    get_lock_status,
    HELD_LOCKS
)


class TestCoreLocking(unittest.TestCase):

    def setUp(self):
        for res in list(HELD_LOCKS.keys()):
            info = HELD_LOCKS[res]
            release_lock(res, info["client_id"], info["lock_handle"])

    def tearDown(self):
        for res in list(HELD_LOCKS.keys()):
            info = HELD_LOCKS[res]
            release_lock(res, info["client_id"], info["lock_handle"])

    def test_1_client_successfully_acquires_lock(self):
        resource = "inventory_item_101"
        client = "client_alice"

        result = acquire_lock(resource, client, timeout_seconds=0.0)

        self.assertTrue(result["success"], "Lock should be successfully acquired")
        self.assertIsNotNone(result["lock_handle"], "A valid lock handle must be returned")
        self.assertEqual(result["client_id"], client)
        self.assertEqual(result["resource_name"], resource)

        status = get_lock_status(resource)
        self.assertTrue(status["is_locked"], "Resource should be reported as locked")
        self.assertEqual(status["owner"], client, "Alice should be reported as owner")

    def test_2_concurrent_client_cannot_acquire_same_lock(self):
        resource = "flight_ticket_seat_1A"
        alice = "client_alice"
        bob = "client_bob"

        res_alice = acquire_lock(resource, alice, timeout_seconds=0.0)
        self.assertTrue(res_alice["success"])

        res_bob = acquire_lock(resource, bob, timeout_seconds=0.0)

        self.assertFalse(res_bob["success"], "Bob must NOT be able to acquire the lock simultaneously")
        self.assertIsNone(res_bob["lock_handle"], "Bob must not receive a lock handle")
        self.assertIn("currently held", res_bob["message"])

    def test_3_client_acquires_after_first_releases(self):
        resource = "bank_account_77"
        alice = "client_alice"
        bob = "client_bob"

        res_alice = acquire_lock(resource, alice, timeout_seconds=0.0)
        self.assertTrue(res_alice["success"])

        rel_alice = release_lock(resource, alice, res_alice["lock_handle"])
        self.assertTrue(rel_alice["success"], "Alice should successfully release the lock")

        res_bob = acquire_lock(resource, bob, timeout_seconds=0.0)

        self.assertTrue(res_bob["success"], "Bob must acquire the lock once Alice has released it")
        self.assertIsNotNone(res_bob["lock_handle"])
        self.assertEqual(res_bob["client_id"], bob)

    def test_4_timeout_when_lock_unavailable(self):
        resource = "database_migration_lock"
        alice = "client_alice"
        bob = "client_bob"

        res_alice = acquire_lock(resource, alice, timeout_seconds=0.0)
        self.assertTrue(res_alice["success"])

        start = time.time()
        res_bob = acquire_lock(resource, bob, timeout_seconds=0.25)
        elapsed = time.time() - start

        self.assertFalse(res_bob["success"], "Bob's request should fail due to timeout")
        self.assertIsNone(res_bob["lock_handle"])
        self.assertIn("timed out", res_bob["message"])
        self.assertGreaterEqual(elapsed, 0.24, "Elapsed time should be at least timeout duration")

    def test_5_unauthorized_release_rejected(self):
        resource = "payment_gateway_lock"
        alice = "client_alice"
        eve = "client_eve"

        res_alice = acquire_lock(resource, alice, timeout_seconds=0.0)
        self.assertTrue(res_alice["success"])
        valid_handle = res_alice["lock_handle"]

        rel_eve = release_lock(resource, eve, valid_handle)
        self.assertFalse(rel_eve["success"], "Eve should be rejected")
        self.assertIn("Unauthorized", rel_eve["message"])

        rel_fake = release_lock(resource, alice, "forged_handle_999")
        self.assertFalse(rel_fake["success"], "Invalid handle should be rejected")
        self.assertIn("Invalid lock handle", rel_fake["message"])

        status = get_lock_status(resource)
        self.assertTrue(status["is_locked"])
        self.assertEqual(status["owner"], alice)

        rel_valid = release_lock(resource, alice, valid_handle)
        self.assertTrue(rel_valid["success"])

    def test_6_lock_recovery_after_owning_process_crashes(self):
        resource = "critical_worker_batch"

        child_script = f"""
import sys, os, time
sys.path.insert(0, '{os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))}')
from lock_manager import acquire_lock

result = acquire_lock('{resource}', 'worker_child_process', timeout_seconds=0.0)
if result['success']:
    print('ACQUIRED_LOCK', flush=True)
    while True:
        time.sleep(1)
"""

        proc = subprocess.Popen(
            [sys.executable, "-c", child_script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )

        try:
            signal_line = proc.stdout.readline().strip()
            self.assertEqual(signal_line, "ACQUIRED_LOCK")

            attempt_while_alive = acquire_lock(resource, "main_client", timeout_seconds=0.0)
            self.assertFalse(attempt_while_alive["success"], "Should not acquire while child holds lock")

            proc.kill()
            proc.wait()
        finally:
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()

        recovered = acquire_lock(resource, "main_client", timeout_seconds=1.0)
        self.assertTrue(recovered["success"], "Lock should be recovered automatically after crash")

        release_lock(resource, "main_client", recovered["lock_handle"])


if __name__ == "__main__":
    unittest.main()
