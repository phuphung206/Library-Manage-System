from datetime import date, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from src.services.notification_service import NotificationService
from src.services.report_service import ReportService

NOW = datetime(2026, 11, 30, 9, 0)


def _loan(loan_id, member_id, due):
    return {"loan_id": loan_id, "member_id": member_id, "due_date": due, "title": "Dune", "full_name": "Sofia"}


# ---------------- FR-14: notifications ----------------
def test_due_reminders_are_created_once():
    repo = MagicMock()
    repo.loans_due_within.return_value = [_loan(1, 3, NOW + timedelta(days=2))]
    repo.exists.side_effect = [False, True]
    svc = NotificationService(repo, None, due_reminder_days=2)
    assert svc.generate_due_reminders() == 1
    assert svc.generate_due_reminders() == 0
    repo.loans_due_within.assert_called_with(2)
    assert repo.create.call_args[0][1] == "DUE_REMINDER"


def test_overdue_alert_created_for_each_new_overdue_loan():
    repo = MagicMock()
    repo.overdue_loans.return_value = [_loan(1, 3, NOW - timedelta(days=1)), _loan(2, 4, NOW - timedelta(days=5))]
    repo.exists.return_value = False
    assert NotificationService(repo).generate_overdue_alerts() == 2


def test_emails_sent_and_marked_only_when_delivered():
    repo = MagicMock()
    repo.pending_emails.return_value = [
        {"notification_id": 1, "email": "a@x.vn", "title": "T1", "message": "M1"},
        {"notification_id": 2, "email": "bad@x.vn", "title": "T2", "message": "M2"},
    ]
    sender = MagicMock(enabled=True)
    sender.send.side_effect = [None, OSError("mailbox unavailable")]
    result = NotificationService(repo, sender).dispatch_emails()
    assert result["emails_sent"] == 1 and len(result["email_errors"]) == 1
    repo.mark_email_sent.assert_called_once_with([1])


def test_no_emails_when_smtp_disabled():
    repo = MagicMock()
    result = NotificationService(repo, None).dispatch_emails()
    assert result["emails_sent"] == 0
    repo.pending_emails.assert_not_called()


def test_run_all_expires_holds():
    repo = MagicMock()
    repo.loans_due_within.return_value = []
    repo.overdue_loans.return_value = []
    summary = NotificationService(repo, None, expire_holds=lambda: 3).run_all()
    assert summary["holds_expired"] == 3 and summary["email_enabled"] is False


# ---------------- FR-15: reports ----------------
def _report_service():
    repo = MagicMock()
    repo.daily_counts.side_effect = lambda col, f, t: (
        [{"day": date(2026, 11, 2), "total": 3}, {"day": date(2026, 12, 1), "total": 1}] if col == "borrow_date"
        else [{"day": date(2026, 11, 3), "total": 2}])
    return ReportService(repo)


def test_daily_stats_include_empty_days():
    rows = _report_service().circulation_stats(date(2026, 11, 1), date(2026, 11, 4), "day")
    assert [r["label"] for r in rows] == ["01/11/2026", "02/11/2026", "03/11/2026", "04/11/2026"]
    assert [(r["borrowed"], r["returned"]) for r in rows] == [(0, 0), (3, 0), (0, 2), (0, 0)]


def test_monthly_stats_are_grouped():
    rows = _report_service().circulation_stats(date(2026, 11, 1), date(2026, 12, 31), "month")
    assert [(r["label"], r["borrowed"], r["returned"]) for r in rows] == [("11/2026", 3, 2), ("12/2026", 1, 0)]


@pytest.mark.parametrize("start,end,gran,msg", [
    (date(2026, 12, 1), date(2026, 11, 1), "day", "on or before"),
    (date(2026, 11, 1), date(2026, 11, 2), "week", "Granularity"),
])
def test_invalid_report_parameters(start, end, gran, msg):
    with pytest.raises(ValueError, match=msg):
        _report_service().circulation_stats(start, end, gran)


@pytest.mark.parametrize("email,ok", [
    ("phuphung206@gmail.com", True), ("sofia@example.com", False), ("phu.admin@lms.example.com", False),
    ("a@school.test", False), ("x@host.invalid", False), ("not-an-email", False), ("a@library.vn", True),
])
def test_reserved_test_domains_are_never_emailed(email, ok):
    from src.services.notification_service import is_deliverable
    assert is_deliverable(email) is ok


def test_email_sender_skips_reserved_domains(monkeypatch):
    import smtplib
    from src.services.notification_service import EmailSender
    monkeypatch.setattr(smtplib, "SMTP", MagicMock(side_effect=AssertionError("must not connect")))
    settings = MagicMock(host="smtp.gmail.com", port=587, use_tls=True, username="u", password="p", sender="s")
    EmailSender(settings).send("sofia@example.com", "subject", "body")  # no SMTP connection


def _smtp_settings(port=587):
    return MagicMock(host="smtp.gmail.com", port=port, use_tls=True, username="me@gmail.com",
                     password="abcd efgh ijkl mnop", sender="Library <me@gmail.com>", enabled=True)


