"""Idempotent demo seed. Run after migrate_db.py."""
import os
from datetime import date, timedelta

from sqlalchemy import inspect

from run import app
from app.extensions import db
from app.models import Booking, FamilyAccess, Trek, TrekCheckpoint, User, utcnow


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
    family = ensure_user("family@trek.com", "Riya Sharma", "familydemo123", "family", "")
    for account, password in ((admin, admin_password), (staff, "staffdemo123"), (customer, "customer123")):
        if account.password.startswith(("scrypt:", "pbkdf2:")):
            account.password = password
    start = date.today() + timedelta(days=10)
    trek = Trek.query.filter_by(trek_name="Kudremukh Trek", start_date=start).first()
    if not trek:
        trek = Trek(trek_name="Kudremukh Trek", location="Chikkamagaluru", difficulty="Moderate", duration=2, slots=20, price=2500, description="Grassland and forest trail. Configure the route and radius in Safety & checkpoints before starting.", staff_id=staff.user_id, status="Open", status_2="Scheduled", start_date=start, end_date=start+timedelta(days=1))
        db.session.add(trek)
        db.session.flush()
    if not Booking.query.filter_by(user_id=customer.user_id, trek_id=trek.trek_id, status="Confirmed").first():
        if trek.slots > 0 and trek.status == "Open":
            trek.slots -= 1
            db.session.add(Booking(user_id=customer.user_id, trek_id=trek.trek_id, status="Confirmed"))
            db.session.flush()
    booking = Booking.query.filter_by(user_id=customer.user_id, trek_id=trek.trek_id, status="Confirmed").first()
    if booking and family.role == "family":
        access = FamilyAccess.query.filter_by(booking_id=booking.booking_id, family_user_id=family.user_id).first()
        if access and access.revoked_at:
            access.revoked_at, access.granted_at = None, utcnow()
        elif not access:
            db.session.add(FamilyAccess(booking_id=booking.booking_id, family_user_id=family.user_id, granted_by_user_id=customer.user_id))
    if not trek.checkpoints:
        db.session.add_all([TrekCheckpoint(trek_id=trek.trek_id, name="Forest Entry", description="Trail access checkpoint", sequence=1), TrekCheckpoint(trek_id=trek.trek_id, name="Ridge Viewpoint", description="Main ridge checkpoint", sequence=2)])
    if family.password.startswith(("scrypt:", "pbkdf2:")):
        family.password = "familydemo123"
    db.session.commit()
    print("Demo data is ready. Accounts: admin@gmail.com / TREKTRACK_DEMO_ADMIN_PASSWORD (default admin12345), rahul@trek.com / staffdemo123, amit@gmail.com / customer123, family@trek.com / familydemo123 (shared with Amit's confirmed trek).")
