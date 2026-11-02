import hashlib
import secrets
from datetime import timedelta

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user

from app.decorators import role_required
from app.extensions import db
from app.models import Booking, FamilyAccess, FamilyInvitation, User, utcnow

family = Blueprint("family", __name__)


@family.route("/family/dashboard")
@login_required
@role_required("family")
def dashboard():
    accesses = FamilyAccess.query.join(Booking).filter(FamilyAccess.family_user_id == current_user.user_id, FamilyAccess.revoked_at.is_(None), Booking.status != "Cancelled").all()
    return render_template("family/dashboard.html", accesses=accesses)


@family.route("/user/booking/<int:booking_id>/family/invite", methods=["POST"])
@login_required
@role_required("user")
def invite(booking_id):
    booking = Booking.query.filter_by(booking_id=booking_id, user_id=current_user.user_id).first_or_404()
    email = request.form.get("email", "").strip().lower()
    if booking.status != "Confirmed" or booking.trek.status == "Cancelled" or booking.trek.status_2 == "Completed":
        flash("Family access is available only for an active booking.", "danger")
        return redirect(url_for("user.my_bookings"))
    if not email or len(email) > 254 or "@" not in email or email == current_user.email.lower():
        flash("Enter another valid email address.", "danger")
        return redirect(url_for("user.my_bookings"))
    existing_user = User.query.filter(db.func.lower(User.email) == email).first()
    if existing_user and existing_user.role != "family":
        flash("That email is already used by a non-family account. Use a separate family email.", "warning")
        return redirect(url_for("user.my_bookings"))
    if existing_user and FamilyAccess.query.filter_by(booking_id=booking_id, family_user_id=existing_user.user_id, revoked_at=None).first():
        flash("That family account already has access to this booking.", "info")
        return redirect(url_for("user.my_bookings"))
    expired_count = FamilyInvitation.query.filter_by(booking_id=booking_id, invited_email=email, status="pending").filter(FamilyInvitation.expires_at <= utcnow()).update({"status": "expired"})
    if expired_count:
        db.session.commit()
    if FamilyInvitation.query.filter_by(booking_id=booking_id, invited_email=email, status="pending").filter(FamilyInvitation.expires_at > utcnow()).first():
        flash("A valid invitation for that email already exists.", "warning")
        return redirect(url_for("user.my_bookings"))
    token = secrets.token_urlsafe(32)
    inv = FamilyInvitation(booking_id=booking_id, invited_email=email, token_hash=hashlib.sha256(token.encode()).hexdigest(), expires_at=utcnow() + timedelta(days=7))
    db.session.add(inv)
    db.session.commit()
    # This demonstrator has no outbound mail service; reveal the one-time invite URL to the booking owner.
    session["family_invite_url"] = url_for("family.accept_invitation", token=token, _external=True)
    flash("Invitation created. Share the one-time link shown below with the invited person.", "success")
    return redirect(url_for("user.my_bookings"))


@family.route("/family/invitation/<token>", methods=["GET", "POST"])
def accept_invitation(token):
    digest = hashlib.sha256(token.encode()).hexdigest()
    invitation = FamilyInvitation.query.filter_by(token_hash=digest, status="pending").first()
    if not invitation:
        abort(404, description="Invitation is invalid or has already been used.")
    if invitation.expires_at <= utcnow():
        return render_template("family/accept.html", invitation=None, expired=True), 410
    existing = User.query.filter(db.func.lower(User.email) == invitation.invited_email.lower()).first()
    if request.method == "GET":
        if current_user.is_authenticated:
            if current_user.role != "family" or current_user.email.lower() != invitation.invited_email.lower():
                abort(403, description="Sign in with the invited family email to accept this invitation.")
        return render_template("family/accept.html", invitation=invitation, existing=existing, expired=False, authenticated=current_user.is_authenticated)
    if current_user.is_authenticated:
        if current_user.role != "family" or current_user.email.lower() != invitation.invited_email.lower():
            abort(403, description="Sign in with the invited family email to accept this invitation.")
        _grant(invitation, current_user)
        flash("Family access accepted.", "success")
        return redirect(url_for("family.dashboard"))
    if existing:
        flash("Sign in to the invited family account, then reopen this invitation link.", "warning")
        return redirect(url_for("auth.login"))
    name = request.form.get("name", "").strip()
    password = request.form.get("password", "")
    if not name or len(name) > 120 or len(password) < 8:
        flash("Enter your name and a password of at least 8 characters.", "danger")
        return redirect(url_for("family.accept_invitation", token=token))
    # The original user.mobile column is NOT NULL; keep compatibility with existing SQLite files.
    account = User(name=name, email=invitation.invited_email, password=password, role="family", status="active", mobile="")
    db.session.add(account)
    db.session.flush()
    _grant(invitation, account)
    db.session.commit()
    session.clear()
    session["csrf_token"] = secrets.token_urlsafe(32)
    login_user(account, fresh=True)
    flash("Your family account is ready. Access is limited to the invited booking.", "success")
    return redirect(url_for("family.dashboard"))


def _grant(invitation, account):
    if account.role != "family" or account.email.lower() != invitation.invited_email.lower():
        abort(403)
    access = FamilyAccess.query.filter_by(booking_id=invitation.booking_id, family_user_id=account.user_id).first()
    if access:
        access.revoked_at = None
        access.granted_at = utcnow()
        access.granted_by_user_id = invitation.booking.user_id
    else:
        access = FamilyAccess(booking_id=invitation.booking_id, family_user_id=account.user_id, granted_by_user_id=invitation.booking.user_id)
        db.session.add(access)
    invitation.status = "accepted"
    invitation.accepted_at = utcnow()
    db.session.commit()


@family.route("/user/family-access/<int:access_id>/revoke", methods=["POST"])
@login_required
@role_required("user")
def revoke(access_id):
    access = FamilyAccess.query.join(Booking).filter(FamilyAccess.access_id == access_id, Booking.user_id == current_user.user_id, FamilyAccess.revoked_at.is_(None)).first_or_404()
    access.revoked_at = utcnow()
    db.session.commit()
    flash("Family access revoked.", "success")
    return redirect(url_for("user.my_bookings"))


@family.route("/user/family-invitation/<int:invitation_id>/revoke", methods=["POST"])
@login_required
@role_required("user")
def revoke_invitation(invitation_id):
    invitation = FamilyInvitation.query.join(Booking).filter(FamilyInvitation.invitation_id == invitation_id, Booking.user_id == current_user.user_id, FamilyInvitation.status == "pending").first_or_404()
    invitation.status = "revoked"
    invitation.revoked_at = utcnow()
    db.session.commit()
    flash("Pending family invitation revoked.", "success")
    return redirect(url_for("user.my_bookings"))
