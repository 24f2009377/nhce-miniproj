import math
from datetime import timedelta

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.decorators import role_required
from app.extensions import db
from app.models import (Booking, CheckpointVisit, CustomerLocation, CustomerTrackingSession,
                        FamilyAccess, Geofence, GeofenceAlert, Notification, StaffLocation,
                        StaffTrackingSession, Trek, TrekCheckpoint, User, utcnow)

safety = Blueprint("safety", __name__)
STALE_AFTER_SECONDS = 180


def _coordinates():
    try:
        lat, lon = float(request.json["latitude"]), float(request.json["longitude"])
        acc = float(request.json.get("accuracy", 0) or 0)
        if not math.isfinite(lat) or not math.isfinite(lon) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError
        if not math.isfinite(acc) or acc < 0 or acc > 100000:
            raise ValueError
        return lat, lon, acc
    except (TypeError, ValueError, KeyError, AttributeError):
        abort(400, description="Valid latitude and longitude are required.")


def _distance_m(lat1, lon1, lat2, lon2):
    earth = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * earth * math.asin(min(1.0, math.sqrt(a)))


def _route_points(trek):
    points = []
    if trek.start_latitude is not None and trek.start_longitude is not None:
        points.append((trek.start_latitude, trek.start_longitude))
    points.extend((cp.latitude, cp.longitude) for cp in trek.checkpoints if cp.active and cp.latitude is not None and cp.longitude is not None)
    if trek.end_latitude is not None and trek.end_longitude is not None:
        points.append((trek.end_latitude, trek.end_longitude))
    return points


def _distance_to_route_m(lat, lon, points):
    if len(points) < 2:
        return _distance_m(lat, lon, *points[0]) if points else float("inf")
    earth = 6371000.0
    best = float("inf")
    for (a_lat, a_lon), (b_lat, b_lon) in zip(points, points[1:]):
        scale = math.cos(math.radians((lat + a_lat + b_lat) / 3))
        ax, ay = math.radians(a_lon - lon) * earth * scale, math.radians(a_lat - lat) * earth
        bx, by = math.radians(b_lon - lon) * earth * scale, math.radians(b_lat - lat) * earth
        dx, dy = bx - ax, by - ay
        denom = dx * dx + dy * dy
        t = max(0.0, min(1.0, -(ax * dx + ay * dy) / denom)) if denom else 0.0
        best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return best


def _notify_checkpoint(checkpoint, staff_user_id, reached_at):
    visit = CheckpointVisit(checkpoint=checkpoint, staff_user_id=staff_user_id, reached_at=reached_at)
    db.session.add(visit)
    db.session.flush()
    for booking in Booking.query.filter_by(trek_id=checkpoint.trek_id, status="Confirmed").all():
        recipients = {booking.user_id}
        recipients.update(a.family_user_id for a in FamilyAccess.query.filter_by(booking_id=booking.booking_id, revoked_at=None).all())
        for recipient_id in recipients:
            db.session.add(Notification(recipient_user_id=recipient_id, booking_id=booking.booking_id, checkpoint_visit_id=visit.visit_id, title="Checkpoint reached", message=f"Trekking group has successfully reached {checkpoint.name}.", created_at=reached_at))
    return visit


def _auto_reach_checkpoint(trek, staff_user_id, lat, lon, accuracy, now):
    if accuracy > 60:
        return None
    checkpoint = next((cp for cp in trek.checkpoints if cp.active and not cp.visits and cp.latitude is not None and cp.longitude is not None), None)
    if not checkpoint or _distance_m(lat, lon, checkpoint.latitude, checkpoint.longitude) > max(50, min(100, accuracy + 30)):
        return None
    return _notify_checkpoint(checkpoint, staff_user_id, now)


