from datetime import datetime
from functools import lru_cache
import json
import ssl
import threading
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
try:
    import certifi
except ImportError:
    certifi = None

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import login_required
from sqlalchemy import or_, cast, String

from app.decorators import role_required
from app.extensions import db
from app.models import Booking, FamilyAccess, FamilyInvitation, Geofence, GeofenceAlert, CustomerTrackingSession, StaffTrackingSession, Trek, TrekCheckpoint, User, utcnow
from app.safety.routes import stop_sessions_for_trek

admin = Blueprint("admin", __name__)
_https_context = ssl.create_default_context(cafile=certifi.where()) if certifi else ssl.create_default_context()
_geocode_lock = threading.Lock()
_last_geocode_at = 0.0


@lru_cache(maxsize=256)
def _geocode(query):
    global _last_geocode_at
    with _geocode_lock:
        delay = 1.05 - (time.monotonic() - _last_geocode_at)
        if delay > 0:
            time.sleep(delay)
        params = urlencode({"q": query, "format": "jsonv2", "limit": 5, "addressdetails": 0})
        req = Request(
            "https://nominatim.openstreetmap.org/search?" + params,
            headers={"User-Agent": "TREKTRACK/1.0 (local college demonstration)"},
        )
        try:
            with urlopen(req, timeout=8, context=_https_context) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            _last_geocode_at = time.monotonic()
    return [{"name": item["display_name"], "lat": float(item["lat"]), "lon": float(item["lon"])} for item in payload]


@admin.route("/admin/dashboard")
@login_required
@role_required("admin")
def admin_dash():
    usersc = User.query.filter_by(role="user", status="active").count()
    staffc = User.query.filter_by(role="staff", status="active").count()
    trekc = Trek.query.count()
    bookingc = Booking.query.filter(Booking.status.in_(["Confirmed", "Completed"])).count()
    recent_books = Booking.query.order_by(Booking.booking_id.desc()).limit(12).all()
    alerts = GeofenceAlert.query.filter_by(status="active").count()
    return render_template("admin/dashboard.html", total_treks=trekc, total_users=usersc, total_staff=staffc, total_bookings=bookingc, recent_bookings=recent_books, active_alerts=alerts)


@admin.route("/admin/<string:action>")
@login_required
@role_required("admin")
def userstaff(action):
    if action == "professional":
        return render_template("admin/staff.html", profs=User.query.filter_by(role="staff").all())
    if action == "users":
        return render_template("admin/user.html", customers=User.query.filter_by(role="user").all())
    abort(404)


@admin.route("/admin/professional/<string:action>/<int:prof_id>", methods=["POST"])
@login_required
@role_required("admin")
def approve_professional(action, prof_id):
    user = User.query.filter_by(user_id=prof_id, role="staff").first_or_404()
    transitions = {("Accept", "pending"): "active", ("Reject", "pending"): "rejected", ("Flag", "active"): "flagged", ("Unflag", "flagged"): "active"}
    target = transitions.get((action, user.status))
    if not target:
        abort(400, description="Invalid staff status action.")
    user.status = target
    if target != "active":
        StaffTrackingSession.query.filter_by(staff_user_id=user.user_id, stopped_at=None).update({"stopped_at": utcnow()})
    db.session.commit()
    return redirect(url_for("admin.userstaff", action="professional"))


@admin.route("/admin/customer/<string:action>/<int:cust_id>", methods=["POST"])
@login_required
@role_required("admin")
def approve_customer(action, cust_id):
    customer = User.query.filter_by(user_id=cust_id, role="user").first_or_404()
    if action == "Flag" and customer.status == "active":
        customer.status = "flagged"
        for booking in Booking.query.filter_by(user_id=cust_id, status="Confirmed").all():
            booking.status = "Cancelled"
            booking.trek.slots += 1
            CustomerTrackingSession.query.filter_by(booking_id=booking.booking_id, stopped_at=None).update({"stopped_at": utcnow()})
            for access in FamilyAccess.query.filter_by(booking_id=booking.booking_id, revoked_at=None).all():
                access.revoked_at = utcnow()
            FamilyInvitation.query.filter_by(booking_id=booking.booking_id, status="pending").update({"status": "revoked", "revoked_at": utcnow()})
    elif action == "Unflag" and customer.status == "flagged":
        customer.status = "active"
    else:
        abort(400, description="Invalid customer status action.")
    db.session.commit()
    return redirect(url_for("admin.userstaff", action="users"))


