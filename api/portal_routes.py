import re
from datetime import datetime, timezone

from flask import Blueprint, jsonify, render_template, request

try:
    from api.auth import current_user, role_required
    from api.db import get_supabase
except ModuleNotFoundError as exc:
    if exc.name not in ("api", "api.auth", "api.db"):
        raise
    from auth import current_user, role_required
    from db import get_supabase

portal_bp = Blueprint("portal", __name__)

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


def _build_session_attendance_payload(supabase, session_id: str) -> dict:
    """Return summary counts and all students with status for one session."""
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

    rows = []
    present_count = 0
    for student in students:
        record = att_by_student.get(student["id"])
        is_present = bool(record and record.get("status") == "Present")
        if is_present:
            present_count += 1
        marked_at = record.get("marked_at") if is_present else None
        rows.append(
            {
                "id": student["id"],
                "roll_no": student["roll_no"],
                "name": student["name"],
                "status": "Present" if is_present else "Absent",
                "marked_at": marked_at,
                "marked_at_display": _format_timestamp_fallback(marked_at),
            }
        )

    total_students = len(students)
    absent_count = total_students - present_count
    percentage = (
        round((present_count / total_students) * 100, 1) if total_students > 0 else 0.0
    )

    return {
        "session_id": session_id,
        "summary": {
            "total_students": total_students,
            "present_count": present_count,
            "absent_count": absent_count,
            "percentage": percentage,
        },
        "students": rows,
    }


@portal_bp.route("/student", methods=["GET"])
@role_required("student")
def student_dashboard():
    """Strictly private Student Portal: own QR code + own attendance history only."""
    user = current_user()
    supabase = get_supabase()

    # Fetch ONLY this logged-in student's profile & QR token
    try:
        student_resp = (
            supabase.table("users")
            .select("id, roll_no, name, qr_token, department, year, section, email")
            .eq("id", user["user_id"])
            .eq("role", "student")
            .limit(1)
            .execute()
        )
    except Exception:
        student_resp = (
            supabase.table("users")
            .select("id, roll_no, name, qr_token")
            .eq("id", user["user_id"])
            .eq("role", "student")
            .limit(1)
            .execute()
        )
    student_rows = student_resp.data or []
    student = student_rows[0] if student_rows else {
        "id": user["user_id"],
        "roll_no": user["roll_no"],
        "name": user["name"],
        "qr_token": "",
        "department": None,
        "year": None,
        "section": None,
        "email": None,
    }

    # Fetch workshop sessions ordered by date/time (most recent first)
    sessions_resp = (
        supabase.table("sessions")
        .select("id, title, session_date, start_time, end_time")
        .order("session_date", desc=True)
        .order("start_time", desc=True)
        .execute()
    )
    sessions = sessions_resp.data or []

    # Fetch ONLY this student's attendance records
    att_resp = (
        supabase.table("attendance")
        .select("session_id, status, marked_at")
        .eq("student_id", user["user_id"])
        .execute()
    )
    att_by_session = {row["session_id"]: row for row in (att_resp.data or [])}

    history = []
    present_count = 0
    for s in sessions:
        record = att_by_session.get(s["id"])
        is_present = bool(record and record.get("status") == "Present")
        if is_present:
            present_count += 1
        marked_at = record.get("marked_at") if is_present else None
        history.append(
            {
                "id": s["id"],
                "title": s["title"],
                "session_date": s["session_date"],
                "start_time_display": _format_time_display(s.get("start_time")),
                "end_time_display": _format_time_display(s.get("end_time")),
                "status": "Present" if is_present else "Absent",
                "marked_at_iso": marked_at or "",
                "marked_at_display": _format_timestamp_fallback(marked_at),
            }
        )

    total_sessions = len(sessions)
    absent_count = total_sessions - present_count
    percentage = (
        round((present_count / total_sessions) * 100, 1) if total_sessions > 0 else 0.0
    )

    return render_template(
        "student.html",
        user=user,
        student=student,
        history=history,
        summary={
            "total_sessions": total_sessions,
            "present_count": present_count,
            "absent_count": absent_count,
            "percentage": percentage,
        },
    )


@portal_bp.route("/coordinator", methods=["GET"])
@role_required("coordinator")
def coordinator_dashboard():
    """Coordinator Live QR Scanner and full session attendance dashboard."""
    user = current_user()
    supabase = get_supabase()

    sessions_resp = (
        supabase.table("sessions")
        .select("id, title, session_date, start_time, end_time")
        .order("session_date", desc=True)
        .order("start_time", desc=True)
        .execute()
    )
    sessions = sessions_resp.data or []
    for s in sessions:
        s["start_time_display"] = _format_time_display(s.get("start_time"))
        s["end_time_display"] = _format_time_display(s.get("end_time"))

    requested_session_id = request.args.get("session_id", "").strip()
    selected_session = None
    if requested_session_id:
        selected_session = next(
            (s for s in sessions if s["id"] == requested_session_id), None
        )
    if selected_session is None and sessions:
        selected_session = sessions[0]

    initial_attendance = {
        "session_id": selected_session["id"] if selected_session else "",
        "summary": {
            "total_students": 0,
            "present_count": 0,
            "absent_count": 0,
            "percentage": 0.0,
        },
        "students": [],
    }
    if selected_session:
        initial_attendance = _build_session_attendance_payload(
            supabase, selected_session["id"]
        )

    return render_template(
        "coordinator.html",
        user=user,
        sessions=sessions,
        selected_session=selected_session,
        initial_attendance=initial_attendance,
    )


