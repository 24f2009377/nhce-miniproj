import re
import unittest
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

from app import create_app
from app.extensions import db
from app.models import (Booking, CheckpointVisit, FamilyAccess, Geofence, GeofenceAlert,
                        Notification, StaffLocation, Trek, TrekCheckpoint, User)


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_TRACK_MODIFICATIONS = False


class SafetyFlowsTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()

            def add_user(email, role):
                row = User(email=email, name=email.split("@")[0], password=generate_password_hash("password123"), role=role, status="active", mobile="123")
                db.session.add(row)
                db.session.flush()
                return row

            add_user("admin@example.test", "admin")
            staff = add_user("staff@example.test", "staff")
            other_staff = add_user("other-staff@example.test", "staff")
            customer = add_user("customer@example.test", "user")
            other_customer = add_user("other@example.test", "user")
            family = add_user("family@example.test", "family")
            today = date.today()
            trek = Trek(trek_name="Pine Ridge", location="Test Hills", difficulty="Easy", duration=1, slots=8, price=100, staff_id=staff.user_id, status="Open", status_2="Scheduled", start_date=today, end_date=today + timedelta(days=1), start_place="Pine Gate", start_latitude=12.0, start_longitude=77.0, end_place="Ridge End", end_latitude=12.5, end_longitude=77.5)
            other_trek = Trek(trek_name="Lake Loop", location="Test Lake", difficulty="Easy", duration=1, slots=8, price=100, staff_id=other_staff.user_id, status="Open", status_2="Scheduled", start_date=today, end_date=today + timedelta(days=1))
            db.session.add_all([trek, other_trek])
            db.session.flush()
            booking = Booking(user_id=customer.user_id, trek_id=trek.trek_id, status="Confirmed")
            other_booking = Booking(user_id=other_customer.user_id, trek_id=other_trek.trek_id, status="Confirmed")
            db.session.add_all([booking, other_booking])
            db.session.flush()
            db.session.add(FamilyAccess(booking_id=booking.booking_id, family_user_id=family.user_id, granted_by_user_id=customer.user_id))
            db.session.add(Geofence(trek_id=trek.trek_id, center_latitude=12.0, center_longitude=77.0, radius_m=1000, corridor_mode=True))
            checkpoint = TrekCheckpoint(trek_id=trek.trek_id, name="Pine Gate", sequence=1, active=True, latitude=12.0, longitude=77.0)
            db.session.add(checkpoint)
            db.session.commit()
            self.trek_id, self.booking_id = trek.trek_id, booking.booking_id
            self.other_booking_id, self.checkpoint_id = other_booking.booking_id, checkpoint.checkpoint_id
            self.staff_email, self.other_staff_email = staff.email, other_staff.email
            self.customer_email, self.family_email = customer.email, family.email

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def _csrf(self, client):
        response = client.get("/login")
        match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        if match is None and response.status_code in (301, 302, 303, 307, 308):
            response = client.get(response.location)
            match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        self.assertIsNotNone(match)
        return match.group(1).decode()

    def _login(self, client, email):
        token = self._csrf(client)
        response = client.post("/login", data={"email": email, "pwd": "password123", "csrf_token": token})
        self.assertIn(response.status_code, (302, 303))
        return self._csrf(client)

    def test_family_invitation_is_booking_scoped(self):
        token = self._login(self.client, self.customer_email)
        response = self.client.post(f"/user/booking/{self.booking_id}/family/invite", data={"email": "newfamily@example.test", "csrf_token": token}, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        link_match = re.search(rb'href="(http[^"]+/family/invitation/[^"]+)"', response.data)
        self.assertIsNotNone(link_match)
        link = link_match.group(1).decode()

        invitee = self.app.test_client()
        page = invitee.get(link)
        self.assertEqual(page.status_code, 200, page.data)
        invite_csrf = re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode()
        accepted = invitee.post(link, data={"name": "New Family", "password": "newpassword123", "csrf_token": invite_csrf}, follow_redirects=True)
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(invitee.get(f"/safety/family/booking/{self.other_booking_id}/staff-location").status_code, 404)
        self.assertEqual(invitee.post(f"/user/booking/{self.booking_id}/cancel", data={"csrf_token": self._csrf(invitee)}).status_code, 403)
        with self.app.app_context():
            account = User.query.filter_by(email="newfamily@example.test").one()
            access = FamilyAccess.query.filter_by(booking_id=self.booking_id, family_user_id=account.user_id, revoked_at=None).one()
            access_id = access.access_id
        owner = self.app.test_client()
        owner_token = self._login(owner, self.customer_email)
        self.assertEqual(owner.post(f"/user/family-access/{access_id}/revoke", data={"csrf_token": owner_token}).status_code, 302)
        self.assertEqual(invitee.get(f"/safety/family/booking/{self.booking_id}/staff-location").status_code, 404)

    def test_staff_location_requires_assignment_and_family_scope(self):
        family_client = self.app.test_client()
        self._login(family_client, self.family_email)
        self.assertEqual(family_client.get("/family/dashboard").status_code, 200)
        self.assertEqual(family_client.get(f"/safety/family/booking/{self.other_booking_id}/staff-location").status_code, 404)

        other_client = self.app.test_client()
        token = self._login(other_client, self.other_staff_email)
        self.assertEqual(other_client.post(f"/safety/staff/{self.trek_id}/start", headers={"X-CSRF-Token": token}, json={}).status_code, 404)

        staff_client = self.app.test_client()
        token = self._login(staff_client, self.staff_email)
        self.assertEqual(staff_client.post(f"/safety/staff/{self.trek_id}/start", headers={"X-CSRF-Token": token}, json={}).status_code, 200)
        self.assertEqual(staff_client.post(f"/safety/staff/{self.trek_id}/location", headers={"X-CSRF-Token": token}, json={"latitude": 12.4, "longitude": 77.6, "accuracy": 12}).status_code, 200)
        response = family_client.get(f"/safety/family/booking/{self.booking_id}/staff-location")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.get_json()["available"])
        self.assertEqual(response.get_json()["latitude"], 12.4)
        self.assertEqual(response.get_json()["path"], [[12.4, 77.6]])
        with self.app.app_context():
            self.assertEqual(StaffLocation.query.count(), 1)

    def test_checkpoint_notification_and_geofence_alert_deduplication(self):
        staff_client = self.app.test_client()
        token = self._login(staff_client, self.staff_email)
        endpoint = f"/staff/checkpoint/{self.checkpoint_id}/reached"
        self.assertEqual(staff_client.post(endpoint, data={"csrf_token": token}).status_code, 302)
        self.assertEqual(staff_client.post(endpoint, data={"csrf_token": token}).status_code, 302)
        started = staff_client.post(f"/safety/staff/{self.trek_id}/start", headers={"X-CSRF-Token": token}, json={})
        self.assertEqual(started.status_code, 200, started.data)
        with self.app.app_context():
            self.assertEqual(CheckpointVisit.query.count(), 1)
            self.assertEqual(Notification.query.filter_by(booking_id=self.booking_id).count(), 2)

        customer_client = self.app.test_client()
        token = self._login(customer_client, self.customer_email)
        headers = {"X-CSRF-Token": token}
        start = customer_client.post(f"/safety/customer/booking/{self.booking_id}/start", headers=headers, json={"consent": True})
        self.assertEqual(start.status_code, 200, start.data)
        body = {"latitude": 13.0, "longitude": 78.0, "accuracy": 8}
        first = customer_client.post(f"/safety/customer/booking/{self.booking_id}/location", headers=headers, json=body)
        second = customer_client.post(f"/safety/customer/booking/{self.booking_id}/location", headers=headers, json=body)
        self.assertTrue(first.get_json()["alert_created"])
        self.assertFalse(second.get_json()["alert_created"])
        with self.app.app_context():
            self.assertEqual(GeofenceAlert.query.filter_by(booking_id=self.booking_id).count(), 1)

    def test_csrf_required_for_changes(self):
        self._login(self.client, self.customer_email)
        response = self.client.post(f"/user/booking/{self.booking_id}/cancel")
        self.assertEqual(response.status_code, 400)
        with self.app.app_context():
            self.assertEqual(db.session.get(Booking, self.booking_id).status, "Confirmed")

    def test_end_trek_stops_sharing_and_completes_booking(self):
        staff_client = self.app.test_client()
        token = self._login(staff_client, self.staff_email)
        headers = {"X-CSRF-Token": token}
        started = staff_client.post(f"/safety/staff/{self.trek_id}/start", headers=headers, json={})
        self.assertEqual(started.status_code, 200, started.data)
        ended = staff_client.post(f"/safety/staff/{self.trek_id}/stop", headers=headers, json={})
        self.assertEqual(ended.status_code, 200, ended.data)
        with self.app.app_context():
            trek = db.session.get(Trek, self.trek_id)
            booking = db.session.get(Booking, self.booking_id)
            self.assertEqual(trek.status_2, "Completed")
            self.assertEqual(booking.status, "Completed")

    def test_customer_geofence_is_a_corridor_around_the_route(self):
        staff_client = self.app.test_client()
        staff_token = self._login(staff_client, self.staff_email)
        self.assertEqual(staff_client.post(f"/safety/staff/{self.trek_id}/start", headers={"X-CSRF-Token": staff_token}, json={}).status_code, 200)
        customer_client = self.app.test_client()
        token = self._login(customer_client, self.customer_email)
        headers = {"X-CSRF-Token": token}
        self.assertEqual(customer_client.post(f"/safety/customer/booking/{self.booking_id}/start", headers=headers, json={"consent": True}).status_code, 200)
        # This point is on the route line but far outside a circle around its start.
        response = customer_client.post(f"/safety/customer/booking/{self.booking_id}/location", headers=headers, json={"latitude": 12.25, "longitude": 77.25, "accuracy": 10})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.get_json()["alert_created"])
        with self.app.app_context():
            self.assertEqual(GeofenceAlert.query.filter_by(booking_id=self.booking_id).count(), 0)

    def test_staff_gps_auto_reaches_next_checkpoint_once(self):
        staff_client = self.app.test_client()
        token = self._login(staff_client, self.staff_email)
        headers = {"X-CSRF-Token": token}
        self.assertEqual(staff_client.post(f"/safety/staff/{self.trek_id}/start", headers=headers, json={}).status_code, 200)
        location_url = f"/safety/staff/{self.trek_id}/location"
        payload = {"latitude": 12.0001, "longitude": 77.0, "accuracy": 10}
        first = staff_client.post(location_url, headers=headers, json=payload)
        second = staff_client.post(location_url, headers=headers, json=payload)
        self.assertEqual(first.get_json()["checkpoint_reached"], "Pine Gate")
        self.assertIsNone(second.get_json()["checkpoint_reached"])
        with self.app.app_context():
            self.assertEqual(CheckpointVisit.query.filter_by(checkpoint_id=self.checkpoint_id).count(), 1)
            self.assertEqual(Notification.query.filter_by(booking_id=self.booking_id).count(), 2)

    def test_role_dashboards_and_admin_safety_pages_render(self):
        for email, path in [
            ("admin@example.test", "/admin/dashboard"),
            ("admin@example.test", "/admin/treks"),
            ("admin@example.test", "/admin/safety"),
            ("admin@example.test", "/admin/safety/locations"),
            (self.staff_email, "/staff/treks"),
            (self.customer_email, "/user/dashboard"),
            (self.customer_email, "/user/history"),
            (self.family_email, "/family/dashboard"),
        ]:
            client = self.app.test_client()
            self._login(client, email)
            response = client.get(path)
            self.assertEqual(response.status_code, 200, f"{path}: {response.data[:500]!r}")


if __name__ == "__main__":
    unittest.main()
