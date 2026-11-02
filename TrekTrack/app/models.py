from datetime import date, datetime, timezone

from flask_login import UserMixin
from sqlalchemy import CheckConstraint, Index, UniqueConstraint, text

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model, UserMixin):
    user_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    # Visible plaintext credentials are intentional for this local college demo.
    password = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, index=True)
    status = db.Column(db.String(20), default="active", nullable=False)
    mobile = db.Column(db.String(30), nullable=True)
    resume_link = db.Column(db.String(255), nullable=True)
    bookings = db.relationship("Booking", back_populates="user", lazy=True)

    def get_id(self):
        return str(self.user_id)


class Booking(db.Model):
    booking_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False, index=True)
    trek_id = db.Column(db.Integer, db.ForeignKey("trek.trek_id", ondelete="RESTRICT"), nullable=False, index=True)
    booking_date = db.Column(db.Date, nullable=False, default=date.today)
    status = db.Column(db.String(20), nullable=False, default="Confirmed", index=True)
    user = db.relationship("User", back_populates="bookings")
    trek = db.relationship("Trek", back_populates="bookings")
    family_accesses = db.relationship("FamilyAccess", back_populates="booking", cascade="all, delete-orphan")
    notifications = db.relationship("Notification", back_populates="booking", cascade="all, delete-orphan")
    __table_args__ = (Index("uq_booking_one_active_user_trek", "user_id", "trek_id", unique=True, sqlite_where=text("status IN ('Confirmed', 'Completed')")),)


class Trek(db.Model):
    trek_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    price = db.Column(db.Integer, nullable=False)
    description = db.Column(db.Text, nullable=True)
    trek_name = db.Column(db.String(100), nullable=False)
    location = db.Column(db.String(100), nullable=False)
    status_2 = db.Column(db.String(100), nullable=True)
    difficulty = db.Column(db.String(30), nullable=False)
    duration = db.Column(db.Integer, nullable=False)
    slots = db.Column(db.Integer, nullable=False)
    staff_id = db.Column(db.Integer, db.ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False, index=True)
    status = db.Column(db.String(30), nullable=False, index=True)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    start_place = db.Column(db.String(240))
    start_latitude = db.Column(db.Float)
    start_longitude = db.Column(db.Float)
    end_place = db.Column(db.String(240))
    end_latitude = db.Column(db.Float)
    end_longitude = db.Column(db.Float)
    bookings = db.relationship("Booking", back_populates="trek", lazy=True)
    staff = db.relationship("User", foreign_keys=[staff_id], backref="treks")
    checkpoints = db.relationship("TrekCheckpoint", back_populates="trek", cascade="all, delete-orphan", order_by="TrekCheckpoint.sequence")
    geofence = db.relationship("Geofence", back_populates="trek", uselist=False, cascade="all, delete-orphan")


class FamilyInvitation(db.Model):
    invitation_id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("booking.booking_id", ondelete="CASCADE"), nullable=False, index=True)
    invited_email = db.Column(db.String(254), nullable=False, index=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    accepted_at = db.Column(db.DateTime)
    revoked_at = db.Column(db.DateTime)
    booking = db.relationship("Booking")


class FamilyAccess(db.Model):
    access_id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("booking.booking_id", ondelete="CASCADE"), nullable=False, index=True)
    family_user_id = db.Column(db.Integer, db.ForeignKey("user.user_id", ondelete="CASCADE"), nullable=False, index=True)
    granted_by_user_id = db.Column(db.Integer, db.ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False)
    granted_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    revoked_at = db.Column(db.DateTime)
    booking = db.relationship("Booking", back_populates="family_accesses")
    family_user = db.relationship("User", foreign_keys=[family_user_id])
    __table_args__ = (UniqueConstraint("booking_id", "family_user_id", name="uq_family_access_booking_user"),)


class StaffTrackingSession(db.Model):
    session_id = db.Column(db.Integer, primary_key=True)
    trek_id = db.Column(db.Integer, db.ForeignKey("trek.trek_id", ondelete="CASCADE"), nullable=False, index=True)
    staff_user_id = db.Column(db.Integer, db.ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False)
    started_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    stopped_at = db.Column(db.DateTime, index=True)
    trek = db.relationship("Trek")
    staff_user = db.relationship("User")
    __table_args__ = (Index("ix_staff_session_trek_active", "trek_id", "stopped_at"),)


