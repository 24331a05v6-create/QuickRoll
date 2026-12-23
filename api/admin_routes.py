import csv
import io
import re
import secrets
from datetime import datetime

from flask import (
    Blueprint,
    Response,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from werkzeug.security import generate_password_hash

try:
    from api.auth import current_user, role_required
    from api.db import get_supabase
except ModuleNotFoundError as exc:
    if exc.name not in ("api", "api.auth", "api.db"):
        raise
    from auth import current_user, role_required
    from db import get_supabase

admin_bp = Blueprint("admin", __name__)

ALLOWED_CREATABLE_ROLES = {"student", "coordinator"}
ALLOWED_TABS = {"sessions", "attendance", "users"}
MAX_CSV_BYTES = 2 * 1024 * 1024  # 2 MB
UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _format_time_display(time_str: str | None) -> str:
    """Format HH:MM:SS Postgres TIME string into HH:MM."""
    if not time_str:
        return "—"
    return str(time_str)[:5]


def _format_timestamp_fallback(iso_str: str | None) -> str:
    """Fallback readable UTC timestamp if client JS formatting isn't applied."""
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return str(iso_str)


@admin_bp.route("/admin", methods=["GET"])
@role_required("admin")
def admin_dashboard():
    """Full Admin Portal: Sessions, Live Master Attendance, and Users."""
    user = current_user()
    active_tab = request.args.get("tab", "sessions").strip().lower()
    if active_tab not in ALLOWED_TABS:
        active_tab = "sessions"

    requested_session_id = request.args.get("session_id", "").strip()
    if requested_session_id and request.args.get("tab") is None:
        active_tab = "attendance"

    supabase = get_supabase()

    sessions_resp = (
        supabase.table("sessions")
        .select("id, title, session_date, start_time, end_time, created_at")
        .order("session_date", desc=True)
        .order("start_time", desc=True)
        .execute()
    )
    sessions = sessions_resp.data or []
    for s in sessions:
        s["start_time_display"] = _format_time_display(s.get("start_time"))
        s["end_time_display"] = _format_time_display(s.get("end_time"))

    try:
        users_resp = (
            supabase.table("users")
            .select("id, roll_no, name, role, department, year, section, email, created_at")
            .order("role", desc=False)
            .order("roll_no", desc=False)
            .execute()
        )
    except Exception:
        users_resp = (
            supabase.table("users")
            .select("id, roll_no, name, role, created_at")
            .order("role", desc=False)
            .order("roll_no", desc=False)
            .execute()
        )
        flash(
            "Database upgrade pending: run the ALTER TABLE SQL from supabase_schema.sql in Supabase to enable Department, Year, Section, and Email.",
            "warning",
        )
    users = users_resp.data or []
    students = [u for u in users if u.get("role") == "student"]

    # Choose session for Live Master Attendance View
    selected_session = None
    if requested_session_id:
        selected_session = next(
            (s for s in sessions if s["id"] == requested_session_id), None
        )
    if selected_session is None and sessions:
        selected_session = sessions[0]

    attendance_rows = []
    attendance_summary = {
        "total_students": len(students),
        "present_count": 0,
        "absent_count": len(students),
        "percentage": 0.0,
    }

    if selected_session:
        att_resp = (
            supabase.table("attendance")
            .select("student_id, status, marked_at")
            .eq("session_id", selected_session["id"])
            .execute()
        )
        att_by_student = {
            row["student_id"]: row for row in (att_resp.data or [])
        }

        present_count = 0
        for student in students:
            record = att_by_student.get(student["id"])
            is_present = bool(record and record.get("status") == "Present")
            if is_present:
                present_count += 1
            attendance_rows.append(
                {
                    "id": student["id"],
                    "roll_no": student["roll_no"],
                    "name": student["name"],
                    "status": "Present" if is_present else "Absent",
                    "marked_at_iso": record.get("marked_at") if is_present else "",
                    "marked_at_display": (
                        _format_timestamp_fallback(record.get("marked_at"))
                        if is_present
                        else "—"
                    ),
                }
            )

        total_students = len(students)
        absent_count = total_students - present_count
        percentage = (
            round((present_count / total_students) * 100, 1)
            if total_students > 0
            else 0.0
        )
        attendance_summary = {
            "total_students": total_students,
            "present_count": present_count,
            "absent_count": absent_count,
            "percentage": percentage,
        }

    return render_template(
        "admin.html",
        user=user,
        active_tab=active_tab,
        sessions=sessions,
        selected_session=selected_session,
        users=users,
        students_count=len(students),
        attendance_rows=attendance_rows,
        attendance_summary=attendance_summary,
    )


@admin_bp.route("/admin/sessions", methods=["POST"])
@role_required("admin")
def create_session():
    """Create a new workshop session/class."""
    user = current_user()
    title = request.form.get("title", "").strip()
    session_date = request.form.get("session_date", "").strip()
    start_time = request.form.get("start_time", "").strip()
    end_time = request.form.get("end_time", "").strip()

    if not title or not session_date or not start_time or not end_time:
        flash("Please fill in all session fields.", "error")
        return redirect(url_for("admin.admin_dashboard", tab="sessions"))

    try:
        datetime.strptime(session_date, "%Y-%m-%d")
        t_start = datetime.strptime(start_time[:5], "%H:%M").time()
        t_end = datetime.strptime(end_time[:5], "%H:%M").time()
    except ValueError:
        flash("Invalid date or time format.", "error")
        return redirect(url_for("admin.admin_dashboard", tab="sessions"))

    if t_end <= t_start:
        flash("End time must be after start time.", "error")
        return redirect(url_for("admin.admin_dashboard", tab="sessions"))

    try:
        supabase = get_supabase()
        supabase.table("sessions").insert(
            {
                "title": title,
                "session_date": session_date,
                "start_time": t_start.strftime("%H:%M:%S"),
                "end_time": t_end.strftime("%H:%M:%S"),
                "created_by": user["user_id"],
            }
        ).execute()
        flash(f'Session "{title}" created successfully.', "success")
    except Exception:
        flash("Could not create session. Please try again.", "error")

    return redirect(url_for("admin.admin_dashboard", tab="sessions"))


@admin_bp.route("/admin/sessions/<session_id>/delete", methods=["POST"])
@role_required("admin")
def delete_session(session_id: str):
    """Delete a workshop session (cascades its attendance records)."""
    if not UUID_RE.match(session_id):
        flash("Invalid session ID.", "error")
        return redirect(url_for("admin.admin_dashboard", tab="sessions"))

    try:
        supabase = get_supabase()
        resp = supabase.table("sessions").delete().eq("id", session_id).execute()
        if resp.data:
            flash("Session deleted successfully.", "success")
        else:
            flash("Session not found.", "warning")
    except Exception:
        flash("Could not delete session. Please try again.", "error")

    return redirect(url_for("admin.admin_dashboard", tab="sessions"))


@admin_bp.route("/admin/users", methods=["POST"])
@role_required("admin")
def create_user():
    """Add a single student or coordinator."""
    name = request.form.get("name", "").strip()
    roll_no = request.form.get("roll_no", "").strip()
    mobile_no = request.form.get("mobile_no", "").strip()
    role = request.form.get("role", "student").strip().lower()
    department = request.form.get("department", "").strip() or None
    year = request.form.get("year", "").strip() or None
    section = request.form.get("section", "").strip() or None
    email = request.form.get("email", "").strip().lower() or None

    if not name or not roll_no or not mobile_no:
        flash("Please fill in Name, Roll Number, and Mobile Number.", "error")
        return redirect(url_for("admin.admin_dashboard", tab="users"))

    if email and "@" not in email:
        flash("Please enter a valid email address.", "error")
        return redirect(url_for("admin.admin_dashboard", tab="users"))

    if role not in ALLOWED_CREATABLE_ROLES:
        flash("Role must be either 'student' or 'coordinator'.", "error")
        return redirect(url_for("admin.admin_dashboard", tab="users"))

    try:
        supabase = get_supabase()
        existing = (
            supabase.table("users")
            .select("id")
            .eq("roll_no", roll_no)
            .limit(1)
            .execute()
        )
        if existing.data:
            flash(f'Roll Number "{roll_no}" already exists.', "error")
            return redirect(url_for("admin.admin_dashboard", tab="users"))

        supabase.table("users").insert(
            {
                "name": name,
                "roll_no": roll_no,
                "mobile_no_hash": generate_password_hash(mobile_no),
                "role": role,
                "qr_token": secrets.token_urlsafe(16),
                "department": department,
                "year": year,
                "section": section,
                "email": email,
            }
        ).execute()
        flash(f'Added {role} "{name}" ({roll_no}).', "success")
    except Exception as exc:
        if "23505" in str(exc) or "duplicate" in str(exc).lower():
            flash(f'Roll Number "{roll_no}" already exists.', "error")
        else:
            flash("Could not add user. Please try again.", "error")

    return redirect(url_for("admin.admin_dashboard", tab="users"))


@admin_bp.route("/admin/upload-csv", methods=["POST"])
@role_required("admin")
def upload_csv():
    """Bulk-import users from an in-memory CSV upload (serverless-safe)."""
    file = request.files.get("csv_file")
    if not file or not file.filename:
        flash("Please choose a CSV file to upload.", "error")
        return redirect(url_for("admin.admin_dashboard", tab="users"))

    if not file.filename.lower().endswith(".csv"):
        flash("Only .csv files are supported.", "error")
        return redirect(url_for("admin.admin_dashboard", tab="users"))

    raw_bytes = file.read()
    if len(raw_bytes) > MAX_CSV_BYTES:
        flash("CSV file is too large (max 2 MB).", "error")
        return redirect(url_for("admin.admin_dashboard", tab="users"))

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        flash("Could not decode CSV file. Please save it as UTF-8.", "error")
        return redirect(url_for("admin.admin_dashboard", tab="users"))

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        flash("CSV file is empty or missing headers.", "error")
        return redirect(url_for("admin.admin_dashboard", tab="users"))

    # Normalize header keys (case-insensitive, trimmed)
    normalized_headers = {h.strip().lower() for h in reader.fieldnames if h}
    required_headers = {"name", "roll_no", "mobile_no"}
    missing_headers = required_headers - normalized_headers
    if missing_headers:
        flash(
            f"Missing required CSV column(s): {', '.join(sorted(missing_headers))}.",
            "error",
        )
        return redirect(url_for("admin.admin_dashboard", tab="users"))

    try:
        supabase = get_supabase()
        existing_resp = supabase.table("users").select("roll_no").execute()
        existing_rolls = {row["roll_no"] for row in (existing_resp.data or [])}
    except Exception:
        flash("Could not verify existing users in database.", "error")
        return redirect(url_for("admin.admin_dashboard", tab="users"))

    seen_rolls = set(existing_rolls)
    records_to_insert = []
    skipped = 0

    for raw_row in reader:
        row = {
            (k.strip().lower() if k else ""): (v.strip() if isinstance(v, str) else "")
            for k, v in raw_row.items()
        }
        # Ignore completely blank lines
        if not any(row.values()):
            continue

        name = row.get("name", "")
        roll_no = row.get("roll_no", "")
        mobile_no = row.get("mobile_no", "")
        role = row.get("role", "").lower() or "student"
        department = row.get("department", "") or None
        year = row.get("year", "") or None
        section = row.get("section", "") or None
        # Accept either 'email' or 'mail' column header
        email_raw = row.get("email", "") or row.get("mail", "")
        email = email_raw.lower() if email_raw else None

        if not name or not roll_no or not mobile_no:
            skipped += 1
            continue

        if email and "@" not in email:
            skipped += 1
            continue

        if role not in ALLOWED_CREATABLE_ROLES:
            skipped += 1
            continue

        if roll_no in seen_rolls:
            skipped += 1
            continue

        seen_rolls.add(roll_no)
        # Use scrypt:8192:8:1 for bulk CSV so 150+ users stay well within
        # Vercel serverless execution limits while remaining memory-hard.
        records_to_insert.append(
            {
                "name": name,
                "roll_no": roll_no,
                "mobile_no_hash": generate_password_hash(
                    mobile_no, method="scrypt:8192:8:1"
                ),
                "role": role,
                "qr_token": secrets.token_urlsafe(16),
                "department": department,
                "year": year,
                "section": section,
                "email": email,
            }
        )

    added = 0
    if records_to_insert:
        try:
            chunk_size = 100
            for i in range(0, len(records_to_insert), chunk_size):
                chunk = records_to_insert[i : i + chunk_size]
                supabase.table("users").insert(chunk).execute()
                added += len(chunk)
        except Exception:
            flash(
                f"Upload interrupted after adding {added} user(s). Please check for duplicates and retry.",
                "error",
            )
            return redirect(url_for("admin.admin_dashboard", tab="users"))

    if added > 0 and skipped == 0:
        flash(f"CSV upload complete: {added} user(s) added.", "success")
    elif added > 0:
        flash(
            f"CSV upload complete: {added} user(s) added, {skipped} skipped (duplicates or invalid rows).",
            "success",
        )
    else:
        flash(
            f"No new users added. {skipped} row(s) skipped (duplicates or invalid rows).",
            "warning",
        )

    return redirect(url_for("admin.admin_dashboard", tab="users"))


@admin_bp.route("/admin/sample-csv", methods=["GET"])
@role_required("admin")
def download_sample_csv():
    """Return a sample CSV showing the expected bulk upload format."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        ["name", "roll_no", "mobile_no", "role", "department", "year", "section", "email"]
    )
    writer.writerow(
        ["Aarav Sharma", "WS-2001", "9876543210", "student", "CSE", "2", "A", "aarav@college.edu"]
    )
    writer.writerow(
        ["Priya Nair", "WS-2002", "9876543211", "student", "ECE", "3", "B", "priya@college.edu"]
    )
    writer.writerow(
        ["Rohan Verma", "COORD02", "9876543212", "coordinator", "CSE", "4", "A", "rohan@college.edu"]
    )

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=quickroll_sample_users.csv"
        },
    )


def _csv_safe(value: str | None) -> str:
    """Prevent spreadsheet formula injection when exporting user-supplied text."""
    text = str(value or "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


def _slugify_filename(text: str) -> str:
    """Build a safe ASCII filename slug for Content-Disposition."""
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "session").strip()).strip("-").lower()
    return slug[:50] or "session"


@admin_bp.route("/admin/export-csv/<session_id>", methods=["GET"])
@role_required("admin", "coordinator")
def export_csv(session_id: str):
    """Export full attendance report for a session as an in-memory CSV."""
    if not UUID_RE.match(session_id):
        return ("Invalid session ID.", 400)

    supabase = get_supabase()
    session_resp = (
        supabase.table("sessions")
        .select("id, title, session_date")
        .eq("id", session_id)
        .limit(1)
        .execute()
    )
    session_rows = session_resp.data or []
    if not session_rows:
        return ("Session not found.", 404)

    session_info = session_rows[0]

    try:
        students_resp = (
            supabase.table("users")
            .select("id, roll_no, name, department, year, section, email")
            .eq("role", "student")
            .order("roll_no", desc=False)
            .execute()
        )
    except Exception:
        students_resp = (
            supabase.table("users")
            .select("id, roll_no, name")
            .eq("role", "student")
            .order("roll_no", desc=False)
            .execute()
        )
    students = students_resp.data or []

    att_resp = (
        supabase.table("attendance")
        .select("student_id, status, marked_at")
        .eq("session_id", session_id)
        .execute()
    )
    att_by_student = {row["student_id"]: row for row in (att_resp.data or [])}

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        ["Roll No", "Name", "Department", "Year", "Section", "Email", "Status", "Marked At"]
    )

    for student in students:
        record = att_by_student.get(student["id"])
        is_present = bool(record and record.get("status") == "Present")
        status = "Present" if is_present else "Absent"
        marked_at = (
            _format_timestamp_fallback(record.get("marked_at")) if is_present else ""
        )
        writer.writerow(
            [
                _csv_safe(student.get("roll_no")),
                _csv_safe(student.get("name")),
                _csv_safe(student.get("department")),
                _csv_safe(student.get("year")),
                _csv_safe(student.get("section")),
                _csv_safe(student.get("email")),
                status,
                marked_at,
            ]
        )

    filename = (
        f"quickroll_{session_info.get('session_date', 'report')}_"
        f"{_slugify_filename(session_info.get('title', 'session'))}.csv"
    )
    return Response(
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@admin_bp.route("/admin/users/<user_id>/delete", methods=["POST"])
@role_required("admin")
def delete_user(user_id: str):
    """Delete a user account (self-deletion blocked)."""
    user = current_user()
    if user_id == user["user_id"]:
        flash("You cannot delete your own admin account.", "error")
        return redirect(url_for("admin.admin_dashboard", tab="users"))

    if not UUID_RE.match(user_id):
        flash("Invalid user ID.", "error")
        return redirect(url_for("admin.admin_dashboard", tab="users"))

    try:
        supabase = get_supabase()
        resp = supabase.table("users").delete().eq("id", user_id).execute()
        if resp.data:
            flash("User deleted successfully.", "success")
        else:
            flash("User not found.", "warning")
    except Exception:
        flash("Could not delete user. Please try again.", "error")

    return redirect(url_for("admin.admin_dashboard", tab="users"))
