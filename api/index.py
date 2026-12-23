from datetime import timedelta
import os

from dotenv import load_dotenv
from flask import Flask, flash, jsonify, redirect, render_template, request, url_for

try:
    from api.admin_routes import admin_bp
    from api.auth import (
        authenticate_user,
        complete_password_reset,
        create_password_reset_token,
        current_user,
        find_user_by_email,
        get_dashboard_url,
        get_valid_reset_record,
        login_user,
        logout_user,
    )
    from api.db import get_supabase
    from api.email_utils import send_password_reset_email
    from api.portal_routes import portal_bp
except ModuleNotFoundError as exc:
    if exc.name not in (
        "api",
        "api.admin_routes",
        "api.auth",
        "api.db",
        "api.email_utils",
        "api.portal_routes",
    ):
        raise
    from admin_routes import admin_bp
    from auth import (
        authenticate_user,
        complete_password_reset,
        create_password_reset_token,
        current_user,
        find_user_by_email,
        get_dashboard_url,
        get_valid_reset_record,
        login_user,
        logout_user,
    )
    from db import get_supabase
    from email_utils import send_password_reset_email
    from portal_routes import portal_bp

load_dotenv()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, "templates"),
    static_folder=os.path.join(BASE_DIR, "static"),
)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = (
    os.getenv("VERCEL") == "1" or os.getenv("FLASK_ENV") == "production"
)
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=8)

app.register_blueprint(admin_bp)
app.register_blueprint(portal_bp)


@app.route("/health", methods=["GET"])
def health_check():
    """Health-check endpoint verifying Flask and Supabase connectivity."""
    try:
        supabase = get_supabase()
        supabase.table("users").select("id").limit(1).execute()
        return jsonify(
            {
                "status": "ok",
                "service": "QuickRoll Workshop Attendance System",
                "supabase": {
                    "connected": True,
                },
            }
        ), 200
    except Exception as exc:
        return jsonify(
            {
                "status": "error",
                "service": "QuickRoll Workshop Attendance System",
                "supabase": {
                    "connected": False,
                    "error": str(exc),
                },
            }
        ), 503


@app.route("/", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate admin, coordinator, or student via roll_no and mobile_no."""
    existing_user = current_user()
    if request.method == "GET" and existing_user:
        return redirect(get_dashboard_url(existing_user["role"]))

    error = None
    roll_no = ""

    if request.method == "POST":
        if not app.config.get("SECRET_KEY"):
            return (
                render_template(
                    "login.html",
                    error="Server configuration error: SECRET_KEY is not set.",
                    roll_no=request.form.get("roll_no", "").strip(),
                ),
                500,
            )

        roll_no = request.form.get("roll_no", "").strip()
        mobile_no = request.form.get("mobile_no", "").strip()

        if not roll_no or not mobile_no:
            return (
                render_template(
                    "login.html",
                    error="Please enter both your Roll Number / Staff ID and Mobile Number.",
                    roll_no=roll_no,
                ),
                400,
            )

        try:
            user = authenticate_user(roll_no, mobile_no)
        except Exception:
            return (
                render_template(
                    "login.html",
                    error="Unable to verify credentials right now. Please try again shortly.",
                    roll_no=roll_no,
                ),
                503,
            )

        if not user:
            return (
                render_template(
                    "login.html",
                    error="Invalid Roll Number or Mobile Number.",
                    roll_no=roll_no,
                ),
                401,
            )

        login_user(user)
        return redirect(get_dashboard_url(user["role"]))

    return render_template("login.html", error=error, roll_no=roll_no)


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    """Request a one-time password reset link sent to the registered email."""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        if not email or "@" not in email:
            return (
                render_template(
                    "forgot_password.html",
                    error="Please enter a valid email address.",
                    email=email,
                ),
                400,
            )

        try:
            user = find_user_by_email(email)
            if user:
                raw_token = create_password_reset_token(user["id"])
                reset_url = request.url_root.rstrip("/") + url_for(
                    "reset_password", token=raw_token
                )
                send_password_reset_email(
                    to_email=user["email"],
                    user_name=user.get("name", ""),
                    reset_url=reset_url,
                )
        except Exception:
            # Keep response non-enumerating and avoid leaking internal errors
            pass

        return render_template(
            "forgot_password.html",
            sent=True,
            email=email,
        )

    return render_template("forgot_password.html")


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token: str):
    """Validate a reset token and allow the user to set a new password."""
    try:
        reset_record = get_valid_reset_record(token)
    except Exception:
        reset_record = None

    if not reset_record:
        return (
            render_template(
                "reset_password.html",
                token_invalid=True,
                token=token,
            ),
            400,
        )

    if request.method == "POST":
        new_password = request.form.get("new_password", "").strip()
        confirm_password = request.form.get("confirm_password", "").strip()

        if len(new_password) < 6:
            return (
                render_template(
                    "reset_password.html",
                    error="Password must be at least 6 characters long.",
                    token=token,
                ),
                400,
            )

        if new_password != confirm_password:
            return (
                render_template(
                    "reset_password.html",
                    error="Passwords do not match. Please try again.",
                    token=token,
                ),
                400,
            )

        try:
            complete_password_reset(reset_record, new_password)
        except Exception:
            return (
                render_template(
                    "reset_password.html",
                    error="Could not update password right now. Please try again.",
                    token=token,
                ),
                503,
            )

        flash("Password updated successfully. You can now sign in.", "success")
        return redirect(url_for("login"))

    return render_template("reset_password.html", token=token)


@app.route("/logout", methods=["GET", "POST"])
def logout():
    """Clear the signed session cookie and redirect to the login page."""
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=False)