class StaffLocation(db.Model):
    location_id = db.Column(db.Integer, primary_key=True)
    trek_id = db.Column(db.Integer, db.ForeignKey("trek.trek_id", ondelete="CASCADE"), nullable=False)
    staff_user_id = db.Column(db.Integer, db.ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey("staff_tracking_session.session_id", ondelete="CASCADE"), nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    accuracy_m = db.Column(db.Float)
    recorded_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    __table_args__ = (CheckConstraint("latitude >= -90 AND latitude <= 90", name="ck_staff_latitude"), CheckConstraint("longitude >= -180 AND longitude <= 180", name="ck_staff_longitude"), Index("ix_staff_location_session_time", "session_id", "recorded_at"))


class TrekCheckpoint(db.Model):
    checkpoint_id = db.Column(db.Integer, primary_key=True)
    trek_id = db.Column(db.Integer, db.ForeignKey("trek.trek_id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text)
    sequence = db.Column(db.Integer, nullable=False)
    # Optional for legacy rows; admins can add precise GPS coordinates on the safety map.
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    active = db.Column(db.Boolean, nullable=False, default=True)
    trek = db.relationship("Trek", back_populates="checkpoints")
    visits = db.relationship("CheckpointVisit", back_populates="checkpoint", cascade="all, delete-orphan")
    __table_args__ = (UniqueConstraint("trek_id", "sequence", name="uq_checkpoint_trek_sequence"),)


class CheckpointVisit(db.Model):
    visit_id = db.Column(db.Integer, primary_key=True)
    checkpoint_id = db.Column(db.Integer, db.ForeignKey("trek_checkpoint.checkpoint_id", ondelete="CASCADE"), nullable=False, unique=True)
    staff_user_id = db.Column(db.Integer, db.ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False)
    reached_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    checkpoint = db.relationship("TrekCheckpoint", back_populates="visits")
    staff_user = db.relationship("User")


class Notification(db.Model):
    notification_id = db.Column(db.Integer, primary_key=True)
    recipient_user_id = db.Column(db.Integer, db.ForeignKey("user.user_id", ondelete="CASCADE"), nullable=False, index=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("booking.booking_id", ondelete="CASCADE"), nullable=False, index=True)
    checkpoint_visit_id = db.Column(db.Integer, db.ForeignKey("checkpoint_visit.visit_id", ondelete="CASCADE"))
    title = db.Column(db.String(120), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    read_at = db.Column(db.DateTime)
    recipient = db.relationship("User")
    booking = db.relationship("Booking", back_populates="notifications")
    __table_args__ = (UniqueConstraint("recipient_user_id", "checkpoint_visit_id", name="uq_notification_recipient_visit"), Index("ix_notification_recipient_time", "recipient_user_id", "created_at"))


class Geofence(db.Model):
    geofence_id = db.Column(db.Integer, primary_key=True)
    trek_id = db.Column(db.Integer, db.ForeignKey("trek.trek_id", ondelete="CASCADE"), nullable=False, unique=True)
    center_latitude = db.Column(db.Float, nullable=False)
    center_longitude = db.Column(db.Float, nullable=False)
    radius_m = db.Column(db.Float, nullable=False)
    corridor_mode = db.Column(db.Boolean, nullable=False, default=True)
    active = db.Column(db.Boolean, nullable=False, default=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    trek = db.relationship("Trek", back_populates="geofence")
    __table_args__ = (CheckConstraint("center_latitude >= -90 AND center_latitude <= 90", name="ck_geofence_latitude"), CheckConstraint("center_longitude >= -180 AND center_longitude <= 180", name="ck_geofence_longitude"), CheckConstraint("radius_m > 0", name="ck_geofence_radius"),)


class CustomerTrackingSession(db.Model):
    session_id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("booking.booking_id", ondelete="CASCADE"), nullable=False, index=True)
    customer_user_id = db.Column(db.Integer, db.ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False)
    consented_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    stopped_at = db.Column(db.DateTime, index=True)
    booking = db.relationship("Booking")
    customer = db.relationship("User")


class CustomerLocation(db.Model):
    location_id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("booking.booking_id", ondelete="CASCADE"), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey("customer_tracking_session.session_id", ondelete="CASCADE"), nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    accuracy_m = db.Column(db.Float)
    recorded_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    __table_args__ = (CheckConstraint("latitude >= -90 AND latitude <= 90", name="ck_customer_latitude"), CheckConstraint("longitude >= -180 AND longitude <= 180", name="ck_customer_longitude"), Index("ix_customer_location_booking_time", "booking_id", "recorded_at"))


class GeofenceAlert(db.Model):
    alert_id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey("booking.booking_id", ondelete="CASCADE"), nullable=False, index=True)
    customer_user_id = db.Column(db.Integer, db.ForeignKey("user.user_id", ondelete="RESTRICT"), nullable=False)
    trek_id = db.Column(db.Integer, db.ForeignKey("trek.trek_id", ondelete="RESTRICT"), nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    distance_m = db.Column(db.Float, nullable=False)
    detected_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    admin_response = db.Column(db.Text)
    acknowledged_by_user_id = db.Column(db.Integer, db.ForeignKey("user.user_id", ondelete="SET NULL"))
    acknowledged_at = db.Column(db.DateTime)
    closed_by_user_id = db.Column(db.Integer, db.ForeignKey("user.user_id", ondelete="SET NULL"))
    closed_at = db.Column(db.DateTime)
    customer = db.relationship("User", foreign_keys=[customer_user_id])
    booking = db.relationship("Booking")
    trek = db.relationship("Trek")
    __table_args__ = (Index("ix_geofence_alert_status_time", "status", "detected_at"), Index("ix_geofence_alert_booking_status", "booking_id", "status"))