@admin.route("/admin/search", methods=["GET", "POST"])
@login_required
@role_required("admin")
def search_admin():
    if request.method == "GET":
        return render_template("admin/search.html")
    qtype, query = request.form.get("query_type"), request.form.get("query", "").strip()[:120]
    if qtype == "customer":
        customers = User.query.filter(User.role == "user", or_(User.name.contains(query), User.email.contains(query))).all()
        return render_template("admin/search.html", customers=customers, query_type=qtype)
    if qtype == "professional":
        profs = User.query.filter(User.role == "staff", or_(User.name.contains(query), User.email.contains(query))).all()
        return render_template("admin/search.html", profs=profs, query_type=qtype)
    if qtype == "treks":
        treks = Trek.query.filter(or_(Trek.trek_name.contains(query), cast(Trek.trek_id, String).contains(query))).all()
        return render_template("admin/search.html", treks=treks, query_type=qtype)
    return render_template("admin/search.html")


@admin.route("/admin/treks")
@login_required
@role_required("admin")
def trek():
    return render_template("admin/treks.html", treks=Trek.query.order_by(Trek.start_date.desc()).all(), staffs=User.query.filter_by(role="staff", status="active").all())


@admin.route("/admin/geocode")
@login_required
@role_required("admin")
def geocode():
    query = request.args.get("q", "").strip()[:160]
    if len(query) < 3:
        return jsonify(results=[])
    try:
        return jsonify(results=_geocode(query))
    except Exception:
        return jsonify(results=[], error="Place search is temporarily unavailable. Try again or place the map pin manually."), 502


def _optional_coordinates(lat_raw, lon_raw):
    if not lat_raw and not lon_raw:
        return None, None
    try:
        lat, lon = float(lat_raw), float(lon_raw)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError
        return lat, lon
    except (TypeError, ValueError):
        abort(400, description="Invalid start or end map point.")


def _trek_form_values(require_route=False):
    try:
        name = request.form.get("trek_name", "").strip()
        location = request.form.get("location", "").strip()
        difficulty = request.form.get("difficulty", "")
        slots, staff_id, price = int(request.form.get("slots", "")), int(request.form.get("staff_id", "")), int(request.form.get("price", ""))
        start = datetime.strptime(request.form.get("start_date", ""), "%Y-%m-%d").date()
        end = datetime.strptime(request.form.get("end_date", ""), "%Y-%m-%d").date()
        if not name or len(name) > 100 or not location or len(location) > 100 or difficulty not in {"Easy", "Moderate", "Hard"} or slots < 0 or slots > 100000 or price < 0 or end < start:
            raise ValueError
        staff_user = User.query.filter_by(user_id=staff_id, role="staff", status="active").first()
        if not staff_user:
            raise ValueError
        start_lat, start_lon = _optional_coordinates(request.form.get("start_latitude", ""), request.form.get("start_longitude", ""))
        end_lat, end_lon = _optional_coordinates(request.form.get("end_latitude", ""), request.form.get("end_longitude", ""))
        start_place = request.form.get("start_place", "").strip()[:240]
        end_place = request.form.get("end_place", "").strip()[:240]
        if require_route and (start_lat is None or end_lat is None or not start_place or not end_place):
            raise ValueError
        if (start_lat is None) != (end_lat is None):
            raise ValueError
        if start_lat is not None and (not start_place or not end_place):
            raise ValueError
        return dict(trek_name=name, location=location, difficulty=difficulty, slots=slots, staff_id=staff_id, price=price, description=request.form.get("description", "")[:5000], start_date=start, end_date=end, duration=(end-start).days+1, start_place=start_place or None, start_latitude=start_lat, start_longitude=start_lon, end_place=end_place or None, end_latitude=end_lat, end_longitude=end_lon)
    except (TypeError, ValueError):
        abort(400, description="Invalid trek details. Check dates, capacity, price, and active staff assignment.")


