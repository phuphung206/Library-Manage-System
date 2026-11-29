"""Data access for notifications (FR-14): in-app inbox + e-mail outbox."""
from datetime import datetime, timedelta
from typing import List


def _rows_to_dicts(cursor, rows) -> List[dict]:
    cols = [c[0] for c in cursor.description]
    return [dict(zip(cols, r)) for r in rows]


class NotificationRepository:
    def __init__(self, connection):
        self.conn = connection

    # ---------------- creating notifications ----------------
    def exists(self, user_id: int, notification_type: str, title: str) -> bool:
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT 1 FROM notifications WHERE user_id = ? AND notification_type = ? AND title = ?",
            (user_id, notification_type, title),
        )
        return cursor.fetchone() is not None

    def create(self, user_id: int, notification_type: str, title: str, message: str) -> None:
        cursor = self.conn.cursor()
        try:
            cursor.execute(
                """
                INSERT INTO notifications (user_id, notification_type, title, message, sent_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, notification_type, title, message, datetime.now()),
            )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def loans_due_within(self, days: int) -> List[dict]:
        """Active, not yet overdue loans whose due date is within the next `days` days."""
        now = datetime.now()
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT lt.loan_id, lt.member_id, lt.borrow_date, lt.due_date, lt.renewal_count,
                   bt.title, bc.barcode, u.full_name, u.card_number
            FROM loan_transactions lt
            JOIN book_copies bc ON lt.copy_id = bc.copy_id
            JOIN book_titles bt ON bc.book_id = bt.book_id
            JOIN users u ON lt.member_id = u.user_id
            WHERE lt.return_date IS NULL AND lt.due_date >= ? AND lt.due_date < ?
            """,
            (now, now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=days + 1)),
        )
        return _rows_to_dicts(cursor, cursor.fetchall())

    def overdue_loans(self) -> List[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT lt.loan_id, lt.member_id, lt.borrow_date, lt.due_date, lt.renewal_count,
                   bt.title, bc.barcode, u.full_name, u.card_number
            FROM loan_transactions lt
            JOIN book_copies bc ON lt.copy_id = bc.copy_id
            JOIN book_titles bt ON bc.book_id = bt.book_id
            JOIN users u ON lt.member_id = u.user_id
            WHERE lt.return_date IS NULL AND lt.due_date < ?
            """,
            (datetime.now(),),
        )
        return _rows_to_dicts(cursor, cursor.fetchall())

    # ---------------- e-mail outbox ----------------
    def pending_emails(self, max_age_days: int = 7, limit: int = 200) -> List[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            f"""
            SELECT TOP {int(limit)} n.notification_id, n.title, n.message, u.email, u.full_name
            FROM notifications n
            JOIN users u ON n.user_id = u.user_id
            WHERE n.email_sent = 0 AND n.sent_at >= ? AND u.email IS NOT NULL
            ORDER BY n.sent_at ASC
            """,
            (datetime.now() - timedelta(days=max_age_days),),
        )
        return _rows_to_dicts(cursor, cursor.fetchall())

    def mark_email_sent(self, notification_ids: List[int]) -> None:
        if not notification_ids:
            return
        cursor = self.conn.cursor()
        try:
            for nid in notification_ids:
                cursor.execute("UPDATE notifications SET email_sent = 1 WHERE notification_id = ?", (nid,))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    # ---------------- in-app inbox ----------------
    def list_for_user(self, user_id: int, limit: int = 50) -> List[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            f"""
            SELECT TOP {int(limit)} notification_id, notification_type, title, message, is_read, sent_at
            FROM notifications WHERE user_id = ?
            ORDER BY sent_at DESC, notification_id DESC
            """,
            (user_id,),
        )
        return _rows_to_dicts(cursor, cursor.fetchall())

    def count_unread(self, user_id: int) -> int:
        cursor = self.conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0", (user_id,))
        return int(cursor.fetchone()[0])

    def mark_all_read(self, user_id: int) -> None:
        cursor = self.conn.cursor()
        try:
            cursor.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0", (user_id,))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
