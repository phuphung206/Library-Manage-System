"""Automated notifications (FR-14).

1. Due reminders  — N days before the due date (config: notifications.due_reminder_days)
2. Overdue alerts — once per overdue loan
3. Reservation ready — created by the circulation module when a copy is held for a member

Every notification is stored in the `notifications` table first (in-app inbox). E-mails are then
sent from that table (outbox pattern), so nothing is lost when SMTP is down or not configured.
"""
import smtplib
import socket
import ssl
from email.message import EmailMessage
from typing import Callable, List, Optional

from datetime import datetime

from src.repositories.notification_repository import NotificationRepository
from src.utils import email_templates


# Domains reserved for documentation/testing (RFC 2606 / RFC 6761) — mail to them is never delivered,
# so we skip it instead of producing bounce messages. Sample accounts use these domains.
RESERVED_EMAIL_DOMAINS = ("example.com", "example.net", "example.org")
RESERVED_EMAIL_SUFFIXES = (".example", ".test", ".invalid", ".localhost")


def is_deliverable(email: str) -> bool:
    domain = (email or "").rsplit("@", 1)[-1].strip().lower()
    if not domain or "@" not in (email or ""):
        return False
    if domain in RESERVED_EMAIL_DOMAINS or any(domain.endswith("." + d) for d in RESERVED_EMAIL_DOMAINS):
        return False
    return not domain.endswith(RESERVED_EMAIL_SUFFIXES)


class EmailError(Exception):
    """SMTP failure with a human-readable explanation."""


def explain_smtp_error(exc: Exception, host: str, port: int) -> str:
    """Turn low-level smtplib/socket errors into an actionable message."""
    text = str(exc)
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        if "534" in text or "Application-specific password" in text:
            return ("Gmail requires an App Password. Turn on 2-Step Verification and create one at "
                    "myaccount.google.com/apppasswords, then put it in config.ini [smtp] password.")
        return ("The SMTP server rejected the username/password. For Gmail use the 16-letter App Password "
                "(not your normal password) and your full Gmail address as username.")
    if isinstance(exc, smtplib.SMTPNotSupportedError) or "AUTH extension not supported" in text:
        return "The server requires TLS before login: set use_tls = yes (port 587) or use port 465."
    if isinstance(exc, (smtplib.SMTPServerDisconnected, ConnectionResetError, ConnectionAbortedError)):
        return (f"{host}:{port} closed the connection. This is usually caused by antivirus e-mail scanning "
                "(Avast/AVG/Kaspersky/ESET 'Mail Shield') or a network that blocks mail ports. "
                "Try port 465, disable the antivirus mail shield, or use another network (e.g. phone hotspot).")
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return f"Timed out connecting to {host}:{port}. The network or firewall probably blocks this port."
    if isinstance(exc, socket.gaierror):
        return f"Cannot resolve '{host}'. Check the host name in config.ini and your internet connection."
    if isinstance(exc, ConnectionRefusedError):
        return f"{host}:{port} refused the connection. Check host and port in config.ini."
    if isinstance(exc, ssl.SSLError):
        return (f"TLS error with {host}:{port} ({text}). Antivirus HTTPS/e-mail scanning often causes this; "
                "try port 465 or disable mail scanning.")
    return text


# Errors that mean "this port/route does not work", worth retrying on the implicit-TLS port 465
_CONNECTION_ERRORS = (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, ConnectionError,
                      socket.timeout, TimeoutError, ssl.SSLError, OSError)


class EmailSender:
    """Thin SMTP wrapper. Safe to call from a background thread (no database access).

    Port 465 uses implicit TLS; any other port uses STARTTLS when use_tls = yes.
    If port 587 is cut off (antivirus / blocked network), it automatically retries on port 465.
    """

    def __init__(self, smtp_settings):
        self.s = smtp_settings

    @property
    def enabled(self) -> bool:
        return self.s.enabled

    @property
    def _password(self) -> str:
        pwd = self.s.password or ""
        # Gmail shows App Passwords as "abcd efgh ijkl mnop"; the spaces are not part of it
        return pwd.replace(" ", "") if "gmail" in (self.s.host or "").lower() else pwd

    def _build(self, to_email: str, subject: str, body: str) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = self.s.sender or self.s.username
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.set_content(body)
        return msg

    def _deliver(self, port: int, msg: EmailMessage = None) -> None:
        """Connect on `port`, log in and (if msg is given) send it. Raises the raw smtplib/socket error."""
        ctx = ssl.create_default_context()
        if port == 465:
            smtp = smtplib.SMTP_SSL(self.s.host, port, timeout=20, context=ctx)
        else:
            smtp = smtplib.SMTP(self.s.host, port, timeout=20)
        with smtp:
            smtp.ehlo()
            if port != 465 and self.s.use_tls:
                smtp.starttls(context=ctx)
                smtp.ehlo()
            if self.s.username:
                try:
                    smtp.login(self.s.username, self._password)
                except smtplib.SMTPServerDisconnected as exc:
                    # Gmail drops the connection after rejecting the credentials, so smtplib reports a
                    # disconnect instead of a 535 error. Report it as the authentication problem it is.
                    raise smtplib.SMTPAuthenticationError(
                        535, b"Server closed the connection while checking the password") from exc
            if msg is not None:
                smtp.send_message(msg)
                self._sent = True  # never resend if only the closing handshake fails

    def _deliver_with_fallback(self, msg: EmailMessage = None) -> int:
        """Returns the port that worked."""
        self._sent = False
        try:
            self._deliver(self.s.port, msg)
            return self.s.port
        except smtplib.SMTPAuthenticationError as exc:
            raise EmailError(explain_smtp_error(exc, self.s.host, self.s.port)) from exc
        except _CONNECTION_ERRORS as first:
            if self._sent:
                return self.s.port
            if self.s.port == 465:
                raise EmailError(explain_smtp_error(first, self.s.host, self.s.port)) from first
            try:
                self._deliver(465, msg)
                print(f"SMTP port {self.s.port} failed ({first!r}); delivered via port 465 instead. "
                      "Set port = 465 in config.ini to skip the first attempt.")
                return 465
            except smtplib.SMTPAuthenticationError as exc:
                raise EmailError(explain_smtp_error(exc, self.s.host, 465)) from exc
            except Exception:
                raise EmailError(explain_smtp_error(first, self.s.host, self.s.port)) from first

    def send(self, to_email: str, subject: str, body: str) -> None:
        if not is_deliverable(to_email):
            print(f"E-mail skipped (reserved test domain): {to_email}")
            return
        self._deliver_with_fallback(self._build(to_email, subject, body))

    def test_connection(self) -> int:
        """Connect and log in without sending anything. Returns the working port."""
        return self._deliver_with_fallback(None)


