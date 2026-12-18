import logging
import smtplib
from email.message import EmailMessage
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from app.config import settings

logger = logging.getLogger(__name__)


def _send_smtp_email_sync(recipient: str, subject: str, text_body: str, html_body: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from_email
    msg["To"] = recipient
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    if settings.smtp_use_tls:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(msg)
    else:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(msg)


async def send_email(recipient: str, subject: str, text_body: str, html_body: str) -> None:
    if not settings.smtp_host or not settings.smtp_from_email:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "SMTP_NOT_CONFIGURED",
                "message": "Email delivery is not configured on the server. Please set SMTP_HOST, SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD, and SMTP_FROM_EMAIL.",
            },
        )
    try:
        await run_in_threadpool(_send_smtp_email_sync, recipient, subject, text_body, html_body)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to send email to %s", recipient)
        raise HTTPException(
            status_code=502,
            detail={
                "code": "EMAIL_DELIVERY_FAILED",
                "message": "Failed to deliver email via SMTP. Please check your email address or SMTP configuration.",
            },
        ) from exc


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