def stop_sessions_for_trek(trek_id):
    now = utcnow()
    StaffTrackingSession.query.filter_by(trek_id=trek_id, stopped_at=None).update({"stopped_at": now})
    sessions = CustomerTrackingSession.query.join(Booking).filter(Booking.trek_id == trek_id, CustomerTrackingSession.stopped_at.is_(None)).all()
    for tracking in sessions:
        tracking.stopped_at = now


@safety.route("/safety/staff/<int:trek_id>/start", methods=["POST"])
@login_required
@role_required("staff")
def staff_start(trek_id):
    trek = Trek.query.filter_by(trek_id=trek_id, staff_id=current_user.user_id).first_or_404()
    if trek.status == "Cancelled" or trek.status_2 == "Completed":
        abort(400, description="Location sharing cannot start for a completed or cancelled trek.")
    if len(_route_points(trek)) < 2:
        abort(400, description="The administrator must set the trek start and end points before it can start.")
    live = StaffTrackingSession.query.filter_by(trek_id=trek_id, stopped_at=None).first()
    if not live:
        trek.status_2 = "In Progress"
        db.session.add(StaffTrackingSession(trek_id=trek_id, staff_user_id=current_user.user_id))
        db.session.commit()
    return jsonify(ok=True, message="Staff location sharing started.")


@safety.route("/safety/staff/<int:trek_id>/stop", methods=["POST"])
@login_required
@role_required("staff")
def staff_stop(trek_id):
    trek = Trek.query.filter_by(trek_id=trek_id, staff_id=current_user.user_id).first_or_404()
    active = StaffTrackingSession.query.filter_by(trek_id=trek_id, staff_user_id=current_user.user_id, stopped_at=None).first()
    if not active:
        abort(400, description="This trek is not currently in progress.")
    now = utcnow()
    active.stopped_at = now
    trek.status_2, trek.status = "Completed", "Closed"
    Booking.query.filter_by(trek_id=trek_id, status="Confirmed").update({"status": "Completed"})
    for customer_session in CustomerTrackingSession.query.join(Booking).filter(Booking.trek_id == trek_id, CustomerTrackingSession.stopped_at.is_(None)).all():
        customer_session.stopped_at = now
    db.session.commit()
    return jsonify(ok=True, message="Location sharing stopped.")


@safety.route("/safety/staff/<int:trek_id>/location", methods=["POST"])
@login_required
@role_required("staff")
def staff_location_update(trek_id):
    trek = Trek.query.filter_by(trek_id=trek_id, staff_id=current_user.user_id).first_or_404()
    active = StaffTrackingSession.query.filter_by(trek_id=trek_id, staff_user_id=current_user.user_id, stopped_at=None).first()
    if not active or trek.status == "Cancelled" or trek.status_2 == "Completed":
        abort(403, description="No active location-sharing session for this assigned trek.")
    lat, lon, accuracy = _coordinates()
    now = utcnow()
    db.session.add(StaffLocation(trek_id=trek_id, staff_user_id=current_user.user_id, session_id=active.session_id, latitude=lat, longitude=lon, accuracy_m=accuracy, recorded_at=now))
    checkpoint = _auto_reach_checkpoint(trek, current_user.user_id, lat, lon, accuracy, now)
    db.session.commit()
    return jsonify(ok=True, recorded_at=now.isoformat() + "Z", checkpoint_reached=checkpoint.checkpoint.name if checkpoint else None, checkpoint_sequence=checkpoint.checkpoint.sequence if checkpoint else None)