@admin.route("/admin/add_trek", methods=["POST"])
@login_required
@role_required("admin")
def add_trek():
    values = _trek_form_values(require_route=True)
    if Trek.query.filter_by(trek_name=values["trek_name"], start_date=values["start_date"]).first():
        flash("A trek with that name and start date already exists.", "warning")
        return redirect(url_for("admin.trek"))
    try:
        radius_m = float(request.form.get("radius_m", "500"))
        if not 10 <= radius_m <= 1000000:
            raise ValueError
        checkpoint_lats = request.form.getlist("checkpoint_latitudes[]")
        checkpoint_lons = request.form.getlist("checkpoint_longitudes[]")
        checkpoint_names = request.form.getlist("checkpoint_names[]")
        if not (len(checkpoint_lats) == len(checkpoint_lons) == len(checkpoint_names)):
            raise ValueError
        points = []
        for lat_raw, lon_raw, cp_name in zip(checkpoint_lats, checkpoint_lons, checkpoint_names):
            lat, lon = _optional_coordinates(lat_raw, lon_raw)
            if lat is None:
                raise ValueError
            points.append((lat, lon, cp_name.strip()[:120] or f"Checkpoint {len(points)+1}"))
    except (TypeError, ValueError):
        abort(400, description="Set a valid corridor radius and valid checkpoint pins.")
    trek = Trek(**values, status="Open", status_2="Scheduled")
    db.session.add(trek)
    db.session.flush()
    for sequence, (lat, lon, name) in enumerate(points, 1):
        db.session.add(TrekCheckpoint(trek_id=trek.trek_id, name=name, sequence=sequence, latitude=lat, longitude=lon, active=True))
    db.session.add(Geofence(trek_id=trek.trek_id, center_latitude=values["start_latitude"], center_longitude=values["start_longitude"], radius_m=radius_m, corridor_mode=True, active=True))
    db.session.commit()
    flash("Trek created.", "success")
    return redirect(url_for("admin.trek"))


@admin.route("/admin/edit_trek/<int:trek_id>", methods=["POST"])
@login_required
@role_required("admin")
def edit_trek(trek_id):
    trek = Trek.query.filter_by(trek_id=trek_id).first_or_404()
    values = _trek_form_values()
    values["status"] = request.form.get("status", trek.status)
    values["status_2"] = request.form.get("status_2", trek.status_2)
    if values["status"] not in {"Open", "Closed", "Cancelled"} or values["status_2"] not in {"Scheduled", "In Progress", "Completed", "Cancelled", ""}:
        abort(400, description="Invalid trek status.")
    for key, value in values.items():
        if key.startswith(("start_", "end_")) and value is None:
            continue
        setattr(trek, key, value)
    if trek.status == "Cancelled" or trek.status_2 == "Completed":
        if trek.status == "Cancelled":
            for booking in Booking.query.filter_by(trek_id=trek_id, status="Confirmed").all():
                booking.status = "Cancelled"
                trek.slots += 1
                FamilyAccess.query.filter_by(booking_id=booking.booking_id, revoked_at=None).update({"revoked_at": utcnow()})
                FamilyInvitation.query.filter_by(booking_id=booking.booking_id, status="pending").update({"status": "revoked", "revoked_at": utcnow()})
        else:
            trek.status = "Closed"
            for booking in Booking.query.filter_by(trek_id=trek_id, status="Confirmed").all():
                booking.status = "Completed"
        stop_sessions_for_trek(trek_id)
    db.session.commit()
    flash("Trek updated.", "success")
    return redirect(url_for("admin.trek"))


@admin.route("/admin/delete_trek/<int:trek_id>", methods=["POST"])
@login_required
@role_required("admin")
def delete_trek(trek_id):
    # Preserve booking history: retiring a trek replaces the former destructive delete.
    trek = Trek.query.filter_by(trek_id=trek_id).first_or_404()
    trek.status = "Cancelled"
    for booking in Booking.query.filter_by(trek_id=trek_id, status="Confirmed").all():
        booking.status = "Cancelled"
        trek.slots += 1
        FamilyAccess.query.filter_by(booking_id=booking.booking_id, revoked_at=None).update({"revoked_at": utcnow()})
        FamilyInvitation.query.filter_by(booking_id=booking.booking_id, status="pending").update({"status": "revoked", "revoked_at": utcnow()})
    stop_sessions_for_trek(trek_id)
    db.session.commit()
    flash("Trek cancelled. Booking history was retained.", "success")
    return redirect(url_for("admin.trek"))