class NotificationService:
    def __init__(self, repo: NotificationRepository, email_sender: Optional[EmailSender] = None,
                 due_reminder_days: int = 2, expire_holds: Optional[Callable[[], int]] = None,
                 config: Optional[Callable[[str, int], int]] = None):
        self.repo = repo
        self.email_sender = email_sender
        self.due_reminder_days = due_reminder_days
        self._expire_holds = expire_holds
        self._config = config  # get_config_value(key, default) -> reads system_configs (FR-16)

    def _cfg(self, key: str, default: int) -> int:
        try:
            return int(self._config(key, default)) if self._config else default
        except Exception:
            return default

    @property
    def email_enabled(self) -> bool:
        return bool(self.email_sender and self.email_sender.enabled)

    # ------------------------------------------------------------------
    # Jobs that create notifications (database only)
    # ------------------------------------------------------------------
    def generate_due_reminders(self) -> int:
        created = 0
        fine_per_day = self._cfg("FINE_PER_DAY_VND", 5000)
        max_renewals = self._cfg("MAX_RENEWAL_TIMES", 2)
        for loan in self.repo.loans_due_within(self.due_reminder_days):
            title, message = email_templates.due_reminder(loan, self.due_reminder_days, fine_per_day, max_renewals)
            if self.repo.exists(loan["member_id"], "DUE_REMINDER", title):
                continue
            self.repo.create(loan["member_id"], "DUE_REMINDER", title, message)
            created += 1
        return created

    def generate_overdue_alerts(self) -> int:
        created = 0
        fine_per_day = self._cfg("FINE_PER_DAY_VND", 5000)
        today = datetime.now().date()
        for loan in self.repo.overdue_loans():
            due = loan["due_date"]
            overdue_days = max(1, (today - (due.date() if isinstance(due, datetime) else due)).days)
            title, message = email_templates.overdue_alert(loan, overdue_days, fine_per_day)
            if self.repo.exists(loan["member_id"], "OVERDUE_ALERT", title):
                continue
            self.repo.create(loan["member_id"], "OVERDUE_ALERT", title, message)
            created += 1
        return created

    def run_scheduled_jobs(self) -> dict:
        """Expire 48h holds, create reminders and overdue alerts. Database only (main thread)."""
        expired = self._expire_holds() if self._expire_holds else 0
        return {
            "holds_expired": expired,
            "due_reminders": self.generate_due_reminders(),
            "overdue_alerts": self.generate_overdue_alerts(),
        }

    # ------------------------------------------------------------------
    # E-mail outbox: split in 3 steps so the SMTP part can run in a thread
    # ------------------------------------------------------------------
    def fetch_pending_emails(self) -> List[dict]:
        return self.repo.pending_emails() if self.email_enabled else []

    def send_emails(self, items: List[dict]) -> dict:
        """SMTP only — no database access, safe for a background thread."""
        sent, errors = [], []
        for item in items:
            try:
                self.email_sender.send(item["email"], email_templates.subject(item["title"]), item["message"])
                sent.append(item["notification_id"])
            except Exception as exc:  # keep going; failed ones stay in the outbox
                errors.append(f"{item['email']}: {exc}")
        return {"sent_ids": sent, "errors": errors}

    def mark_sent(self, notification_ids: List[int]) -> None:
        self.repo.mark_email_sent(notification_ids)

    def dispatch_emails(self) -> dict:
        """Synchronous version (command-line job)."""
        result = self.send_emails(self.fetch_pending_emails())
        self.mark_sent(result["sent_ids"])
        return {"emails_sent": len(result["sent_ids"]), "email_errors": result["errors"]}

    def run_all(self) -> dict:
        summary = self.run_scheduled_jobs()
        summary.update(self.dispatch_emails())
        summary["email_enabled"] = self.email_enabled
        return summary

    # ------------------------------------------------------------------
    # In-app inbox
    # ------------------------------------------------------------------
    def list_for_user(self, user_id: int, limit: int = 50) -> List[dict]:
        return self.repo.list_for_user(user_id, limit)

    def count_unread(self, user_id: int) -> int:
        return self.repo.count_unread(user_id)

    def mark_all_read(self, user_id: int) -> None:
        self.repo.mark_all_read(user_id)
