import unittest
import os
import sys
import uuid
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from database import Base, get_db, BookingSeat
from lock_adapter import app


class TestE2EBookingPlatform(unittest.TestCase):
    def setUp(self):
        self.db_path = f"/tmp/test_e2e_{uuid.uuid4().hex}.db"
        self.test_engine = create_engine(
            f"sqlite:///{self.db_path}",
            connect_args={"check_same_thread": False}
        )
        self.TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.test_engine)
        Base.metadata.create_all(bind=self.test_engine)

        def override_get_db():
            db = self.TestSessionLocal()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=self.test_engine)
        self.test_engine.dispose()
        if os.path.exists(self.db_path):
            try:
                os.remove(self.db_path)
            except Exception:
                pass

    def test_complete_platform_lifecycle(self):
        org_login_res = self.client.post("/api/auth/login", json={
            "email": "kapilpoddar99999@gmail.com",
            "name": "Kapil Poddar (Organizer)"
        })
        self.assertEqual(org_login_res.status_code, 200)
        org_data = org_login_res.json()
        self.assertEqual(org_data["user"]["role"], "ORGANIZER")
        org_token = org_data["access_token"]
        org_headers = {"Authorization": f"Bearer {org_token}"}

        create_event_res = self.client.post("/api/events", json={
            "title": "AI Breakthrough Summit 2026",
            "description": "Annual deep learning and robotics keynote.",
            "venue": "San Jose Convention Center",
            "event_date": (datetime.now(timezone.utc) + timedelta(days=20)).isoformat(),
            "ticket_price": 250.00,
            "total_seats": 10,
            "status": "PUBLISHED"
        }, headers=org_headers)
        self.assertEqual(create_event_res.status_code, 200)
        event_data = create_event_res.json()
        event_id = event_data["id"]
        self.assertEqual(event_data["available_seats"], 10)
        self.assertEqual(event_data["sold_seats"], 0)

        fake_poster = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
        upload_res = self.client.post(
            f"/api/events/{event_id}/poster",
            files={"file": ("poster.png", fake_poster, "image/png")},
            headers=org_headers
        )
        self.assertEqual(upload_res.status_code, 200)
        self.assertTrue(upload_res.json()["success"])

        c1_login = self.client.post("/api/auth/login", json={
            "email": "customer1@college.edu",
            "name": "Customer One"
        })
        self.assertEqual(c1_login.status_code, 200)
        c1_data = c1_login.json()
        self.assertEqual(c1_data["user"]["role"], "CUSTOMER")
        c1_id = c1_data["user"]["id"]
        c1_headers = {"Authorization": f"Bearer {c1_data['access_token']}"}

        seats_res = self.client.get(f"/api/events/{event_id}/seats")
        self.assertEqual(seats_res.status_code, 200)
        seats = seats_res.json()
        self.assertEqual(len(seats), 10)
        seat_a1 = seats[0]["id"]
        seat_a2 = seats[1]["id"]

        c1_reserve = self.client.post("/api/bookings/reserve", json={
            "user_id": c1_id,
            "event_id": event_id,
            "seat_ids": [seat_a1],
            "reservation_duration_minutes": 5
        }, headers=c1_headers)
        self.assertEqual(c1_reserve.status_code, 200)
        booking1_id = c1_reserve.json()["booking_id"]
        self.assertEqual(c1_reserve.json()["total_amount"], 250.00)

        c2_login = self.client.post("/api/auth/login", json={
            "email": "customer2@college.edu",
            "name": "Customer Two"
        })
        c2_id = c2_login.json()["user"]["id"]
        c2_headers = {"Authorization": f"Bearer {c2_login.json()['access_token']}"}

        c2_conflict = self.client.post("/api/bookings/reserve", json={
            "user_id": c2_id,
            "event_id": event_id,
            "seat_ids": [seat_a1],
            "reservation_duration_minutes": 5
        }, headers=c2_headers)
        self.assertIn(c2_conflict.status_code, (400, 409))

        c2_reserve = self.client.post("/api/bookings/reserve", json={
            "user_id": c2_id,
            "event_id": event_id,
            "seat_ids": [seat_a2],
            "reservation_duration_minutes": 5
        }, headers=c2_headers)
        self.assertEqual(c2_reserve.status_code, 200)
        booking2_id = c2_reserve.json()["booking_id"]

        pay_res = self.client.post(f"/api/bookings/{booking1_id}/pay", json={
            "payment_reference": "PAY_RZP_SUCCESS_CUST1",
            "status": "SUCCESS"
        }, headers=c1_headers)
        self.assertEqual(pay_res.status_code, 200)
        self.assertEqual(pay_res.json()["booking_status"], "CONFIRMED")

        qr_res = self.client.get(f"/api/bookings/{booking1_id}/ticket-qr")
        self.assertEqual(qr_res.status_code, 200)
        self.assertEqual(qr_res.headers["content-type"], "image/png")
        self.assertTrue(len(qr_res.content) > 100)

        db = self.TestSessionLocal()
        b2_seat = db.query(BookingSeat).filter(BookingSeat.booking_id == booking2_id).first()
        b2_seat.reserved_until = datetime.now(timezone.utc) - timedelta(minutes=10)
        db.commit()
        db.close()

        cleanup_res = self.client.post("/api/bookings/cleanup-expired")
        self.assertEqual(cleanup_res.status_code, 200)
        self.assertGreaterEqual(cleanup_res.json()["released_seats_count"], 1)

        analytics_res = self.client.get("/api/organizer/analytics", headers=org_headers)
        self.assertEqual(analytics_res.status_code, 200)
        analytics = analytics_res.json()
        self.assertEqual(analytics["sold_seats"], 1)
        self.assertEqual(analytics["total_revenue"], 250.00)
        self.assertEqual(analytics["confirmed_bookings_count"], 1)
        self.assertEqual(analytics["reserved_seats"], 0)


if __name__ == "__main__":
    unittest.main()