@safety.route("/safety/family/booking/<int:booking_id>/staff-location")
@login_required
@role_required("family")
def family_staff_location(booking_id):
    access = FamilyAccess.query.filter_by(booking_id=booking_id, family_user_id=current_user.user_id, revoked_at=None).first_or_404()
    booking = Booking.query.filter_by(booking_id=access.booking_id).first_or_404()
    if booking.status != "Confirmed" or booking.trek.status == "Cancelled" or booking.trek.status_2 == "Completed":
        return jsonify(available=False, reason="Trek tracking has ended."), 200
    active = StaffTrackingSession.query.filter_by(trek_id=booking.trek_id, stopped_at=None).first()
    if not active:
        return jsonify(available=False, reason="Staff is not currently sharing a location."), 200
    latest = StaffLocation.query.filter_by(session_id=active.session_id).order_by(StaffLocation.recorded_at.desc()).first()
    if not latest:
        return jsonify(available=False, reason="Waiting for the first GPS update."), 200
    age = max(0, (utcnow() - latest.recorded_at).total_seconds())
    path = StaffLocation.query.filter_by(session_id=active.session_id).order_by(StaffLocation.recorded_at.desc()).limit(500).all()
    path.reverse()
    checkpoints = [{"id": cp.checkpoint_id, "lat": cp.latitude, "lon": cp.longitude, "name": cp.name, "sequence": cp.sequence, "reached": bool(cp.visits)} for cp in booking.trek.checkpoints if cp.active and cp.latitude is not None and cp.longitude is not None]
    return jsonify(available=True, stale=age > STALE_AFTER_SECONDS, latitude=latest.latitude, longitude=latest.longitude, accuracy_m=latest.accuracy_m, recorded_at=latest.recorded_at.isoformat() + "Z", age_seconds=int(age), staff_name=active.staff_user.name, path=[[row.latitude, row.longitude] for row in path], checkpoints=checkpoints)


@safety.route("/safety/customer/booking/<int:booking_id>/start", methods=["POST"])
@login_required
@role_required("user")
def customer_start(booking_id):
    booking = Booking.query.filter_by(booking_id=booking_id, user_id=current_user.user_id).first_or_404()
    if booking.status != "Confirmed" or booking.trek.status == "Cancelled" or booking.trek.status_2 != "In Progress":
        abort(400, description="Customer location sharing is available only during an active booking.")
    fence = Geofence.query.filter_by(trek_id=booking.trek_id, active=True).first()
    if not fence or not fence.corridor_mode or len(_route_points(booking.trek)) < 2:
        abort(400, description="Customer monitoring needs an active route corridor configured by an administrator.")
    if request.json is None or request.json.get("consent") is not True:
        abort(400, description="Explicit consent is required before tracking starts.")
    session_row = CustomerTrackingSession.query.filter_by(booking_id=booking_id, customer_user_id=current_user.user_id, stopped_at=None).first()
    if not session_row:
        session_row = CustomerTrackingSession(booking_id=booking_id, customer_user_id=current_user.user_id, consented_at=utcnow())
        db.session.add(session_row)
        db.session.commit()
    return jsonify(ok=True, message="Customer location sharing started in this foreground browser session.")


@safety.route("/safety/customer/booking/<int:booking_id>/stop", methods=["POST"])
@login_required
@role_required("user")
def customer_stop(booking_id):
    Booking.query.filter_by(booking_id=booking_id, user_id=current_user.user_id).first_or_404()
    CustomerTrackingSession.query.filter_by(booking_id=booking_id, customer_user_id=current_user.user_id, stopped_at=None).update({"stopped_at": utcnow()})
    db.session.commit()
    return jsonify(ok=True, message="Customer location sharing stopped.")


