"""Reset seeded TrekTrack demo activity while preserving non-demo data."""
from run import app
from app.extensions import db
from app.models import (
    Booking, CheckpointVisit, CustomerLocation, CustomerTrackingSession, FamilyAccess,
    FamilyInvitation, GeofenceAlert, Notification, StaffLocation, StaffTrackingSession,
    Trek, TrekCheckpoint, Geofence, User
)

DEMO_EMAILS = {"admin@gmail.com", "rahul@trek.com", "amit@gmail.com", "family@trek.com", "family2@trek.com", "family3@trek.com"}
DEMO_TREKS = {"Kudremukh Trek", "Nandi Hills Sunrise Trek", "Skandagiri Night Trek"}

with app.app_context():
    users = User.query.filter(User.email.in_(DEMO_EMAILS)).all()
    user_ids = {u.user_id for u in users}
    treks = Trek.query.filter(Trek.trek_name.in_(DEMO_TREKS)).all()
    trek_ids = {t.trek_id for t in treks}
    bookings = Booking.query.filter(Booking.trek_id.in_(trek_ids)).all() if trek_ids else []
    booking_ids = {b.booking_id for b in bookings}
    if not booking_ids:
        print("No seeded demo bookings found. Running create_initial_data.py will create them.")
    else:
        # Delete dependent event/location rows for only demo treks and bookings.
        alerts = GeofenceAlert.query.filter(GeofenceAlert.booking_id.in_(booking_ids)).all()
        for alert in alerts:
            db.session.delete(alert)
        notifications = Notification.query.filter(Notification.booking_id.in_(booking_ids)).all()
        for note in notifications:
            db.session.delete(note)
        CustomerLocation.query.filter(CustomerLocation.booking_id.in_(booking_ids)).delete(synchronize_session=False)
        CustomerTrackingSession.query.filter(CustomerTrackingSession.booking_id.in_(booking_ids)).delete(synchronize_session=False)
        StaffLocation.query.filter(StaffLocation.trek_id.in_(trek_ids)).delete(synchronize_session=False)
        StaffTrackingSession.query.filter(StaffTrackingSession.trek_id.in_(trek_ids)).delete(synchronize_session=False)
        visits = CheckpointVisit.query.join(TrekCheckpoint).filter(TrekCheckpoint.trek_id.in_(trek_ids)).all()
        for visit in visits:
            db.session.delete(visit)
        for booking in bookings:
            if booking.user_id in user_ids:
                for access in list(booking.family_accesses):
                    db.session.delete(access)
                for invitation in FamilyInvitation.query.filter_by(booking_id=booking.booking_id).all():
                    db.session.delete(invitation)
                booking.status = "Confirmed"
        for trek in treks:
            if trek.trek_name in DEMO_TREKS:
                trek.status, trek.status_2 = "Open", "Scheduled"
                trek.slots = max(trek.slots, 19)
        db.session.commit()

    # Ensure missing sample fixture records are recreated or grants restored.
    print("Demo activity reset. Now run: python create_initial_data.py")
