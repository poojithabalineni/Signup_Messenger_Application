import logging
import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from starlette.concurrency import run_in_threadpool
from app.config import settings
from app.exceptions import EmailDeliveryError

logger = logging.getLogger(__name__)


def _send_smtp_email_sync(recipient: str, subject: str, text_body: str, html_body: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from_email
    msg["To"] = recipient
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=settings.smtp_from_email.split("@")[-1] if "@" in settings.smtp_from_email else "lan.local")
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    if settings.smtp_use_tls:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username, settings.smtp_password)
            refused = server.send_message(msg)
    else:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username, settings.smtp_password)
            refused = server.send_message(msg)
    if refused:
        logger.warning("SMTP server refused recipients: %s", list(refused.keys()))
        raise smtplib.SMTPRecipientsRefused(refused)
    logger.info("SMTP server accepted message for %s (from=%s)", recipient, settings.smtp_from_email)


async def send_email(recipient: str, subject: str, text_body: str, html_body: str) -> None:
    if not settings.smtp_host or not settings.smtp_from_email:
        raise EmailDeliveryError(
            status_code=503,
            code="SMTP_NOT_CONFIGURED",
            message="Email delivery is not configured on the server. Please set SMTP_HOST, SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD, and SMTP_FROM_EMAIL.",
        )
    try:
        await run_in_threadpool(_send_smtp_email_sync, recipient, subject, text_body, html_body)
    except smtplib.SMTPAuthenticationError as exc:
        logger.error("SMTP authentication failed while sending email")
        raise EmailDeliveryError(
            message="Email server authentication failed. Please contact the administrator.",
        ) from exc
    except smtplib.SMTPRecipientsRefused as exc:
        logger.warning("SMTP recipient refused for %s", recipient)
        raise EmailDeliveryError(
            status_code=400,
            code="INVALID_RECIPIENT_EMAIL",
            message="The recipient email address was rejected by the mail server.",
        ) from exc
    except (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, TimeoutError, OSError) as exc:
        logger.error("SMTP connection/network error (%s) sending to %s", type(exc).__name__, recipient)
        raise EmailDeliveryError(
            status_code=503,
            code="EMAIL_SERVICE_UNAVAILABLE",
            message="Email server is temporarily unreachable. Please try again shortly.",
        ) from exc
    except (smtplib.SMTPDataError, smtplib.SMTPException) as exc:
        logger.exception("SMTP protocol error sending email to %s", recipient)
        raise EmailDeliveryError() from exc


async def send_otp_email(recipient: str, otp_code: str) -> None:
    subject = f"{settings.app_name} — Your Email Verification Code"
    text_body = (
        f"Your {settings.app_name} verification code is: {otp_code}\n\n"
        f"This code expires in {settings.otp_expire_minutes} minutes.\n"
        "If you did not request this code, you can safely ignore this email."
    )
    html_body = f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;background:#0b1324;color:#e2e8f0;border-radius:12px;">
      <h2 style="margin:0 0 12px;color:#38bdf8;">{settings.app_name}</h2>
      <p style="margin:0 0 16px;font-size:14px;line-height:1.6;">
        Use the verification code below to verify your email address:
      </p>
      <div style="font-size:28px;font-weight:700;letter-spacing:6px;text-align:center;padding:16px;background:#132038;border-radius:8px;color:#ffffff;">
        {otp_code}
      </div>
      <p style="margin:16px 0 0;font-size:12px;color:#94a3b8;">
        This code expires in {settings.otp_expire_minutes} minutes. If you did not request it, ignore this message.
      </p>
    </div>
    """
    await send_email(recipient, subject, text_body, html_body)


async def send_password_reset_email(recipient: str, otp_code: str) -> None:
    subject = f"{settings.app_name} — Password Reset Code"
    text_body = (
        f"Your {settings.app_name} password reset code is: {otp_code}\n\n"
        f"This code expires in {settings.otp_expire_minutes} minutes.\n"
        "If you did not request a password reset, please secure your account."
    )
    html_body = f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;background:#0b1324;color:#e2e8f0;border-radius:12px;">
      <h2 style="margin:0 0 12px;color:#38bdf8;">{settings.app_name} — Password Reset</h2>
      <p style="margin:0 0 16px;font-size:14px;line-height:1.6;">
        Use the verification code below to reset your password:
      </p>
      <div style="font-size:28px;font-weight:700;letter-spacing:6px;text-align:center;padding:16px;background:#132038;border-radius:8px;color:#ffffff;">
        {otp_code}
      </div>
      <p style="margin:16px 0 0;font-size:12px;color:#94a3b8;">
        This code expires in {settings.otp_expire_minutes} minutes. If you did not request this reset, you can safely ignore this email.
      </p>
    </div>
    """
    await send_email(recipient, subject, text_body, html_body)