@safety.route("/safety/customer/booking/<int:booking_id>/location", methods=["POST"])
@login_required
@role_required("user")
def customer_location_update(booking_id):
    booking = Booking.query.filter_by(booking_id=booking_id, user_id=current_user.user_id).first_or_404()
    active = CustomerTrackingSession.query.filter_by(booking_id=booking_id, customer_user_id=current_user.user_id, stopped_at=None).first()
    if not active or booking.status != "Confirmed" or booking.trek.status == "Cancelled" or booking.trek.status_2 == "Completed":
        abort(403, description="Customer tracking is not active for this booking.")
    lat, lon, accuracy = _coordinates()
    now = utcnow()
    db.session.add(CustomerLocation(booking_id=booking_id, session_id=active.session_id, latitude=lat, longitude=lon, accuracy_m=accuracy, recorded_at=now))
    fence = Geofence.query.filter_by(trek_id=booking.trek_id, active=True).first()
    alert_created = False
    if fence and fence.corridor_mode:
        distance = _distance_to_route_m(lat, lon, _route_points(booking.trek))
        open_alert = GeofenceAlert.query.filter(GeofenceAlert.booking_id == booking_id, GeofenceAlert.status.in_(["active", "acknowledged", "closed"])).first()
        if distance > fence.radius_m:
            if not open_alert:
                alert = GeofenceAlert(booking_id=booking_id, customer_user_id=current_user.user_id, trek_id=booking.trek_id, latitude=lat, longitude=lon, distance_m=distance, detected_at=now)
                db.session.add(alert)
                db.session.flush()
                for admin_user in User.query.filter_by(role="admin", status="active").all():
                    db.session.add(Notification(recipient_user_id=admin_user.user_id, booking_id=booking_id, title="Customer route corridor alert", message=f"A customer location update is {distance:.0f} m from the permitted route for {booking.trek.trek_name}, outside its {fence.radius_m:.0f} m radius.", created_at=now))
                alert_created = True
            else:
                # Keep one alert for this continuous breach; retain its first coordinate and timestamp.
                pass
        elif open_alert and open_alert.status != "resolved":
            open_alert.status = "resolved"
            open_alert.closed_at = open_alert.closed_at or now
            open_alert.admin_response = (open_alert.admin_response or "") + "\nCustomer location returned within the route corridor."
    db.session.commit()
    return jsonify(ok=True, alert_created=alert_created, recorded_at=now.isoformat() + "Z")



def _demo_customer_session(booking):
    row = CustomerTrackingSession.query.filter_by(
        booking_id=booking.booking_id, customer_user_id=booking.user_id, stopped_at=None
    ).first()
    if not row:
        row = CustomerTrackingSession(
            booking_id=booking.booking_id, customer_user_id=booking.user_id, consented_at=utcnow()
        )
        db.session.add(row)
        db.session.flush()
    return row


@safety.route("/safety/demo/booking/<int:booking_id>/customer-outside", methods=["POST"])
@login_required
@role_required("staff")
def demo_customer_outside(booking_id):
    """Exercise the normal geofence alert/notification path with an explicit demo location."""
    if not current_app.config.get("TREKTRACK_DEMO_MODE"):
        abort(404)
    booking = Booking.query.join(Trek).filter(
        Booking.booking_id == booking_id, Booking.status == "Confirmed", Trek.staff_id == current_user.user_id
    ).first_or_404()
    trek = booking.trek
    fence = Geofence.query.filter_by(trek_id=trek.trek_id, active=True).first()
    route = _route_points(trek)
    if not fence or not fence.corridor_mode or len(route) < 2:
        abort(400, description="The trek needs an active route corridor before the alert simulation can run.")
    lat, lon = route[1][0] + 0.012, route[1][1] + 0.010
    distance = _distance_to_route_m(lat, lon, route)
    now = utcnow()
    # A demo-only consent session is created for the sample event; no real device location is read.
    tracking = _demo_customer_session(booking)
    db.session.add(CustomerLocation(
        booking_id=booking.booking_id, session_id=tracking.session_id,
        latitude=lat, longitude=lon, accuracy_m=5, recorded_at=now
    ))
    existing = GeofenceAlert.query.filter(
        GeofenceAlert.booking_id == booking.booking_id,
        GeofenceAlert.status.in_(["active", "acknowledged"])
    ).first()
    if existing:
        existing.latitude, existing.longitude, existing.distance_m = lat, lon, distance
        existing.detected_at = now
        alert = existing
    else:
        alert = GeofenceAlert(
            booking_id=booking.booking_id, customer_user_id=booking.user_id, trek_id=trek.trek_id,
            latitude=lat, longitude=lon, distance_m=distance, detected_at=now
        )
        db.session.add(alert)
    for admin_user in User.query.filter_by(role="admin", status="active").all():
        db.session.add(Notification(
            recipient_user_id=admin_user.user_id, booking_id=booking.booking_id,
            title="DEMO · Customer left route corridor",
            message=f"Simulated customer location is {distance:.0f} m outside the permitted route corridor for {trek.trek_name}. Review the alert in Safety operations.",
            created_at=now
        ))
    db.session.commit()
    return jsonify(ok=True, alert_created=True, distance_m=round(distance), latitude=lat, longitude=lon)


