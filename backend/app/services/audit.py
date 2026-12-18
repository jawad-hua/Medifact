from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from ..models import AccessAuditLog, Notification, User, utcnow
from ..security import hash_token, iso


def log_audit(
    db: Session,
    *,
    actor: Optional[User],
    action: str,
    patient_owner_user_id: Optional[str] = None,
    permission_id: Optional[str] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    detail: Optional[str] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    actor_role: Optional[str] = None,
) -> AccessAuditLog:
    entry = AccessAuditLog(
        permission_id=permission_id,
        actor_user_id=actor.id if actor else None,
        actor_role=actor_role or (actor.role if actor else None),
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        patient_owner_user_id=patient_owner_user_id,
        ip_address=ip_address,
        user_agent=(user_agent or "")[:300] or None,
        detail=detail,
    )
    db.add(entry)
    return entry


def notify(
    db: Session,
    user_id: str,
    title: str,
    body: Optional[str] = None,
    kind: str = "system",
    link: Optional[str] = None,
) -> Notification:
    note = Notification(user_id=user_id, title=title[:200], body=body, kind=kind, link=link)
    db.add(note)
    return note


def maybe_email_reminder(user: User, subject: str, body: str) -> bool:
    """Optional SMTP email. In-app + browser notifications do not depend on this."""
    from ..config import settings

    if not (settings.smtp_host and settings.smtp_from):
        return False
    try:
        import smtplib
        from email.message import EmailMessage

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = settings.smtp_from
        msg["To"] = user.email
        msg.set_content(body)
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            smtp.starttls()
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)
        return True
    except Exception:
        return False
