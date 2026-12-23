from datetime import datetime, timedelta, timezone
from functools import wraps
import hashlib
import secrets
from typing import Callable

from flask import flash, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

try:
    from api.db import get_supabase
except ModuleNotFoundError as exc:
    if exc.name not in ("api", "api.db"):
        raise
    from db import get_supabase

ROLE_DASHBOARD_MAP = {
    "admin": "/admin",
    "coordinator": "/coordinator",
    "student": "/student",
}


def get_dashboard_url(role: str | None) -> str:
    """Return the dashboard path for a given role."""
    return ROLE_DASHBOARD_MAP.get(role or "", "/login")


def current_user() -> dict | None:
    """Return the authenticated user stored in the signed session cookie."""
    user_id = session.get("user_id")
    role = session.get("role")
    if not user_id or role not in ROLE_DASHBOARD_MAP:
        return None
    return {
        "user_id": user_id,
        "roll_no": session.get("roll_no"),
        "name": session.get("name"),
        "role": role,
    }


def login_user(user: dict) -> None:
    """Start a clean signed cookie session for the authenticated user."""
    session.clear()
    session["user_id"] = str(user["id"])
    session["roll_no"] = user["roll_no"]
    session["name"] = user["name"]
    session["role"] = user["role"]
    session.permanent = True


def logout_user() -> None:
    """Clear the current user's session."""
    session.clear()


def authenticate_user(roll_no: str, mobile_no: str) -> dict | None:
    """Verify roll_no and mobile_no against Supabase users table."""
    clean_roll_no = (roll_no or "").strip()
    clean_mobile_no = (mobile_no or "").strip()

    if not clean_roll_no or not clean_mobile_no:
        return None

    supabase = get_supabase()
    response = (
        supabase.table("users")
        .select("id, roll_no, name, mobile_no_hash, role")
        .eq("roll_no", clean_roll_no)
        .limit(1)
        .execute()
    )

    rows = response.data or []
    if not rows and clean_roll_no != clean_roll_no.upper():
        response = (
            supabase.table("users")
            .select("id, roll_no, name, mobile_no_hash, role")
            .eq("roll_no", clean_roll_no.upper())
            .limit(1)
            .execute()
        )
        rows = response.data or []
    if not rows:
        return None

    user = rows[0]
    if user.get("role") not in ROLE_DASHBOARD_MAP:
        return None

    stored_hash = user.get("mobile_no_hash") or ""
    if not check_password_hash(stored_hash, clean_mobile_no):
        return None

    return user


def hash_reset_token(raw_token: str) -> str:
    """Hash a raw password reset token using SHA-256 before storing/querying."""
    return hashlib.sha256((raw_token or "").encode("utf-8")).hexdigest()


def find_user_by_email(email: str) -> dict | None:
    """Find a user by email (case-insensitive trimmed lookup)."""
    clean_email = (email or "").strip().lower()
    if not clean_email or "@" not in clean_email:
        return None
    supabase = get_supabase()
    resp = (
        supabase.table("users")
        .select("id, roll_no, name, email, role")
        .eq("email", clean_email)
        .limit(1)
        .execute()
    )
    rows = resp.data or []
    return rows[0] if rows else None


def create_password_reset_token(user_id: str, ttl_minutes: int = 30) -> str:
    """Create and persist a hashed one-time password reset token, returning the raw token."""
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_reset_token(raw_token)
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)).isoformat()

    supabase = get_supabase()
    supabase.table("password_resets").insert(
        {
            "user_id": user_id,
            "token_hash": token_hash,
            "expires_at": expires_at,
        }
    ).execute()
    return raw_token


def get_valid_reset_record(raw_token: str) -> dict | None:
    """Return the password_resets row if token exists, is unused, and has not expired."""
    if not raw_token:
        return None
    token_hash = hash_reset_token(raw_token)
    supabase = get_supabase()
    resp = (
        supabase.table("password_resets")
        .select("id, user_id, expires_at, used_at")
        .eq("token_hash", token_hash)
        .limit(1)
        .execute()
    )
    rows = resp.data or []
    if not rows:
        return None

    record = rows[0]
    if record.get("used_at"):
        return None

    try:
        expires_at = datetime.fromisoformat(
            str(record.get("expires_at", "")).replace("Z", "+00:00")
        )
    except ValueError:
        return None

    if expires_at <= datetime.now(timezone.utc):
        return None

    return record


def complete_password_reset(reset_record: dict, new_password: str) -> None:
    """Update the user's password hash and mark the reset token as used."""
    supabase = get_supabase()
    new_hash = generate_password_hash(new_password)
    now_iso = datetime.now(timezone.utc).isoformat()

    supabase.table("users").update({"mobile_no_hash": new_hash}).eq(
        "id", reset_record["user_id"]
    ).execute()
    supabase.table("password_resets").update({"used_at": now_iso}).eq(
        "id", reset_record["id"]
    ).execute()


def role_required(*allowed_roles: str) -> Callable:
    """Protect a route so only authenticated users with an allowed role can access it."""

    def decorator(view_func: Callable) -> Callable:
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            user = current_user()
            wants_json = (
                request.path.startswith("/api/")
                or request.accept_mimetypes.best == "application/json"
            )

            if not user:
                if wants_json:
                    return jsonify({"error": "Authentication required."}), 401
                flash("Please sign in to continue.", "error")
                return redirect(url_for("login"))

            if user["role"] not in allowed_roles:
                if wants_json:
                    return jsonify({"error": "Forbidden: insufficient role."}), 403
                flash("You do not have permission to access that page.", "warning")
                return redirect(get_dashboard_url(user["role"]))

            return view_func(*args, **kwargs)

        return wrapped

    return decorator