@safety.route("/admin/safety", methods=["GET"])
@login_required
@role_required("admin")
def admin_safety():
    treks = Trek.query.order_by(Trek.start_date.desc()).all()
    alerts = GeofenceAlert.query.filter(GeofenceAlert.status.in_(["active", "acknowledged"])).order_by(GeofenceAlert.detected_at.desc()).all()
    alert_history = GeofenceAlert.query.filter(GeofenceAlert.status.in_(["closed", "resolved"])).order_by(GeofenceAlert.detected_at.desc()).limit(50).all()
    visits = CheckpointVisit.query.join(TrekCheckpoint).join(Trek).order_by(CheckpointVisit.reached_at.desc()).limit(100).all()
    notifications = Notification.query.filter_by(recipient_user_id=current_user.user_id).order_by(Notification.created_at.desc()).limit(50).all()
    return render_template("admin/safety.html", treks=treks, alerts=alerts, alert_history=alert_history, visits=visits, notifications=notifications)


@safety.route("/admin/trek/<int:trek_id>/checkpoint", methods=["POST"])
@login_required
@role_required("admin")
def checkpoint_create(trek_id):
    trek = Trek.query.filter_by(trek_id=trek_id).first_or_404()
    if trek.status_2 == "In Progress":
        abort(400, description="Checkpoints cannot be changed while the trek is in progress.")
    name = request.form.get("name", "").strip()
    desc = request.form.get("description", "").strip()
    try:
        sequence = int(request.form.get("sequence", ""))
        lat, lon = float(request.form.get("latitude", "")), float(request.form.get("longitude", ""))
        if sequence < 1 or sequence > 10000 or not name or len(name) > 120 or not math.isfinite(lat) or not math.isfinite(lon) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError
    except ValueError:
        flash("Checkpoint needs a name, positive sequence, and valid map coordinates.", "danger")
        return redirect(url_for("safety.admin_safety"))
    if TrekCheckpoint.query.filter_by(trek_id=trek_id, sequence=sequence).first():
        flash("That checkpoint sequence is already used on this trek.", "warning")
        return redirect(url_for("safety.admin_safety"))
    db.session.add(TrekCheckpoint(trek=trek, name=name, description=desc[:1000], sequence=sequence, latitude=lat, longitude=lon))
    db.session.commit()
    flash("Checkpoint created.", "success")
    return redirect(url_for("safety.admin_safety"))


@safety.route("/admin/checkpoint/<int:checkpoint_id>/edit", methods=["POST"])
@login_required
@role_required("admin")
def checkpoint_edit(checkpoint_id):
    checkpoint = TrekCheckpoint.query.filter_by(checkpoint_id=checkpoint_id).first_or_404()
    if checkpoint.trek.status_2 == "In Progress":
        abort(400, description="Checkpoints cannot be changed while the trek is in progress.")
    name = request.form.get("name", "").strip()
    desc = request.form.get("description", "").strip()
    try:
        sequence = int(request.form.get("sequence", ""))
        lat, lon = float(request.form.get("latitude", "")), float(request.form.get("longitude", ""))
        if not name or len(name) > 120 or sequence < 1 or not math.isfinite(lat) or not math.isfinite(lon) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError
        duplicate = TrekCheckpoint.query.filter(TrekCheckpoint.trek_id == checkpoint.trek_id, TrekCheckpoint.sequence == sequence, TrekCheckpoint.checkpoint_id != checkpoint_id).first()
        if duplicate:
            raise ValueError
    except ValueError:
        flash("Use a unique positive sequence, valid checkpoint name, and valid map coordinates.", "danger")
        return redirect(url_for("safety.admin_safety"))
    checkpoint.name, checkpoint.description, checkpoint.sequence = name, desc[:1000], sequence
    checkpoint.latitude, checkpoint.longitude = lat, lon
    db.session.commit()
    return redirect(url_for("safety.admin_safety"))


