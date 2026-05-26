"""
core/notifications.py
=====================
Email notification helpers for bot events.
Pulls SMTP credentials from Dataiku user secrets.
Non-fatal — all failures are logged and swallowed.
"""

import logging
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

logger = logging.getLogger(__name__)

SMTP_HOST    = "notesgweur.michelin.com"
SMTP_PORT    = 465
FROM_ADDRESS = "Wyatt.Edgar@michelin.com"


def send_notification_email(
    subject: str,
    body: str,
    to_address: str,
    secret_key: str = "adgroup/E014683",
) -> None:
    """
    Send a plain-text notification email via Michelin SMTP.

    Credentials are pulled from Dataiku user secrets — never hardcoded.
    Silently skips if the Dataiku client is unavailable (e.g. local mode
    without a live connection).

    Args:
        subject:    Email subject line.
        body:       Plain text body.
        to_address: Recipient email address.
        secret_key: Key name in Dataiku user secrets for the SMTP password.
    """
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
                "Notification email skipped: secret '%s' not found", secret_key
            )
            return

        msg            = MIMEMultipart()
        msg["From"]    = FROM_ADDRESS
        msg["To"]      = to_address
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        context = ssl.create_default_context()
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=context) as server:
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)

        logger.info("Notification email sent: %s", subject)

    except Exception as e:
        logger.warning("Notification email failed (non-fatal): %s", e)