async def send_account_recovery_email(recipient: str, otp_code: str) -> None:
    subject = f"{settings.app_name} — Account Recovery Verification"
    text_body = (
        f"Your {settings.app_name} account recovery code is: {otp_code}\n\n"
        f"This code expires in {settings.otp_expire_minutes} minutes.\n"
        "If you did not initiate account recovery, someone may be trying to access your account."
    )
    html_body = f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;background:#0b1324;color:#e2e8f0;border-radius:12px;">
      <h2 style="margin:0 0 12px;color:#38bdf8;">{settings.app_name} — Account Recovery</h2>
      <p style="margin:0 0 16px;font-size:14px;line-height:1.6;">
        Enter this verification code to confirm ownership and recover access to your account:
      </p>
      <div style="font-size:28px;font-weight:700;letter-spacing:6px;text-align:center;padding:16px;background:#132038;border-radius:8px;color:#ffffff;">
        {otp_code}
      </div>
      <p style="margin:16px 0 0;font-size:12px;color:#94a3b8;">
        This code expires in {settings.otp_expire_minutes} minutes. Completing recovery will sign out all active sessions.
      </p>
    </div>
    """
    await send_email(recipient, subject, text_body, html_body)


async def send_invite_email(
    recipient: str,
    invite_url: str,
    inviter_name: str,
    note: str | None,
    expires_label: str,
) -> None:
    """Send a formatted LAN Messenger invitation email via the configured SMTP server."""
    subject = f"You've been invited to join {settings.app_name}!"
    note_text = f"\n{note}\n" if note else ""
    text_body = (
        f"Hello,\n\n"
        f"You have been invited to join {settings.app_name} by {inviter_name}.\n"
        f"{note_text}\n"
        f"Click the link below to accept your invitation:\n"
        f"{invite_url}\n\n"
        f"This invitation expires in {expires_label}.\n\n"
        f"We look forward to having you!\n"
        f"{settings.app_name} Team"
    )
    note_html = (
        f'<p style="margin:0 0 16px;padding:12px 14px;border-left:3px solid #00a884;background:#132038;border-radius:6px;font-size:14px;color:#e2e8f0;">{note}</p>'
        if note
        else ""
    )
    html_body = f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:500px;margin:0 auto;padding:28px;background:#111b21;color:#e9edef;border-radius:14px;border:1px solid #2a3942;">
      <h2 style="margin:0 0 14px;color:#00a884;">{settings.app_name}</h2>
      <p style="margin:0 0 14px;font-size:15px;line-height:1.55;">Hello,</p>
      <p style="margin:0 0 16px;font-size:14px;line-height:1.6;">
        You have been invited to join <strong>{settings.app_name}</strong> by <strong>{inviter_name}</strong>.
      </p>
      {note_html}
      <div style="margin:22px 0;text-align:center;">
        <a href="{invite_url}" style="display:inline-block;padding:12px 24px;background:#00a884;color:#111b21;font-weight:700;text-decoration:none;border-radius:999px;font-size:14px;">
          Join {settings.app_name}
        </a>
      </div>
      <p style="margin:0 0 10px;font-size:12px;color:#8696a0;">
        Or open this link: <a href="{invite_url}" style="color:#00a884;">{invite_url}</a>
      </p>
      <p style="margin:14px 0 0;font-size:12px;color:#8696a0;">
        This invitation expires in <strong>{expires_label}</strong>.
      </p>
      <p style="margin:16px 0 0;font-size:13px;color:#aebac1;">
        We look forward to having you!<br/>{settings.app_name} Team
      </p>
    </div>
    """
    await send_email(recipient, subject, text_body, html_body)