@safety.route("/admin/checkpoint/<int:checkpoint_id>/delete", methods=["POST"])
@login_required
@role_required("admin")
def checkpoint_delete(checkpoint_id):
    checkpoint = TrekCheckpoint.query.filter_by(checkpoint_id=checkpoint_id).first_or_404()
    if checkpoint.trek.status_2 == "In Progress":
        abort(400, description="Checkpoints cannot be changed while the trek is in progress.")
    if checkpoint.visits:
        checkpoint.active = False
    else:
        db.session.delete(checkpoint)
    db.session.commit()
    flash("Checkpoint removed from the active list.", "success")
    return redirect(url_for("safety.admin_safety"))


@safety.route("/staff/checkpoint/<int:checkpoint_id>/reached", methods=["POST"])
@login_required
@role_required("staff")
def checkpoint_reached(checkpoint_id):
    checkpoint = TrekCheckpoint.query.join(Trek).filter(TrekCheckpoint.checkpoint_id == checkpoint_id, Trek.staff_id == current_user.user_id, TrekCheckpoint.active.is_(True)).first_or_404()
    if checkpoint.trek.status == "Cancelled" or checkpoint.trek.status_2 == "Completed":
        abort(400, description="Checkpoints cannot be completed for a finished trek.")
    if checkpoint.visits:
        flash("This checkpoint has already been marked reached.", "info")
        return redirect(url_for("staff.trek"))
    visit = CheckpointVisit(checkpoint=checkpoint, staff_user_id=current_user.user_id, reached_at=utcnow())
    db.session.add(visit)
    db.session.flush()
    trek = checkpoint.trek
    for booking in Booking.query.filter_by(trek_id=trek.trek_id, status="Confirmed").all():
        recipients = {booking.user_id}
        recipients.update(a.family_user_id for a in FamilyAccess.query.filter_by(booking_id=booking.booking_id, revoked_at=None).all())
        for recipient_id in recipients:
            db.session.add(Notification(recipient_user_id=recipient_id, booking_id=booking.booking_id, checkpoint_visit_id=visit.visit_id, title="Checkpoint reached", message=f"Trekking group has successfully reached {checkpoint.name}.", created_at=visit.reached_at))
    db.session.commit()
    flash(f"{checkpoint.name} marked reached and notifications created.", "success")
    return redirect(url_for("staff.trek"))


@safety.route("/admin/geofence/<int:trek_id>", methods=["POST"])
@login_required
@role_required("admin")
def geofence_save(trek_id):
    trek = Trek.query.filter_by(trek_id=trek_id).first_or_404()
    try:
        radius = float(request.form.get("radius_m", ""))
        if not math.isfinite(radius) or not 10 <= radius <= 1000000:
            raise ValueError
    except ValueError:
        flash("Enter a radius between 10 m and 1,000,000 m.", "danger")
        return redirect(url_for("safety.admin_safety"))
    if trek.start_latitude is None or trek.end_latitude is None:
        flash("Set the start and end places before enabling the route radius.", "warning")
        return redirect(url_for("safety.admin_safety"))
    fence = Geofence.query.filter_by(trek_id=trek_id).first()
    if not fence:
        fence = Geofence(trek_id=trek_id, center_latitude=trek.start_latitude, center_longitude=trek.start_longitude)
        db.session.add(fence)
    fence.center_latitude, fence.center_longitude, fence.radius_m, fence.active, fence.corridor_mode = trek.start_latitude, trek.start_longitude, radius, True, True
    db.session.commit()
    flash("Geofence saved.", "success")
    return redirect(url_for("safety.admin_safety"))


