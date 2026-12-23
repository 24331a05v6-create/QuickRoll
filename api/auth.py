from functools import wraps
from typing import Callable

from flask import flash, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash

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
