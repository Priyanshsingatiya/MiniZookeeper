import unittest
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from lock_manager import HELD_LOCKS, release_lock as core_release
from lock_adapter import (
    api_acquire,
    api_release,
    api_status,
    api_list_locks,
    app,
    FASTAPI_AVAILABLE
)

if FASTAPI_AVAILABLE:
    from fastapi.testclient import TestClient


class TestLockAdapter(unittest.TestCase):

    def setUp(self):
        for res in list(HELD_LOCKS.keys()):
            info = HELD_LOCKS[res]
            core_release(res, info["client_id"], info["lock_handle"])

    def test_adapter_functions_no_fd_leaks(self):
        res_name = "adapter_res_1"
        client = "client_web_1"

        result = api_acquire(res_name, client, timeout_seconds=0.0)
        self.assertTrue(result["success"])
        self.assertIn("lock_handle", result)

        self.assertNotIn("file_object", result)
        self.assertNotIn("fd", result)
        self.assertNotIn("fileno", result)

        status = api_status(res_name)
        self.assertTrue(status["is_locked"])
        self.assertEqual(status["owner"], client)
        self.assertNotIn("lock_handle", status, "Status must never reveal secret lock handle")
        self.assertNotIn("file_object", status)

        active = api_list_locks()
        self.assertEqual(active["total_count"], 1)
        self.assertEqual(active["active_locks"][0]["resource_name"], res_name)

        rel = api_release(res_name, client, result["lock_handle"])
        self.assertTrue(rel["success"])
        self.assertNotIn("file_object", rel)

    def test_fastapi_endpoints(self):
        if not FASTAPI_AVAILABLE:
            self.skipTest("FastAPI not available")

        client = TestClient(app)

        resp = client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "online")

        acquire_payload = {
            "resource_name": "seat_14B",
            "client_id": "booking_user_42",
            "timeout_seconds": 0.0
        }
        resp = client.post("/api/lock/acquire", json=acquire_payload)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["success"])
        lock_handle = data["lock_handle"]
        self.assertIsNotNone(lock_handle)

        resp = client.get("/api/lock/status?resource_name=seat_14B")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["is_locked"])
        self.assertEqual(resp.json()["owner"], "booking_user_42")

        resp = client.get("/api/locks")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["total_count"], 1)

        unauth_payload = {
            "resource_name": "seat_14B",
            "client_id": "hacker_bob",
            "lock_handle": lock_handle
        }
        resp = client.post("/api/lock/release", json=unauth_payload)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.json()["success"])

        auth_payload = {
            "resource_name": "seat_14B",
            "client_id": "booking_user_42",
            "lock_handle": lock_handle
        }
        resp = client.post("/api/lock/release", json=auth_payload)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["success"])

        resp = client.get("/api/lock/status?resource_name=seat_14B")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.json()["is_locked"])

    def test_frontend_static_serving(self):
        if not FASTAPI_AVAILABLE:
            self.skipTest("FastAPI not available")

        client = TestClient(app)

        resp_html = client.get("/frontend/index.html")
        self.assertEqual(resp_html.status_code, 200)
        self.assertIn("Mini ZooKeeper", resp_html.text)

        resp_css = client.get("/frontend/css/style.css")
        self.assertEqual(resp_css.status_code, 200)
        self.assertIn("--primary-color", resp_css.text)

        resp_js = client.get("/frontend/js/dashboard.js")
        self.assertEqual(resp_js.status_code, 200)
        self.assertIn("handleAcquireLock", resp_js.text)

    def test_resource_file_upload_and_lock_protected_editing(self):
        if not FASTAPI_AVAILABLE:
            self.skipTest("FastAPI not available")

        client = TestClient(app)
        test_filename = "test_inventory.csv"
        initial_content = b"item_id,name,stock\n1,laptop,10\n"

        upload_resp = client.post(
            "/api/resources/upload",
            files={"file": (test_filename, initial_content, "text/csv")}
        )
        self.assertEqual(upload_resp.status_code, 200)
        self.assertTrue(upload_resp.json()["success"])

        list_resp = client.get("/api/resources")
        self.assertEqual(list_resp.status_code, 200)
        names = [r["filename"] for r in list_resp.json()["resources"]]
        self.assertIn(test_filename, names)

        unauthorized_save = client.post(
            f"/api/resources/{test_filename}/save",
            json={
                "content": "item_id,name,stock\n1,laptop,999\n",
                "client_id": "hacker_client",
                "lock_handle": "fake_handle"
            }
        )
        self.assertEqual(unauthorized_save.status_code, 200)
        self.assertFalse(unauthorized_save.json()["success"])
        self.assertIn("Access Denied", unauthorized_save.json()["message"])

        acq_resp = client.post(
            "/api/lock/acquire",
            json={
                "resource_name": test_filename,
                "client_id": "authorized_manager",
                "timeout_seconds": 0.0
            }
        )
        self.assertTrue(acq_resp.json()["success"])
        lock_handle = acq_resp.json()["lock_handle"]

        updated_content = "item_id,name,stock\n1,laptop,9\n2,mouse,50\n"
        authorized_save = client.post(
            f"/api/resources/{test_filename}/save",
            json={
                "content": updated_content,
                "client_id": "authorized_manager",
                "lock_handle": lock_handle
            }
        )
        self.assertTrue(authorized_save.json()["success"])

        content_resp = client.get(f"/api/resources/{test_filename}/content")
        self.assertEqual(content_resp.status_code, 200)
        self.assertEqual(content_resp.json()["content"], updated_content)

        rel_resp = client.post(
            "/api/lock/release",
            json={
                "resource_name": test_filename,
                "client_id": "authorized_manager",
                "lock_handle": lock_handle
            }
        )
        self.assertTrue(rel_resp.json()["success"])


if __name__ == "__main__":
    unittest.main()
