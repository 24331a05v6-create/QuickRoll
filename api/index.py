from datetime import timedelta
import os

from dotenv import load_dotenv
from flask import Flask, flash, jsonify, redirect, render_template, request, url_for

try:
    from api.admin_routes import admin_bp
    from api.auth import (
        authenticate_user,
        current_user,
        get_dashboard_url,
        login_user,
        logout_user,
    )
    from api.db import get_supabase
    from api.portal_routes import portal_bp
except ModuleNotFoundError as exc:
    if exc.name not in ("api", "api.admin_routes", "api.auth", "api.db", "api.portal_routes"):
        raise
    from admin_routes import admin_bp
    from auth import (
        authenticate_user,
        current_user,
        get_dashboard_url,
        login_user,
        logout_user,
    )
    from db import get_supabase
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


@app.route("/logout", methods=["GET", "POST"])
def logout():
    """Clear the signed session cookie and redirect to the login page."""
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=False)
