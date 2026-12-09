"""Envio de correo por SMTP (opcional). Mailpit en local; Brevo/Resend (planes gratuitos) en produccion."""

import smtplib
from email.message import EmailMessage

import structlog

from erp.config import get_settings

log = structlog.get_logger()


def send_mail(to: str, subject: str, body: str) -> bool:
    """Devuelve True si se envio. Nunca lanza: un fallo de correo no debe romper la peticion."""
    s = get_settings()
    if not s.smtp_enabled:
        return False
    msg = EmailMessage()
    msg["From"] = s.mail_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as smtp:
            if s.smtp_user:
                smtp.starttls()
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
    except (OSError, smtplib.SMTPException) as exc:
        log.warning("mail_send_failed", error=type(exc).__name__)
        return False
    return True
