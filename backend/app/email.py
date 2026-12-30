"""Optional email automation for AgentFlow.

Sends:
- Invitation emails (employee generates upload link)
- KYC submission emails (agent submits documents)
- Resubmission emails (KYC team requests resubmission)
- Decision emails (final KYC approve/reject)

Email is optional. If SMTP credentials are not configured, the application
remains fully functional and emails are simply skipped (with a logged note).

Configuration is read from environment variables (see .env.example):
- SMTP_HOST, SMTP_PORT, SMTP_USE_TLS, SMTP_USERNAME, SMTP_PASSWORD
- SMTP_FROM_EMAIL, SMTP_FROM_NAME
- KYC_TEAM_EMAIL, COMPANY_EMAIL_DOMAIN
- APP_BASE_URL
"""

import os
import logging
import smtplib
from email.message import EmailMessage
from typing import List, Optional

logger = logging.getLogger("agentflow.email")

SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587") or 587)
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").strip().lower() == "true"
SMTP_USERNAME = os.getenv("SMTP_USERNAME", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()
SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", "").strip()
SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", "AgentFlow KYC")

KYC_TEAM_EMAIL = os.getenv("KYC_TEAM_EMAIL", "").strip()
COMPANY_EMAIL_DOMAIN = os.getenv("COMPANY_EMAIL_DOMAIN", "example.com")
APP_BASE_URL = os.getenv("APP_BASE_URL", "http://127.0.0.1:8000").strip().rstrip("/")


def _is_configured() -> bool:
    """Return True if SMTP credentials are fully configured."""
    return bool(SMTP_HOST and SMTP_USERNAME and SMTP_PASSWORD and SMTP_FROM_EMAIL)


def send_email(to: str, subject: str, body: str, html: Optional[str] = None) -> bool:
    """Send a single email via SMTP.

    Returns True if sent successfully, False otherwise. Never raises —
    failures are logged so the calling flow can continue without email.
    """
    if not _is_configured():
        logger.info(
            "EMAIL SKIPPED (SMTP not configured): to=%s subject=%s",
            to, subject,
        )
        return False

    msg = EmailMessage()
    msg["From"] = f"{SMTP_FROM_NAME} <{SMTP_FROM_EMAIL}>"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    if html:
        msg.add_alternative(html, subtype="html")

    try:
        if SMTP_USE_TLS:
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as server:
                server.starttls()
                if SMTP_USERNAME and SMTP_PASSWORD:
                    server.login(SMTP_USERNAME, SMTP_PASSWORD)
                server.send_message(msg)
        else:
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as server:
                if SMTP_USERNAME and SMTP_PASSWORD:
                    server.login(SMTP_USERNAME, SMTP_PASSWORD)
                server.send_message(msg)
        logger.info("EMAIL SENT: to=%s subject=%s", to, subject)
        return True
    except Exception as exc:  # pragma: no cover - network failure path
        logger.error("EMAIL FAILED: to=%s subject=%s error=%s", to, subject, exc)
        return False


def send_invitation_email(
    agent_email: str,
    agent_name: str,
    member_id: str,
    upload_link: str,
    sender_email: str,
) -> bool:
    """Send an invitation upload link to a travel agent."""
    subject = "AgentFlow: Your KYC Document Upload Link"
    body = (
        f"Dear {agent_name},\n\n"
        f"You have been invited to submit your KYC documents for Member ID: {member_id}\n\n"
        f"Upload link: {upload_link}\n\n"
        f"This link is unique to your Member ID. Please keep it secure and do not share it.\n\n"
        f"Regards,\n{SMTP_FROM_NAME}\n{COMPANY_EMAIL_DOMAIN}"
    )
    html = (
        f"<p>Dear {agent_name},</p>"
        f"<p>You have been invited to submit your KYC documents for Member ID: <strong>{member_id}</strong></p>"
        f"<p><a href=\"{upload_link}\" style=\"background:#2563eb;color:#fff;padding:10px 20px;"
        f"text-decoration:none;border-radius:6px;\">Upload Documents</a></p>"
        f"<p>This link is unique to your Member ID. Please keep it secure.</p>"
        f"<p>Regards,<br>{SMTP_FROM_NAME}<br>{COMPANY_EMAIL_DOMAIN}</p>"
    )
    return send_email(agent_email, subject, body, html)


def send_kyc_submission_email(
    kyc_email: str,
    agent_name: str,
    member_id: str,
    business_name: str,
    business_type: str,
    agent_email: str,
    phone: str,
    document_list: str,
    employee_only_link: str,
) -> bool:
    """Notify the KYC team that a new agent submission is ready for review."""
    subject = f"AgentFlow: New KYC Submission - {member_id}"
    body = (
        f"A new travel agent has submitted KYC documents for review.\n\n"
        f"Agent Name: {agent_name}\n"
        f"Member ID: {member_id}\n"
        f"Business Name: {business_name}\n"
        f"Business Type: {business_type}\n"
        f"Registered Email: {agent_email}\n"
        f"Phone: {phone}\n\n"
        f"Documents:\n{document_list}\n\n"
        f"Employee-only document access: {employee_only_link}\n\n"
        f"Please review and make a final KYC decision.\n\n"
        f"Regards,\n{SMTP_FROM_NAME}\n{COMPANY_EMAIL_DOMAIN}"
    )
    html = (
        f"<h2>New KYC Submission Ready for Review</h2>"
        f"<table border=\"1\" cellpadding=\"6\" cellspacing=\"0\">"
        f"<tr><td><strong>Agent Name</strong></td><td>{agent_name}</td></tr>"
        f"<tr><td><strong>Member ID</strong></td><td>{member_id}</td></tr>"
        f"<tr><td><strong>Business Name</strong></td><td>{business_name}</td></tr>"
        f"<tr><td><strong>Business Type</strong></td><td>{business_type}</td></tr>"
        f"<tr><td><strong>Registered Email</strong></td><td>{agent_email}</td></tr>"
        f"<tr><td><strong>Phone</strong></td><td>{phone}</td></tr>"
        f"<tr><td><strong>Documents</strong></td><td><pre>{document_list}</pre></td></tr>"
        f"<tr><td><strong>Document Access</strong></td>"
        f"<td><a href=\"{employee_only_link}\">View Documents (Employee Only)</a></td></tr>"
        f"</table>"
        f"<p>Please review and make a final KYC decision.</p>"
        f"<p>Regards,<br>{SMTP_FROM_NAME}<br>{COMPANY_EMAIL_DOMAIN}</p>"
    )
    return send_email(kyc_email, subject, body, html)


def send_resubmission_email(
    agent_email: str,
    agent_name: str,
    member_id: str,
    remarks: str,
) -> bool:
    """Notify an agent that the KYC team has requested resubmission."""
    subject = f"AgentFlow: Resubmission Required - {member_id}"
    body = (
        f"Dear {agent_name},\n\n"
        f"The KYC team has requested that you resubmit documents for Member ID: {member_id}\n\n"
        f"Reviewer remarks: {remarks}\n\n"
        f"Please log in to your upload portal and resubmit the required documents.\n\n"
        f"Regards,\n{SMTP_FROM_NAME}\n{COMPANY_EMAIL_DOMAIN}"
    )
    html = (
        f"<p>Dear {agent_name},</p>"
        f"<p>The KYC team has requested that you resubmit documents for Member ID: <strong>{member_id}</strong></p>"
        f"<p><strong>Reviewer remarks:</strong> {remarks}</p>"
        f"<p>Please log in to your upload portal and resubmit the required documents.</p>"
        f"<p>Regards,<br>{SMTP_FROM_NAME}<br>{COMPANY_EMAIL_DOMAIN}</p>"
    )
    return send_email(agent_email, subject, body, html)


def send_decision_email(
    agent_email: str,
    agent_name: str,
    member_id: str,
    decision: str,
    remarks: str,
) -> bool:
    """Notify an agent of the final KYC decision."""
    subject = f"AgentFlow: KYC Decision Recorded - {member_id}"
    body = (
        f"Dear {agent_name},\n\n"
        f"The final KYC decision has been recorded for Member ID: {member_id}\n\n"
        f"Decision: {decision}\n"
        f"Remarks: {remarks}\n\n"
        f"Thank you for using AgentFlow.\n\n"
        f"Regards,\n{SMTP_FROM_NAME}\n{COMPANY_EMAIL_DOMAIN}"
    )
    html = (
        f"<p>Dear {agent_name},</p>"
        f"<p>The final KYC decision has been recorded for Member ID: <strong>{member_id}</strong></p>"
        f"<p><strong>Decision:</strong> {decision}</p>"
        f"<p><strong>Remarks:</strong> {remarks}</p>"
        f"<p>Thank you for using AgentFlow.</p>"
        f"<p>Regards,<br>{SMTP_FROM_NAME}<br>{COMPANY_EMAIL_DOMAIN}</p>"
    )
    return send_email(agent_email, subject, body, html)
