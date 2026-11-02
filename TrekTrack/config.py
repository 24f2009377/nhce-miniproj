import os
import secrets
from pathlib import Path


def local_secret_key():
    """Keep local demo sessions valid across restarts when no env key is supplied."""
    key_file = Path(__file__).resolve().parent / "instance" / "local_secret_key"
    key_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        key = key_file.read_text(encoding="utf-8").strip()
        if key:
            return key
    except FileNotFoundError:
        pass
    key = secrets.token_urlsafe(48)
    try:
        with key_file.open("x", encoding="utf-8") as stream:
            stream.write(key)
        return key
    except FileExistsError:
        return key_file.read_text(encoding="utf-8").strip()


class Config:
    SECRET_KEY = os.environ.get("TREKTRACK_SECRET_KEY") or local_secret_key()
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///trek.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("TREKTRACK_HTTPS", "0") == "1"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 12
    TREKTRACK_DEMO_MODE = os.environ.get("TREKTRACK_DEMO_MODE", "0") == "1"

   