@safety.route("/admin/trek/<int:trek_id>/route", methods=["POST"])
@login_required
@role_required("admin")
def route_update(trek_id):
    trek = Trek.query.filter_by(trek_id=trek_id).first_or_404()
    if trek.status_2 == "In Progress":
        abort(400, description="An active trek route cannot be changed while staff is sharing location.")
    try:
        start_lat, start_lon = float(request.form.get("start_latitude", "")), float(request.form.get("start_longitude", ""))
        end_lat, end_lon = float(request.form.get("end_latitude", "")), float(request.form.get("end_longitude", ""))
        start_place, end_place = request.form.get("start_place", "").strip()[:240], request.form.get("end_place", "").strip()[:240]
        coords = (start_lat, start_lon, end_lat, end_lon)
        if not start_place or not end_place or not all(math.isfinite(v) for v in coords) or not (-90 <= start_lat <= 90 and -180 <= start_lon <= 180 and -90 <= end_lat <= 90 and -180 <= end_lon <= 180):
            raise ValueError
        radius = float(request.form.get("radius_m", "300"))
        if not math.isfinite(radius) or not 10 <= radius <= 1000000:
            raise ValueError
    except ValueError:
        abort(400, description="Select valid start and end places and a route radius between 10 m and 1,000,000 m.")
    trek.start_place, trek.start_latitude, trek.start_longitude = start_place, start_lat, start_lon
    trek.end_place, trek.end_latitude, trek.end_longitude = end_place, end_lat, end_lon
    fence = Geofence.query.filter_by(trek_id=trek_id).first()
    if not fence:
        fence = Geofence(trek_id=trek_id, center_latitude=start_lat, center_longitude=start_lon, radius_m=radius, corridor_mode=True, active=True)
        db.session.add(fence)
    else:
        fence.center_latitude, fence.center_longitude, fence.radius_m, fence.corridor_mode, fence.active = start_lat, start_lon, radius, True, True
    db.session.commit()
    flash("Route and permitted radius saved.", "success")
    return redirect(url_for("safety.admin_safety"))


@safety.route("/admin/geofence/<int:trek_id>/disable", methods=["POST"])
@login_required
@role_required("admin")
def geofence_disable(trek_id):
    fence = Geofence.query.filter_by(trek_id=trek_id).first_or_404()
    fence.active = False
    sessions = CustomerTrackingSession.query.join(Booking).filter(Booking.trek_id == trek_id, CustomerTrackingSession.stopped_at.is_(None)).all()
    for tracking in sessions:
        tracking.stopped_at = utcnow()
    db.session.commit()
    return redirect(url_for("safety.admin_safety"))


@safety.route("/admin/geofence-alert/<int:alert_id>/update", methods=["POST"])
@login_required
@role_required("admin")
def alert_update(alert_id):
    alert = GeofenceAlert.query.filter_by(alert_id=alert_id).first_or_404()
    action = request.form.get("action")
    response = request.form.get("response", "").strip()
    now = utcnow()
    if action == "acknowledge" and alert.status == "active":
        alert.status, alert.acknowledged_by_user_id, alert.acknowledged_at = "acknowledged", current_user.user_id, now
    elif action == "close" and alert.status in {"active", "acknowledged"}:
        alert.status, alert.closed_by_user_id, alert.closed_at = "closed", current_user.user_id, now
    else:
        abort(400, description="Invalid alert action.")
    if response:
        alert.admin_response = ((alert.admin_response + "\n") if alert.admin_response else "") + response[:2000]
    db.session.commit()
    flash("Alert updated.", "success")
    return redirect(url_for("safety.admin_safety"))


