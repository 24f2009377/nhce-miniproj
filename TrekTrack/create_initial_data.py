"""Repeatable demo seed data for local TrekTrack classroom demonstrations."""
import os
from datetime import date, timedelta

from sqlalchemy import inspect

from run import app
from app.extensions import db
from app.models import Booking, FamilyAccess, Geofence, Trek, TrekCheckpoint, User, utcnow


def ensure_user(email, name, password, role, mobile=""):
    row = User.query.filter_by(email=email).first()
    if row is None:
        row = User(email=email, name=name, password=password, role=role, status="active", mobile=mobile)
        db.session.add(row)
        db.session.flush()
    elif row.role != role:
        raise SystemExit(f"{email} exists with role {row.role!r}, expected {role!r}; refusing to change account role.")
    return row


with app.app_context():
    if not inspect(db.engine).has_table("family_access"):
        raise SystemExit("Run python migrate_db.py first.")

    admin_password = os.environ.get("TREKTRACK_DEMO_ADMIN_PASSWORD", "admin12345")
    admin = ensure_user("admin@gmail.com", "TrekTrack Admin", admin_password, "admin", "9876543200")
    staff = ensure_user("rahul@trek.com", "Rahul Sharma", "staffdemo123", "staff", "9876543210")
    customer = ensure_user("amit@gmail.com", "Amit", "customer123", "user", "9876543213")
    family_accounts = [
        ("family@trek.com", "Riya Sharma"),
        ("family2@trek.com", "Arjun Sharma"),
        ("family3@trek.com", "Meera Sharma"),
    ]
    families = [ensure_user(email, name, "familydemo123", "family") for email, name in family_accounts]

    for account, password in [(admin, admin_password), (staff, "staffdemo123"), (customer, "customer123")] + [(row, "familydemo123") for row in families]:
        if account.password.startswith(("scrypt:", "pbkdf2:")):
            account.password = password

    first_day = date.today() + timedelta(days=10)
    demo_specs = [
        ("Kudremukh Trek", "Chikkamagaluru", "Moderate", 2, 2500, 13.1700, 75.2500, "Forest Entry", "Ridge Viewpoint"),
        ("Nandi Hills Sunrise Trek", "Chikkaballapur", "Easy", 1, 900, 13.3700, 77.6830, "Sunrise Gate", "Tipu's Drop"),
        ("Skandagiri Night Trek", "Chikkaballapur", "Hard", 1, 1800, 13.3970, 77.6830, "Papagni Temple", "Hilltop View"),
    ]
    seeded_treks = []
    for index, (name, location, difficulty, duration, price, lat, lon, cp1, cp2) in enumerate(demo_specs):
        start = first_day + timedelta(days=index * 3)
        trek = Trek.query.filter_by(trek_name=name, start_date=start).first()
        if trek is None:
            trek = Trek(
                trek_name=name, location=location, difficulty=difficulty, duration=duration,
                slots=20, price=price,
                description="Synthetic classroom demonstration path. Not verified for outdoor navigation.",
                staff_id=staff.user_id, status="Open", status_2="Scheduled",
                start_date=start, end_date=start + timedelta(days=duration - 1)
            )
            db.session.add(trek)
            db.session.flush()
        if trek.status != "Cancelled" and trek.status_2 != "Completed":
            trek.status, trek.status_2, trek.staff_id = "Open", "Scheduled", staff.user_id
            trek.start_place, trek.end_place = "Demo trailhead", "Demo trail end"
            trek.start_latitude, trek.start_longitude = lat, lon
            trek.end_latitude, trek.end_longitude = lat + 0.0042, lon + 0.0060

            existing = {cp.sequence: cp for cp in trek.checkpoints}
            for seq, name_cp, dlat, dlon in [
                (1, cp1, 0.0010, 0.0016),
                (2, cp2, 0.0028, 0.0037),
            ]:
                cp = existing.get(seq)
                if cp is None:
                    cp = TrekCheckpoint(trek_id=trek.trek_id, name=name_cp, description="Synthetic demo checkpoint", sequence=seq, active=True)
                    db.session.add(cp)
                cp.name, cp.description = name_cp, "Synthetic demo checkpoint"
                cp.latitude, cp.longitude, cp.active = lat + dlat, lon + dlon, True

            fence = Geofence.query.filter_by(trek_id=trek.trek_id).first()
            if fence is None:
                fence = Geofence(trek_id=trek.trek_id, center_latitude=lat, center_longitude=lon, radius_m=500, corridor_mode=True, active=True)
                db.session.add(fence)
            else:
                fence.center_latitude, fence.center_longitude = lat, lon
                fence.radius_m, fence.corridor_mode, fence.active = 500, True, True
        seeded_treks.append(trek)

    # One sample customer booking is used for the full role-based presentation.
    sample_trek = seeded_treks[0]
    booking = Booking.query.filter_by(user_id=customer.user_id, trek_id=sample_trek.trek_id, status="Confirmed").first()
    if booking is None:
        booking = Booking.query.filter_by(user_id=customer.user_id, trek_id=sample_trek.trek_id, status="Cancelled").first()
        if booking is None:
            booking = Booking(user_id=customer.user_id, trek_id=sample_trek.trek_id, status="Confirmed")
            db.session.add(booking)
            sample_trek.slots = max(0, sample_trek.slots - 1)
        else:
            booking.status = "Confirmed"
            sample_trek.slots = max(0, sample_trek.slots - 1)
    db.session.flush()
    for family in families:
        access = FamilyAccess.query.filter_by(booking_id=booking.booking_id, family_user_id=family.user_id).first()
        if access is None:
            db.session.add(FamilyAccess(booking_id=booking.booking_id, family_user_id=family.user_id, granted_by_user_id=customer.user_id))
        elif access.revoked_at is not None:
            access.revoked_at, access.granted_at = None, utcnow()

    db.session.commit()
    print("Demo accounts ready: admin, staff, customer, and 3 family viewers.")
    print("Three treks are seeded. All route coordinates are synthetic and must not be used for real navigation.")
