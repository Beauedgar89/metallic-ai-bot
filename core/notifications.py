"""
core/notifications.py
=====================
Email notification helpers for bot events.
Attempts to send via Dataiku messaging channel first,
and falls back to user secrets + direct SMTP.
Non-fatal — all failures are logged and swallowed.
"""

import logging
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

logger = logging.getLogger("app.core.notifications")

SMTP_HOST    = "notesgweur.michelin.com"
SMTP_PORT    = 465
FROM_ADDRESS = "Wyatt.Edgar@michelin.com"
DEFAULT_EMAIL_LIST = ["wyatt.edgar@michelin.com"]
MAIL_CHANNEL_ID = "michelin"


def send_notification_email(
    subject: str,
    body: str,
    to_address: str | list[str] = None,
    secret_key: str = "adgroup/E014683",
    html_body: str = None,
) -> None:
    """
    Send a notification email (plain text or HTML).

    Tries Dataiku messaging channel 'michelin' first.
    Falls back to user secret SMTP credentials.
    """
    recipients = (
        [to_address] if isinstance(to_address, str)
        else (to_address or DEFAULT_EMAIL_LIST)
    )

    # 1. Try Dataiku messaging channel
    try:
        from core.llm_client import get_client
        import os
        client = get_client()
        project_key = os.getenv("DATAIKU_PROJECT_KEY") or "PK_CQ_SERIES_REPORT"
        mail_channel = client.get_messaging_channel(MAIL_CHANNEL_ID)
        mail_channel.send(
            project_key=project_key,
            to=recipients,
            subject=subject,
            body=html_body if html_body else body,
            plain_text=False if html_body else True,
            sender=None,
        )
        logger.info("Notification email sent via Dataiku channel '%s': %s", MAIL_CHANNEL_ID, subject)
        return
    except Exception as chan_err:
        logger.debug("Messaging channel send not available (%s), trying direct SMTP", chan_err)

    # 2. Fallback to direct SMTP using Dataiku user secrets
    try:
        from core.llm_client import get_client
        client    = get_client()
        auth_info = client.get_auth_info(with_secrets=True)

        smtp_pass = None
        smtp_user = None
        for secret in auth_info.get("secrets", []):
            if secret["key"] == secret_key:
                smtp_pass = secret["value"]
                smtp_user = secret_key.split("/")[-1]   # e.g. "E014683"
                break

        if not smtp_pass:
            logger.warning(
                "Notification email skipped: secret '%s' not found and channel unavailable", secret_key
            )
            return

        msg            = MIMEMultipart("alternative" if html_body else "mixed")
        msg["From"]    = FROM_ADDRESS
        msg["To"]      = ", ".join(recipients)
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))
        if html_body:
            msg.attach(MIMEText(html_body, "html"))

        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=context) as server:
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)

        logger.info("Notification email sent via SMTP: %s", subject)

    except Exception as e:
        logger.warning("Notification email failed (non-fatal): %s", e)

