from email.message import EmailMessage
import html
import os
import smtplib


def smtp_is_configured() -> bool:
    """Return True if minimum SMTP settings are present in env vars."""
    return bool(
        os.getenv("SMTP_HOST")
        and os.getenv("SMTP_USER")
        and os.getenv("SMTP_PASSWORD")
    )


def send_password_reset_email(to_email: str, user_name: str, reset_url: str) -> bool:
    """Send a password reset link via SMTP (stdlib, zero extra dependencies).

    Returns True when sent successfully, False if SMTP isn't configured or sending fails.
    """
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port_raw = os.getenv("SMTP_PORT", "587").strip()
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "").strip()
    smtp_from = os.getenv("SMTP_FROM", smtp_user).strip()

    if not smtp_host or not smtp_user or not smtp_password:
        return False

    try:
        smtp_port = int(smtp_port_raw)
    except ValueError:
        smtp_port = 587

    msg = EmailMessage()
    msg["Subject"] = "QuickRoll — Reset Your Password"
    msg["From"] = smtp_from
    msg["To"] = to_email

    display_name = user_name or "there"
    safe_name = html.escape(display_name)
    safe_url = html.escape(reset_url, quote=True)
    msg.set_content(
        f"Hello {display_name},\n\n"
        "We received a request to reset your QuickRoll password.\n"
        "Click the link below to set a new password (valid for 30 minutes):\n\n"
        f"{reset_url}\n\n"
        "If you did not request this, you can safely ignore this email.\n"
    )
    msg.add_alternative(
        f"""
        <html>
          <body style="font-family:system-ui,-apple-system,sans-serif;background:#f8fafc;padding:24px;color:#0f172a;">
            <div style="max-width:480px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:16px;padding:28px;">
              <h2 style="margin:0 0 8px;color:#4f46e5;">QuickRoll Password Reset</h2>
              <p style="margin:0 0 16px;font-size:14px;line-height:1.6;">Hello {safe_name},</p>
              <p style="margin:0 0 20px;font-size:14px;line-height:1.6;">
                We received a request to reset your QuickRoll account password. Click the button below to choose a new password (this link expires in <strong>30 minutes</strong>):
              </p>
              <p style="margin:0 0 24px;text-align:center;">
                <a href="{safe_url}" style="display:inline-block;background:#4f46e5;color:#ffffff;text-decoration:none;font-weight:600;font-size:14px;padding:12px 24px;border-radius:10px;">
                  Reset Password
                </a>
              </p>
              <p style="margin:0;font-size:12px;color:#64748b;line-height:1.5;">
                If the button does not work, copy and paste this link into your browser:<br />
                <a href="{safe_url}" style="color:#4f46e5;">{safe_url}</a>
              </p>
              <hr style="border:none;border-top:1px solid #e2e8f0;margin:20px 0;" />
              <p style="margin:0;font-size:12px;color:#94a3b8;">If you didn't request this reset, you can safely ignore this email.</p>
            </div>
          </body>
        </html>
        """,
        subtype="html",
    )

    try:
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15) as server:
                server.login(smtp_user, smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_user, smtp_password)
                server.send_message(msg)
        return True
    except Exception:
        return False
