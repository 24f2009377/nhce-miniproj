from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.decorators import role_required
from app.extensions import db
from app.models import Booking, CustomerTrackingSession, FamilyAccess, FamilyInvitation, StaffTrackingSession, Trek, User, utcnow
from app.safety.routes import stop_sessions_for_trek

staff = Blueprint("staff", __name__)


@staff.route("/staff/dashboard")
@login_required
@role_required("staff")
def staff_dash():
    treks = Trek.query.filter_by(staff_id=current_user.user_id).all()
    usersc = db.session.query(Booking.user_id).filter(Booking.trek_id.in_([t.trek_id for t in treks] or [-1]), Booking.status == "Confirmed").distinct().count()
    return render_template("staff/dashboard.html", treks=treks, total_treks=len(treks), total_users=usersc, open_treks=sum(t.status == "Open" for t in treks), name=current_user.name)


@staff.route("/staff/treks")
@login_required
@role_required("staff")
def trek():
    treks = Trek.query.filter_by(staff_id=current_user.user_id).all()
    active_ids = {row.trek_id for row in StaffTrackingSession.query.filter_by(staff_user_id=current_user.user_id, stopped_at=None).all()}
    return render_template("staff/treks.html", treks=treks, active_tracking_ids=active_ids, demo_mode=current_app.config.get("TREKTRACK_DEMO_MODE", False))


@staff.route("/staff/edit_trek/<int:trek_id>", methods=["POST"])
@login_required
@role_required("staff")
def edit_trek(trek_id):
    trek = Trek.query.filter_by(trek_id=trek_id, staff_id=current_user.user_id).first_or_404()
    new_status = request.form.get("status", trek.status)
    progress = request.form.get("status_2", trek.status_2)
    if trek.status_2 == "Completed" and progress != "Completed":
        abort(400, description="A completed trek cannot be reopened by staff.")
    if new_status == "Cancelled" and progress == "Completed":
        abort(400, description="Choose either completed or cancelled for the trek.")
    if new_status not in {"Open", "Closed", "Cancelled"} or progress not in {"Scheduled", "In Progress", "Completed", None, ""}:
        flash("Invalid trek status.", "danger")
        return redirect(url_for("staff.trek"))
    if progress == "Completed":
        trek.status_2 = "Completed"
        new_status = "Closed"
        for booking in Booking.query.filter_by(trek_id=trek_id, status="Confirmed").all():
            booking.status = "Completed"
        stop_sessions_for_trek(trek_id)
    elif progress == "In Progress":
        trek.status_2 = "In Progress"
    if new_status == "Cancelled":
        for booking in Booking.query.filter_by(trek_id=trek_id, status="Confirmed").all():
            booking.status = "Cancelled"
            trek.slots += 1
            FamilyAccess.query.filter_by(booking_id=booking.booking_id, revoked_at=None).update({"revoked_at": utcnow()})
            FamilyInvitation.query.filter_by(booking_id=booking.booking_id, status="pending").update({"status": "revoked", "revoked_at": utcnow()})
        stop_sessions_for_trek(trek_id)
    trek.status = new_status
    db.session.commit()
    flash("Trek updated.", "success")
    return redirect(url_for("staff.trek"))


def _assigned_booking(booking_id):
    return Booking.query.join(Trek).filter(Booking.booking_id == booking_id, Trek.staff_id == current_user.user_id).first_or_404()


@staff.route("/staff/booking/Cancel/<int:booking_id>", methods=["POST"])
@login_required
@role_required("staff")
def cancel_booking(booking_id):
    booking = _assigned_booking(booking_id)
    if booking.status == "Confirmed":
        booking.status = "Cancelled"
        booking.trek.slots += 1
        CustomerTrackingSession.query.filter_by(booking_id=booking.booking_id, stopped_at=None).update({"stopped_at": utcnow()})
        FamilyAccess.query.filter_by(booking_id=booking.booking_id, revoked_at=None).update({"revoked_at": utcnow()})
        FamilyInvitation.query.filter_by(booking_id=booking.booking_id, status="pending").update({"status": "revoked", "revoked_at": utcnow()})
        db.session.commit()
    return redirect(url_for("staff.trek"))


@staff.route("/staff/booking/Restore/<int:booking_id>", methods=["POST"])
@login_required
@role_required("staff")
def restore_booking(booking_id):
    booking = _assigned_booking(booking_id)
    duplicate = Booking.query.filter(Booking.user_id == booking.user_id, Booking.trek_id == booking.trek_id, Booking.status.in_(["Confirmed", "Completed"]), Booking.booking_id != booking.booking_id).first()
    if duplicate:
        flash("This customer already has another active or completed booking for this trek.", "warning")
        return redirect(url_for("staff.trek"))
    if booking.status == "Cancelled" and booking.trek.status == "Open" and booking.trek.slots > 0:
        booking.trek.slots -= 1
        booking.status = "Confirmed"
        db.session.commit()
    return redirect(url_for("staff.trek"))


@staff.route("/staff/profile", methods=["GET", "POST"])
@login_required
@role_required("staff")
def profile():
    if request.method == "POST":
        name, email = request.form.get("name", "").strip()[:120], request.form.get("email", "").strip().lower()
        duplicate = User.query.filter(db.func.lower(User.email) == email, User.user_id != current_user.user_id).first()
        if not name or not email or duplicate:
            flash("Enter a name and unique email.", "danger")
            return render_template("staff/profile.html")
        current_user.name, current_user.email = name, email
        current_user.resume_link = request.form.get("resume", "").strip()[:255]
        current_user.mobile = request.form.get("mobile", "").strip()[:30]
        password = request.form.get("new_password", "")
        if password:
            if len(password) < 8:
                flash("Password must be at least 8 characters.", "danger")
                return render_template("staff/profile.html")
            current_user.password = password
        db.session.commit()
        flash("Profile updated.", "success")
    return render_template("staff/profile.html")
