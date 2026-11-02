from functools import wraps
from flask import abort, redirect
from flask_login import current_user

def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect("/login")

            # Check if the account is flagged
            if current_user.status == "flagged":
                abort(403, description="This account is not active.")
            
            if current_user.status != "active":
                abort(403, description="This account is awaiting approval.")

            # Check role
            if current_user.role not in roles:
                abort(403)

            return f(*args, **kwargs)

        return wrapper
    return decorator