@portal_bp.route("/api/session-attendance/<session_id>", methods=["GET"])
@role_required("coordinator", "admin")
def get_session_attendance(session_id: str):
    """Return summary counts and full student Present/Absent list for a session."""
    if not UUID_RE.match(session_id):
        return jsonify({"status": "error", "message": "Invalid session ID."}), 400

    try:
        supabase = get_supabase()
        session_check = (
            supabase.table("sessions")
            .select("id")
            .eq("id", session_id)
            .limit(1)
            .execute()
        )
        if not session_check.data:
            return jsonify({"status": "error", "message": "Session not found."}), 404

        payload = _build_session_attendance_payload(supabase, session_id)
        return jsonify(payload), 200
    except Exception:
        return (
            jsonify(
                {
                    "status": "error",
                    "message": "Unable to load session attendance.",
                }
            ),
            500,
        )


@portal_bp.route("/api/mark-attendance", methods=["POST"])
@role_required("coordinator", "admin")
def mark_attendance():
    """Mark a student Present by qr_token (or roll_no only via manual fallback)."""
    user = current_user()
    data = request.get_json(silent=True) or {}

    session_id = str(data.get("session_id") or "").strip()
    qr_token = str(data.get("qr_token") or "").strip()
    allow_roll_no = bool(data.get("allow_roll_no", False))

    if not session_id or not UUID_RE.match(session_id):
        return (
            jsonify({"status": "error", "message": "Please select a valid session."}),
            400,
        )

    if not qr_token:
        return (
            jsonify({"status": "error", "message": "QR token is required."}),
            400,
        )

    try:
        supabase = get_supabase()

        # Verify the session exists
        session_resp = (
            supabase.table("sessions")
            .select("id")
            .eq("id", session_id)
            .limit(1)
            .execute()
        )
        if not session_resp.data:
            return (
                jsonify({"status": "error", "message": "Selected session not found."}),
                404,
            )

        # Look up student by exact qr_token match
        student_resp = (
            supabase.table("users")
            .select("id, roll_no, name")
            .eq("qr_token", qr_token)
            .eq("role", "student")
            .limit(1)
            .execute()
        )
        student_rows = student_resp.data or []

        # Allow exact roll_no lookup only from the coordinator manual fallback form
        if not student_rows and allow_roll_no:
            student_resp = (
                supabase.table("users")
                .select("id, roll_no, name")
                .eq("roll_no", qr_token)
                .eq("role", "student")
                .limit(1)
                .execute()
            )
            student_rows = student_resp.data or []

        if not student_rows:
            return (
                jsonify(
                    {
                        "status": "error",
                        "message": "Invalid QR code / Student not found",
                    }
                ),
                404,
            )

        student = student_rows[0]
        now_iso = datetime.now(timezone.utc).isoformat()

        try:
            insert_resp = (
                supabase.table("attendance")
                .insert(
                    {
                        "session_id": session_id,
                        "student_id": student["id"],
                        "status": "Present",
                        "marked_by": user["user_id"],
                        "marked_at": now_iso,
                    }
                )
                .execute()
            )
            marked_at = (
                insert_resp.data[0].get("marked_at", now_iso)
                if insert_resp.data
                else now_iso
            )
        except Exception as insert_exc:
            err_text = str(insert_exc).lower()
            if "23505" in err_text or "duplicate" in err_text or "unique" in err_text:
                existing_resp = (
                    supabase.table("attendance")
                    .select("marked_at")
                    .eq("session_id", session_id)
                    .eq("student_id", student["id"])
                    .limit(1)
                    .execute()
                )
                existing_time = (
                    existing_resp.data[0].get("marked_at")
                    if existing_resp.data
                    else None
                )
                return (
                    jsonify(
                        {
                            "status": "duplicate",
                            "message": f"Already marked Present: {student['name']} ({student['roll_no']})",
                            "student": {
                                "id": student["id"],
                                "name": student["name"],
                                "roll_no": student["roll_no"],
                                "marked_at": existing_time,
                            },
                        }
                    ),
                    409,
                )
            raise

        return (
            jsonify(
                {
                    "status": "success",
                    "message": f"Marked Present: {student['name']} ({student['roll_no']})",
                    "student": {
                        "id": student["id"],
                        "name": student["name"],
                        "roll_no": student["roll_no"],
                        "marked_at": marked_at,
                    },
                }
            ),
            200,
        )
    except Exception:
        return (
            jsonify(
                {
                    "status": "error",
                    "message": "Could not mark attendance right now. Please try again.",
                }
            ),
            500,
        )
