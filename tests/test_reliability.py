import unittest
import os
import sys
import time
import subprocess

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from lock_manager import (
    acquire_lock,
    release_lock,
    get_lock_status,
    validate_resource_name,
    validate_client_id,
    HELD_LOCKS
)


class TestReliability(unittest.TestCase):

    def setUp(self):
        for res in list(HELD_LOCKS.keys()):
            info = HELD_LOCKS[res]
            release_lock(res, info["client_id"], info["lock_handle"])

    def test_invalid_resource_names(self):
        invalid_names = [
            "",
            "   ",
            "../../etc/passwd",
            "folder/item",
            "item\\file",
            "item*star",
            None,
            12345
        ]

        for bad_name in invalid_names:
            is_valid, msg = validate_resource_name(bad_name)
            self.assertFalse(is_valid, f"Should reject invalid name: {bad_name}")

            res = acquire_lock(bad_name, "client_1", timeout_seconds=0.0)
            self.assertFalse(res["success"])
            self.assertIn("Invalid resource name", res["message"])

    def test_invalid_client_ids(self):
        invalid_clients = ["", "   ", None, 999]
        for bad_client in invalid_clients:
            is_valid, msg = validate_client_id(bad_client)
            self.assertFalse(is_valid)

            res = acquire_lock("valid_resource", bad_client, timeout_seconds=0.0)
            self.assertFalse(res["success"])
            self.assertIn("Invalid client ID", res["message"])

    def test_invalid_lock_handle_release(self):
        res = acquire_lock("valid_item", "client_alice", timeout_seconds=0.0)
        self.assertTrue(res["success"])

        rel_empty = release_lock("valid_item", "client_alice", "")
        self.assertFalse(rel_empty["success"])
        self.assertIn("Invalid lock handle", rel_empty["message"])

        rel_wrong = release_lock("valid_item", "client_alice", "wrong_token_123")
        self.assertFalse(rel_wrong["success"])
        self.assertIn("Invalid lock handle", rel_wrong["message"])

        release_lock("valid_item", "client_alice", res["lock_handle"])

    def test_process_crash_recovery(self):
        resource = "crash_test_resource"

        worker_code = f"""
import sys, os, time
sys.path.insert(0, '{os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))}')
from lock_manager import acquire_lock

result = acquire_lock('{resource}', 'worker_child_process', timeout_seconds=0.0)
if result['success']:
    print('LOCKED', flush=True)
    while True:
        time.sleep(1)
else:
    print('FAILED', flush=True)
"""

        proc = subprocess.Popen(
            [sys.executable, "-c", worker_code],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )

        first_line = proc.stdout.readline().strip()
        self.assertEqual(first_line, "LOCKED", "Child process should acquire the lock")

        status_before = get_lock_status(resource)
        self.assertTrue(status_before["is_locked"])

        main_attempt = acquire_lock(resource, "main_client", timeout_seconds=0.0)
        self.assertFalse(main_attempt["success"], "Main client should not be able to acquire held lock")

        proc.kill()
        proc.wait()
        if proc.stdout:
            proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()

        recovered_acquire = acquire_lock(resource, "main_client", timeout_seconds=1.0)
        self.assertTrue(recovered_acquire["success"], "Main process should successfully acquire lock after child crashes")

        release_lock(resource, "main_client", recovered_acquire["lock_handle"])


if __name__ == "__main__":
    unittest.main()