@safety.route("/notifications/<int:notification_id>/read", methods=["POST"])
@login_required
def notification_read(notification_id):
    note = Notification.query.filter_by(notification_id=notification_id, recipient_user_id=current_user.user_id).first_or_404()
    note.read_at = utcnow()
    db.session.commit()
    destination = "family.dashboard" if current_user.role == "family" else "user.my_bookings" if current_user.role == "user" else "safety.admin_safety"
    return redirect(url_for(destination))


@safety.route("/safety/notification-feed")
@login_required
def notification_feed():
    if current_user.role == "user":
        query = Notification.query.join(Booking).filter(Booking.user_id == current_user.user_id)
    elif current_user.role == "family":
        query = Notification.query.join(Booking).join(FamilyAccess, FamilyAccess.booking_id == Booking.booking_id).filter(FamilyAccess.family_user_id == current_user.user_id, FamilyAccess.revoked_at.is_(None))
    else:
        abort(403)
    notes = query.filter(Notification.recipient_user_id == current_user.user_id).order_by(Notification.created_at.desc()).limit(50).all()
    return jsonify(notifications=[{"id": note.notification_id, "booking_id": note.booking_id, "title": note.title, "message": note.message, "created_at": note.created_at.isoformat() + "Z", "read": note.read_at is not None} for note in notes])


@safety.route("/admin/safety/locations")
@login_required
@role_required("admin")
def admin_staff_locations():
    # Keep old bookmarks working while there is only one combined safety console.
    return admin_safety()


@safety.route("/safety/admin/live-locations")
@login_required
@role_required("admin")
def admin_live_locations():
    result = []
    treks = Trek.query.filter_by(status_2="In Progress").order_by(Trek.start_date.asc()).all()
    for trek in treks:
        tracking = StaffTrackingSession.query.filter_by(trek_id=trek.trek_id, stopped_at=None).first()
        rows = StaffLocation.query.filter_by(session_id=tracking.session_id).order_by(StaffLocation.recorded_at.desc()).limit(500).all() if tracking else []
        rows.reverse()
        latest = rows[-1] if rows else None
        checkpoints = [{"lat": cp.latitude, "lon": cp.longitude, "name": cp.name, "sequence": cp.sequence, "reached": bool(cp.visits)} for cp in trek.checkpoints if cp.active and cp.latitude is not None and cp.longitude is not None]
        result.append({"trek_id": trek.trek_id, "trek": trek.trek_name, "staff": trek.staff.name,
                       "route": _route_points(trek), "checkpoints": checkpoints,
                       "radius_m": trek.geofence.radius_m if trek.geofence and trek.geofence.active and trek.geofence.corridor_mode else None,
                       "path": [[row.latitude, row.longitude] for row in rows],
                       "latest": {"lat": latest.latitude, "lon": latest.longitude, "recorded_at": latest.recorded_at.isoformat() + "Z", "stale": (utcnow()-latest.recorded_at).total_seconds() > STALE_AFTER_SECONDS} if latest else None})
    visits = CheckpointVisit.query.join(TrekCheckpoint).join(Trek).order_by(CheckpointVisit.reached_at.desc()).limit(30).all()
    events = [{"trek": v.checkpoint.trek.trek_name, "checkpoint": v.checkpoint.name, "staff": v.staff_user.name, "reached_at": v.reached_at.isoformat() + "Z"} for v in visits]
    alerts = GeofenceAlert.query.filter(GeofenceAlert.status.in_(["active", "acknowledged"])).order_by(GeofenceAlert.detected_at.desc()).all()
    active_alerts = [{"id": a.alert_id, "trek": a.trek.trek_name, "customer": a.customer.name, "booking_id": a.booking_id, "lat": a.latitude, "lon": a.longitude, "distance_m": a.distance_m, "detected_at": a.detected_at.isoformat() + "Z", "status": a.status, "admin_response": a.admin_response or ""} for a in alerts]
    return jsonify(tracks=result, checkpoint_events=events, alerts=active_alerts)

