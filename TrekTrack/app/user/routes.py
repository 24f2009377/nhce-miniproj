from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError

from app.decorators import role_required
from app.extensions import db
from app.models import Booking, CustomerTrackingSession, FamilyAccess, FamilyInvitation, Notification, Trek, User, utcnow

user = Blueprint("user", __name__)


@user.route("/user/dashboard")
@login_required
@role_required("user")
def user_dash():
    difficulty = request.args.get("difficulty", "")
    location = request.args.get("location", "")
    query = Trek.query.filter(Trek.status == "Open", or_(Trek.status_2.is_(None), Trek.status_2 != "Completed"))
    if difficulty:
        query = query.filter_by(difficulty=difficulty)
    if location:
        query = query.filter_by(location=location)
    treks = query.all()
    locations = [loc[0] for loc in db.session.query(Trek.location).filter(Trek.status == "Open", or_(Trek.status_2.is_(None), Trek.status_2 != "Completed")).distinct().all()]
    bookings = Booking.query.filter_by(user_id=current_user.user_id).order_by(Booking.booking_date.desc()).all()
    booked_trek_ids = [b.trek_id for b in bookings if b.status == "Confirmed"]
    notes = Notification.query.filter_by(recipient_user_id=current_user.user_id).order_by(Notification.created_at.desc()).limit(30).all()
    accesses = FamilyAccess.query.join(Booking).filter(Booking.user_id == current_user.user_id, FamilyAccess.revoked_at.is_(None)).all()
    invitations = FamilyInvitation.query.join(Booking).filter(Booking.user_id == current_user.user_id, FamilyInvitation.status == "pending", FamilyInvitation.expires_at > utcnow()).all()
    invite_url = session.pop("family_invite_url", None)
    return render_template("user/dashboard.html", treks=treks, locations=locations, difficulty=difficulty, location=location, booked_trek_ids=booked_trek_ids, bookings=bookings, notifications=notes, family_accesses=accesses, family_invitations=invitations, invitation_url=invite_url)


@user.route("/book/<int:trek_id>", methods=["POST"])
@login_required
@role_required("user")
def book_trek(trek_id):
    trek = Trek.query.filter_by(trek_id=trek_id).first_or_404()
    if Booking.query.filter(Booking.user_id == current_user.user_id, Booking.trek_id == trek_id, Booking.status.in_(["Confirmed", "Completed"])).first():
        flash("You already have an active or completed booking for this trek.", "warning")
        return redirect(url_for("user.user_dash"))
    changed = db.session.execute(update(Trek).where(Trek.trek_id == trek_id, Trek.status == "Open", Trek.slots > 0, or_(Trek.status_2.is_(None), Trek.status_2 != "Completed")).values(slots=Trek.slots - 1))
    if changed.rowcount != 1:
        db.session.rollback()
        flash("This trek is closed or full.", "danger")
        return redirect(url_for("user.user_dash"))
    db.session.add(Booking(user_id=current_user.user_id, trek_id=trek_id, status="Confirmed"))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("You already have an active booking for this trek.", "warning")
        return redirect(url_for("user.user_dash"))
    flash("Trek booked successfully.", "success")
    return redirect(url_for("user.my_bookings"))


@user.route("/user/history")
@login_required
@role_required("user")
def my_bookings():
    bookings = Booking.query.filter_by(user_id=current_user.user_id).order_by(Booking.booking_date.desc()).all()
    grouped = {name.lower(): [b for b in bookings if b.status == name] for name in ["Confirmed", "Completed", "Cancelled"]}
    invites = FamilyInvitation.query.join(Booking).filter(Booking.user_id == current_user.user_id, FamilyInvitation.status == "pending", FamilyInvitation.expires_at > utcnow()).all()
    accesses = FamilyAccess.query.join(Booking).filter(Booking.user_id == current_user.user_id, FamilyAccess.revoked_at.is_(None)).all()
    notes = Notification.query.filter_by(recipient_user_id=current_user.user_id).order_by(Notification.created_at.desc()).limit(30).all()
    invite_url = session.pop("family_invite_url", None)
    return render_template("user/history.html", confirmed=grouped["confirmed"], completed=grouped["completed"], cancelled=grouped["cancelled"], bookings=bookings, invitations=invites, family_accesses=accesses, notifications=notes, invitation_url=invite_url)


@user.route("/user/booking/<int:booking_id>/cancel", methods=["POST"])
@login_required
@role_required("user")
def cancel_booking(booking_id):
    booking = Booking.query.filter_by(booking_id=booking_id, user_id=current_user.user_id).first_or_404()
    if booking.status != "Confirmed":
        flash("Only a confirmed booking can be cancelled.", "warning")
        return redirect(url_for("user.my_bookings"))
    booking.status = "Cancelled"
    booking.trek.slots += 1
    CustomerTrackingSession.query.filter_by(booking_id=booking_id, stopped_at=None).update({"stopped_at": utcnow()})
    FamilyAccess.query.filter_by(booking_id=booking_id, revoked_at=None).update({"revoked_at": utcnow()})
    FamilyInvitation.query.filter_by(booking_id=booking_id, status="pending").update({"status": "revoked", "revoked_at": utcnow()})
    db.session.commit()
    flash("Booking cancelled successfully.", "success")
    return redirect(url_for("user.my_bookings"))


@user.route("/user/profile", methods=["GET", "POST"])
@login_required
@role_required("user")
def profile():
    if request.method == "POST":
        current_user.name = request.form.get("name", "").strip()[:120]
        email = request.form.get("email", "").strip().lower()
        duplicate = User.query.filter(db.func.lower(User.email) == email, User.user_id != current_user.user_id).first()
        if not current_user.name or not email or duplicate:
            flash("Enter a name and a unique email address.", "danger")
            return render_template("user/profile.html")
        current_user.email = email
        current_user.mobile = request.form.get("mobile", "").strip()[:30]
        new_password = request.form.get("new_password", "")
        if new_password:
            if len(new_password) < 8:
                flash("Password must be at least 8 characters.", "danger")
                return render_template("user/profile.html")
            current_user.password = new_password
        db.session.commit()
        flash("Profile updated.", "success")
    return render_template("user/profile.html")