def test_falls_back_to_port_465_when_587_is_cut_off(monkeypatch):
    import smtplib
    from src.services.notification_service import EmailSender
    plain = MagicMock(side_effect=smtplib.SMTPServerDisconnected("Connection unexpectedly closed"))
    ssl_conn = MagicMock()
    monkeypatch.setattr(smtplib, "SMTP", plain)
    monkeypatch.setattr(smtplib, "SMTP_SSL", MagicMock(return_value=ssl_conn))
    EmailSender(_smtp_settings()).send("phuphung206@gmail.com", "s", "b")
    smtp = ssl_conn
    smtp.login.assert_called_once_with("me@gmail.com", "abcdefghijklmnop")  # spaces removed for Gmail
    smtp.send_message.assert_called_once()


def test_clear_message_when_both_ports_fail(monkeypatch):
    import smtplib
    from src.services.notification_service import EmailError, EmailSender
    monkeypatch.setattr(smtplib, "SMTP", MagicMock(side_effect=smtplib.SMTPServerDisconnected("closed")))
    monkeypatch.setattr(smtplib, "SMTP_SSL", MagicMock(side_effect=smtplib.SMTPServerDisconnected("closed")))
    with pytest.raises(EmailError, match="antivirus"):
        EmailSender(_smtp_settings()).send("phuphung206@gmail.com", "s", "b")


def test_wrong_password_is_not_retried_and_explained(monkeypatch):
    import smtplib
    from src.services.notification_service import EmailError, EmailSender
    conn = MagicMock()
    conn.login.side_effect = smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")
    monkeypatch.setattr(smtplib, "SMTP", MagicMock(return_value=conn))
    ssl_mock = MagicMock()
    monkeypatch.setattr(smtplib, "SMTP_SSL", ssl_mock)
    with pytest.raises(EmailError, match="App Password"):
        EmailSender(_smtp_settings()).send("phuphung206@gmail.com", "s", "b")
    ssl_mock.assert_not_called()


def test_no_duplicate_when_only_quit_fails(monkeypatch):
    import smtplib
    from src.services.notification_service import EmailSender
    conn = MagicMock()
    conn.__exit__.side_effect = smtplib.SMTPServerDisconnected("closed during QUIT")
    monkeypatch.setattr(smtplib, "SMTP", MagicMock(return_value=conn))
    ssl_mock = MagicMock()
    monkeypatch.setattr(smtplib, "SMTP_SSL", ssl_mock)
    EmailSender(_smtp_settings()).send("phuphung206@gmail.com", "s", "b")
    conn.send_message.assert_called_once()
    ssl_mock.assert_not_called()


def test_disconnect_during_login_is_reported_as_wrong_password(monkeypatch):
    import smtplib
    from src.services.notification_service import EmailError, EmailSender
    conn = MagicMock()
    conn.login.side_effect = smtplib.SMTPServerDisconnected("Connection unexpectedly closed")
    monkeypatch.setattr(smtplib, "SMTP", MagicMock(return_value=conn))
    ssl_mock = MagicMock()
    monkeypatch.setattr(smtplib, "SMTP_SSL", ssl_mock)
    with pytest.raises(EmailError, match="App Password"):
        EmailSender(_smtp_settings()).send("phuphung206@gmail.com", "s", "b")
    ssl_mock.assert_not_called()  # a wrong password is not a port problem: no retry on 465


def test_email_texts_follow_fr14_wording():
    from src.utils import email_templates as t
    loan = {"loan_id": 11, "title": "Dune", "full_name": "Phung Gia Phu", "barcode": "M-1",
            "card_number": "MEM-2026-007", "borrow_date": datetime(2026, 11, 18), "due_date": datetime(2026, 12, 2, 9, 0),
            "renewal_count": 0}
    title, body = t.due_reminder(loan, 2, 5000, 2)
    assert title.startswith("Due Reminder:") and "due in 2 day(s)" in body and "5,000 VND per overdue day" in body
    title, body = t.overdue_alert(loan, 3, 5000)
    assert title.startswith("Overdue Alert:") and "Overdue Days x 5,000 VND" in body and "15,000 VND" in body
    title, body = t.reservation_ready("Phu", "MEM-2026-007", "Dune", "M-1", datetime(2026, 12, 2, 9, 0), 48)
    assert title.startswith("Reservation Ready for Pickup:") and "48 hours" in body and "EXPIRED" in body
    assert t.subject(title).startswith("[LMS] ")


def test_overdue_alert_uses_configured_fine_rate():
    repo = MagicMock()
    repo.overdue_loans.return_value = [{"loan_id": 2, "member_id": 4, "title": "Dune", "full_name": "Alex",
                                        "due_date": datetime.now() - timedelta(days=4)}]
    repo.exists.return_value = False
    NotificationService(repo, config=lambda key, default: 10000 if key == "FINE_PER_DAY_VND" else default) \
        .generate_overdue_alerts()
    message = repo.create.call_args[0][3]
    assert "10,000 VND" in message and "40,000 VND" in message
