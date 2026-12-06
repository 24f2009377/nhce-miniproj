"""Idempotent seed data for the local TrekTrack classroom demonstration."""
import os
from datetime import date, timedelta

from sqlalchemy import inspect

from run import app
from app.extensions import db
from app.models import Booking, FamilyAccess, Geofence, Trek, TrekCheckpoint, User, utcnow


def ensure_user(email, name, password, role, mobile):
    row = User.query.filter_by(email=email).first()
    if row:
        return row
    row = User(email=email, name=name, password=password, role=role, status="active", mobile=mobile)
    db.session.add(row)
    db.session.flush()
    return row


with app.app_context():
    if not inspect(db.engine).has_table("family_access"):
        raise SystemExit("Run python migrate_db.py first; it backs up an existing SQLite database before schema changes.")

    admin_password = os.environ.get("TREKTRACK_DEMO_ADMIN_PASSWORD", "admin12345")
    admin = ensure_user("admin@gmail.com", "TrekTrack Admin", admin_password, "admin", "9876543200")
    staff = ensure_user("rahul@trek.com", "Rahul Sharma", "staffdemo123", "staff", "9876543210")
    customer = ensure_user("amit@gmail.com", "Amit", "customer123", "user", "9876543213")
    family_accounts = [
        ("family@trek.com", "Riya Sharma"),
        ("family2@trek.com", "Arjun Sharma"),
        ("family3@trek.com", "Meera Sharma"),
    ]
    families = [ensure_user(email, name, "familydemo123", "family", "") for email, name in family_accounts]

    # Convert only the known seeded accounts from the earlier hashed-password demo.
    for account, password in ((admin, admin_password), (staff, "staffdemo123"), (customer, "customer123")) + tuple((account, "familydemo123") for account in families):
        if account.password.startswith(("scrypt:", "pbkdf2:")):
            account.password = password

    start = date.today() + timedelta(days=10)
    trek_specs = [
        ("Kudremukh Trek", "Chikkamagaluru", "Moderate", 2, 2500, 13.17000, 75.25000),
        ("Nandi Hills Sunrise Trek", "Chikkaballapur", "Easy", 1, 900, 13.37000, 77.68300),
        ("Skandagiri Night Trek", "Chikkaballapur", "Hard", 1, 1800, 13.39700, 77.68300),
    ]
    seeded_treks = []
    for offset, (name, place, difficulty, duration, price, base_lat, base_lon) in enumerate(trek_specs):
        trek_start = start + timedelta(days=offset * 3)
        trek = Trek.query.filter_by(trek_name=name, start_date=trek_start).first()
        if not trek:
            trek = Trek(trek_name=name, location=place, difficulty=difficulty, duration=duration, slots=20, price=price, description="Illustrative classroom demo trail. Not for real-world navigation.", staff_id=staff.user_id, status="Open", status_2="Scheduled", start_date=trek_start, end_date=trek_start + timedelta(days=duration - 1))
            db.session.add(trek)
            db.session.flush()
        seeded_treks.append((trek, base_lat, base_lon))
    trek, base_lat, base_lon = seeded_treks[0]

    # A short illustrative polyline makes simulated GPS ready immediately after seeding.
    # These coordinates are only for the software demo, not a verified hiking route.
    trek.start_place = trek.start_place or "Demo trailhead · Kudremukh area"
    trek.start_latitude = trek.start_latitude if trek.start_latitude is not None else 13.17000
    trek.start_longitude = trek.start_longitude if trek.start_longitude is not None else 75.25000
    trek.end_place = trek.end_place or "Demo trail end · Kudremukh area"
    trek.end_latitude = trek.end_latitude if trek.end_latitude is not None else 13.17300
    trek.end_longitude = trek.end_longitude if trek.end_longitude is not None else 75.25400

    checkpoints = {cp.sequence: cp for cp in trek.checkpoints}
    demo_points = [
        (1, "Forest Entry", "Illustrative demo checkpoint", 13.17100, 75.25130),
        (2, "Ridge Viewpoint", "Illustrative demo checkpoint", 13.17200, 75.25270),
    ]
    for sequence, name, description, latitude, longitude in demo_points:
        checkpoint = checkpoints.get(sequence)
        if checkpoint is None:
            checkpoint = TrekCheckpoint(trek_id=trek.trek_id, name=name, description=description, sequence=sequence, active=True)
            db.session.add(checkpoint)
        checkpoint.name = name
        checkpoint.description = description
        checkpoint.latitude = latitude if checkpoint.latitude is None else checkpoint.latitude
        checkpoint.longitude = longitude if checkpoint.longitude is None else checkpoint.longitude
        checkpoint.active = True

    fence = Geofence.query.filter_by(trek_id=trek.trek_id).first()
    if fence is None:
        fence = Geofence(trek_id=trek.trek_id, center_latitude=trek.start_latitude, center_longitude=trek.start_longitude, radius_m=500, corridor_mode=True, active=True)
        db.session.add(fence)
    else:
        fence.center_latitude = trek.start_latitude
        fence.center_longitude = trek.start_longitude
        fence.radius_m = 500
        fence.corridor_mode = True
        fence.active = True

    if not Booking.query.filter_by(user_id=customer.user_id, trek_id=trek.trek_id, status="Confirmed").first():
        if trek.slots > 0 and trek.status == "Open":
            trek.slots -= 1
            db.session.add(Booking(user_id=customer.user_id, trek_id=trek.trek_id, status="Confirmed"))
            db.session.flush()

    booking = Booking.query.filter_by(user_id=customer.user_id, trek_id=trek.trek_id, status="Confirmed").first()
    if booking:
        for family in families:
            access = FamilyAccess.query.filter_by(booking_id=booking.booking_id, family_user_id=family.user_id).first()
            if access and access.revoked_at:
                access.revoked_at, access.granted_at = None, utcnow()
            elif not access:
                db.session.add(FamilyAccess(booking_id=booking.booking_id, family_user_id=family.user_id, granted_by_user_id=customer.user_id))

    db.session.commit()
    print("Demo data is ready. Accounts: admin@gmail.com / TREKTRACK_DEMO_ADMIN_PASSWORD (default admin12345), rahul@trek.com / staffdemo123, amit@gmail.com / customer123, family@trek.com / familydemo123.")
    print("Kudremukh Trek now has illustrative route coordinates and two checkpoints for the simulated GPS demo. These points are not for navigation.")
