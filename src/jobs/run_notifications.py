"""Daily notification job (FR-14) — run from Windows Task Scheduler or cron:

    python -m src.jobs.run_notifications

Expires unclaimed 48h holds, creates due reminders / overdue alerts and sends pending e-mails.
"""
import sys

from src.config.db_connection import DatabaseConnection
from src.config.settings import load_settings
from src.repositories.circulation_repo import CirculationRepository
from src.repositories.notification_repository import NotificationRepository
from src.services.circulation_service import CirculationService
from src.services.notification_service import EmailSender, NotificationService


def build_notification_service(conn, settings=None) -> NotificationService:
    settings = settings or load_settings()
    circ_repo = CirculationRepository(conn)
    circ = CirculationService(circ_repo)
    return NotificationService(
        NotificationRepository(conn),
        EmailSender(settings.smtp) if settings.smtp.enabled else None,
        due_reminder_days=settings.notifications.due_reminder_days,
        expire_holds=circ.expire_holds,
        config=circ_repo.get_config_value,
    )


def main() -> int:
    conn = DatabaseConnection().get_connection()
    if not conn:
        print("Cannot connect to the database. Check config.ini.")
        return 1
    summary = build_notification_service(conn).run_all()
    print(f"Holds expired      : {summary['holds_expired']}")
    print(f"Due reminders      : {summary['due_reminders']}")
    print(f"Overdue alerts     : {summary['overdue_alerts']}")
    if summary["email_enabled"]:
        print(f"E-mails sent       : {summary['emails_sent']}")
        for err in summary["email_errors"]:
            print(f"  ! {err}")
    else:
        print("E-mail disabled (no [smtp] host in config.ini) — notifications are only shown in the app.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
