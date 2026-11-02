import hmac
import re
import secrets

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user, logout_user
from werkzeug.security import check_password_hash

from app.extensions import db
from app.models import User

auth = Blueprint("auth", __name__)


def valid_email(value):
    return bool(value and len(value) <= 254 and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value))


def password_matches(stored, supplied):
    if stored.startswith(("scrypt:", "pbkdf2:")):
        return check_password_hash(stored, supplied)
    return hmac.compare_digest(stored, supplied)


@auth.route("/register", methods=["GET", "POST"])
def register():
    role = request.args.get("role", "trekker")
    if role not in {"trekker", "staff"}:
        return "Invalid registration type", 400
    if request.method == "GET":
        return render_template("user/register.html") if role == "trekker" else render_template("staff/register.html")
    if role == "trekker":
        name, email = request.form.get("cust_name", "").strip(), request.form.get("cust_email", "").strip().lower()
        password, mobile = request.form.get("cust_pwd", ""), request.form.get("cust_mobile", "").strip()
    else:
        name, email = request.form.get("p_name", "").strip(), request.form.get("p_email", "").strip().lower()
        password, mobile = request.form.get("p_pwd", ""), request.form.get("p_mobile", "").strip()
    if not name or len(name) > 120 or not valid_email(email) or len(password) < 8 or len(mobile) > 30:
        flash("Enter a valid name and email, and use a password with at least 8 characters.", "danger")
        return redirect(url_for("auth.register", role=role))
    if User.query.filter(db.func.lower(User.email) == email).first():
        flash("An account with that email already exists.", "warning")
        return redirect(url_for("auth.register", role=role))
    new_user = User(name=name, email=email, password=password, role="user" if role == "trekker" else "staff", status="active" if role == "trekker" else "pending", mobile=mobile, resume_link=request.form.get("resume", "").strip()[:255] or None)
    db.session.add(new_user)
    db.session.commit()
    flash("Registration complete. Staff accounts need admin approval.", "success")
    return redirect(url_for("auth.login"))


@auth.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated and request.method == "GET":
        return redirect(url_for("main.home"))
    if request.method == "GET":
        return render_template("home.html")
    email, password = request.form.get("email", "").strip().lower(), request.form.get("pwd", "")
    user = User.query.filter(db.func.lower(User.email) == email).first()
    if not user or not password_matches(user.password, password):
        flash("Email or password was not recognized.", "danger")
        return redirect(url_for("auth.login"))
    if user.status != "active":
        flash("This account is not active. Contact an administrator if you need help.", "warning")
        return redirect(url_for("auth.login"))
    session.clear()
    session["csrf_token"] = secrets.token_urlsafe(32)
    login_user(user, fresh=True)
    destinations = {"admin": "admin.admin_dash", "staff": "staff.staff_dash", "user": "user.user_dash", "family": "family.dashboard"}
    return redirect(url_for(destinations.get(user.role, "main.home")))


@auth.route("/logout", methods=["POST"])
def logout():
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))
