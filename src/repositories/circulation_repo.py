"""Data access layer for circulation (UC-08 .. UC-11).

All queries use the tables defined in Database/schema.sql:
users, book_titles, book_copies, loan_transactions, reservations,
fines, notifications, system_configs.
"""
from datetime import datetime, timedelta
from decimal import Decimal
from typing import List, Optional

from src.config.db_connection import DatabaseConnection
from src.utils import email_templates


def _rows_to_dicts(cursor, rows) -> List[dict]:
    cols = [c[0] for c in cursor.description]
    return [dict(zip(cols, r)) for r in rows]


def _row_to_dict(cursor, row) -> Optional[dict]:
    if row is None:
        return None
    cols = [c[0] for c in cursor.description]
    return dict(zip(cols, row))


class CirculationRepository:
    def __init__(self, conn=None):
        self.conn = conn or DatabaseConnection().get_connection()

    # ------------------------------------------------------------------
    # Dynamic configuration (FR-16)
    # ------------------------------------------------------------------
    def get_config_value(self, key: str, default_val: int) -> int:
        cursor = self.conn.cursor()
        cursor.execute("SELECT config_value FROM system_configs WHERE config_key = ?", (key,))
        row = cursor.fetchone()
        if not row:
            return default_val
        try:
            return int(float(row[0]))
        except (TypeError, ValueError):
            return default_val

    # ------------------------------------------------------------------
    # Members
    # ------------------------------------------------------------------
    _MEMBER_COLS = """
        user_id, card_number, full_name, email, role, status, membership_expiry_date
    """

    def get_member(self, member_id: int) -> Optional[dict]:
        cursor = self.conn.cursor()
        cursor.execute(f"SELECT {self._MEMBER_COLS} FROM users WHERE user_id = ?", (member_id,))
        return _row_to_dict(cursor, cursor.fetchone())

    def find_member_by_card(self, card_number: str) -> Optional[dict]:
        cursor = self.conn.cursor()
        cursor.execute(f"SELECT {self._MEMBER_COLS} FROM users WHERE card_number = ?", (card_number.strip(),))
        return _row_to_dict(cursor, cursor.fetchone())

    def count_active_loans(self, member_id: int) -> int:
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT COUNT(*) FROM loan_transactions WHERE member_id = ? AND return_date IS NULL",
            (member_id,),
        )
        return int(cursor.fetchone()[0])

    def get_unpaid_fines_total(self, member_id: int) -> float:
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT ISNULL(SUM(amount), 0) FROM fines WHERE member_id = ? AND status = 'UNPAID'",
            (member_id,),
        )
        return float(cursor.fetchone()[0])

    # ------------------------------------------------------------------
    # Titles & copies
    # ------------------------------------------------------------------
    def get_copy_by_barcode(self, barcode: str) -> Optional[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT bc.copy_id, bc.book_id, bc.barcode, bc.status,
                   bt.title, bt.isbn, bt.cover_price, bt.is_deleted
            FROM book_copies bc
            JOIN book_titles bt ON bc.book_id = bt.book_id
            WHERE bc.barcode = ?
            """,
            (barcode.strip(),),
        )
        return _row_to_dict(cursor, cursor.fetchone())

    def get_book_by_isbn(self, isbn: str) -> Optional[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT book_id, isbn, title, is_deleted FROM book_titles WHERE isbn = ?",
            (isbn.strip(),),
        )
        return _row_to_dict(cursor, cursor.fetchone())

    def count_copies(self, book_id: int, status: Optional[str] = None) -> int:
        cursor = self.conn.cursor()
        if status:
            cursor.execute(
                "SELECT COUNT(*) FROM book_copies WHERE book_id = ? AND status = ?",
                (book_id, status),
            )
        else:
            cursor.execute("SELECT COUNT(*) FROM book_copies WHERE book_id = ?", (book_id,))
        return int(cursor.fetchone()[0])

    # ------------------------------------------------------------------
    # Reservations
    # ------------------------------------------------------------------
    def get_ready_reservation_for_copy(self, copy_id: int, member_id: int) -> Optional[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT reservation_id, hold_until
            FROM reservations
            WHERE assigned_copy_id = ? AND member_id = ? AND status = 'READY_FOR_PICKUP'
            """,
            (copy_id, member_id),
        )
        return _row_to_dict(cursor, cursor.fetchone())

    def count_waiting_reservations(self, book_id: int, exclude_member_id: Optional[int] = None) -> int:
        cursor = self.conn.cursor()
        if exclude_member_id:
            cursor.execute(
                "SELECT COUNT(*) FROM reservations WHERE book_id = ? AND status = 'WAITING' AND member_id <> ?",
                (book_id, exclude_member_id),
            )
        else:
            cursor.execute(
                "SELECT COUNT(*) FROM reservations WHERE book_id = ? AND status = 'WAITING'",
                (book_id,),
            )
        return int(cursor.fetchone()[0])

    def has_open_reservation(self, book_id: int, member_id: int) -> bool:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT 1 FROM reservations
            WHERE book_id = ? AND member_id = ? AND status IN ('WAITING', 'READY_FOR_PICKUP')
            """,
            (book_id, member_id),
        )
        return cursor.fetchone() is not None

    def is_borrowing_title(self, book_id: int, member_id: int) -> bool:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT 1 FROM loan_transactions lt
            JOIN book_copies bc ON lt.copy_id = bc.copy_id
            WHERE bc.book_id = ? AND lt.member_id = ? AND lt.return_date IS NULL
            """,
            (book_id, member_id),
        )
        return cursor.fetchone() is not None

    def create_reservation(self, book_id: int, member_id: int) -> dict:
        cursor = self.conn.cursor()
        try:
            now = datetime.now()
            cursor.execute(
                """
                INSERT INTO reservations (book_id, member_id, reservation_date, status)
                OUTPUT INSERTED.reservation_id
                VALUES (?, ?, ?, 'WAITING')
                """,
                (book_id, member_id, now),
            )
            res_id = int(cursor.fetchone()[0])
            self.conn.commit()
            return {"reservation_id": res_id, "reservation_date": now}
        except Exception:
            self.conn.rollback()
            raise

    def get_queue_position(self, reservation_id: int) -> int:
        """Position in the FIFO queue (1 = next member to receive the book)."""
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT COUNT(*) FROM reservations r
            JOIN reservations me ON me.reservation_id = ?
            WHERE r.book_id = me.book_id AND r.status = 'WAITING'
              AND (r.reservation_date < me.reservation_date
                   OR (r.reservation_date = me.reservation_date AND r.reservation_id <= me.reservation_id))
            """,
            (reservation_id,),
        )
        return int(cursor.fetchone()[0])

    def get_reservation(self, reservation_id: int) -> Optional[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT reservation_id, book_id, member_id, assigned_copy_id, status
            FROM reservations WHERE reservation_id = ?
            """,
            (reservation_id,),
        )
        return _row_to_dict(cursor, cursor.fetchone())

    def cancel_reservation(self, reservation_id: int, hold_hours: int) -> dict:
        """Cancel a reservation. If a copy was on hold, pass it to the next member in the queue."""
        cursor = self.conn.cursor()
        try:
            res = self.get_reservation(reservation_id)
            cursor.execute(
                "UPDATE reservations SET status = 'CANCELLED' WHERE reservation_id = ?",
                (reservation_id,),
            )
            next_member = None
            if res and res["status"] == "READY_FOR_PICKUP" and res["assigned_copy_id"]:
                next_member = self._pass_copy_to_next_in_queue(
                    cursor, res["assigned_copy_id"], res["book_id"], hold_hours
                )
            self.conn.commit()
            return {"reservation_id": reservation_id, "next_member_id": next_member}
        except Exception:
            self.conn.rollback()
            raise

    def _pass_copy_to_next_in_queue(self, cursor, copy_id: int, book_id: int, hold_hours: int) -> Optional[int]:
        """Assign the copy to the earliest WAITING member (FIFO); otherwise make it AVAILABLE.

        Runs inside the caller's transaction (does not commit).
        """
        cursor.execute(
            """
            SELECT TOP 1 r.reservation_id, r.member_id, bt.title, bc.barcode, u.full_name, u.card_number
            FROM reservations r
            JOIN book_titles bt ON r.book_id = bt.book_id
            JOIN users u ON r.member_id = u.user_id
            JOIN book_copies bc ON bc.copy_id = ?
            WHERE r.book_id = ? AND r.status = 'WAITING'
            ORDER BY r.reservation_date ASC, r.reservation_id ASC
            """,
            (copy_id, book_id),
        )
        nxt = cursor.fetchone()
        if not nxt:
            cursor.execute("UPDATE book_copies SET status = 'AVAILABLE' WHERE copy_id = ?", (copy_id,))
            return None

        res_id, member_id, title, barcode, full_name, card_number = nxt[0], nxt[1], nxt[2], nxt[3], nxt[4], nxt[5]
        hold_until = datetime.now() + timedelta(hours=hold_hours)
        cursor.execute(
            """
            UPDATE reservations
            SET status = 'READY_FOR_PICKUP', assigned_copy_id = ?, hold_until = ?
            WHERE reservation_id = ?
            """,
            (copy_id, hold_until, res_id),
        )
        cursor.execute("UPDATE book_copies SET status = 'RESERVED' WHERE copy_id = ?", (copy_id,))
        notif_title, notif_message = email_templates.reservation_ready(
            full_name, card_number, title, barcode, hold_until, hold_hours)
        cursor.execute(
            """
            INSERT INTO notifications (user_id, notification_type, title, message)
            VALUES (?, 'RESERVATION_READY', ?, ?)
            """,
            (member_id, notif_title, notif_message),
        )
        return int(member_id)

    def expire_overdue_holds(self, hold_hours: int) -> int:
        """Mark holds older than 48h as EXPIRED and pass the copy to the next member."""
        cursor = self.conn.cursor()
        try:
            cursor.execute(
                """
                SELECT reservation_id, book_id, assigned_copy_id
                FROM reservations
                WHERE status = 'READY_FOR_PICKUP' AND hold_until < ?
                """,
                (datetime.now(),),
            )
            expired = cursor.fetchall()
            for res_id, book_id, copy_id in expired:
                cursor.execute(
                    "UPDATE reservations SET status = 'EXPIRED' WHERE reservation_id = ?",
                    (res_id,),
                )
                if copy_id:
                    self._pass_copy_to_next_in_queue(cursor, copy_id, book_id, hold_hours)
            self.conn.commit()
            return len(expired)
        except Exception:
            self.conn.rollback()
            raise

    # ------------------------------------------------------------------
    # UC-08: Check-out
    # ------------------------------------------------------------------
    def execute_checkout(self, member_id: int, librarian_id: int, copy_ids: List[int], borrow_days: int):
        """Create one loan_transactions row per copy inside a single ACID transaction."""
        cursor = self.conn.cursor()
        try:
            borrow_date = datetime.now()
            due_date = borrow_date + timedelta(days=borrow_days)
            loan_ids = []
            for copy_id in copy_ids:
                cursor.execute(
                    """
                    INSERT INTO loan_transactions
                        (copy_id, member_id, checkout_librarian_id, borrow_date, due_date, status)
                    OUTPUT INSERTED.loan_id
                    VALUES (?, ?, ?, ?, ?, 'BORROWED')
                    """,
                    (copy_id, member_id, librarian_id, borrow_date, due_date),
                )
                loan_ids.append(int(cursor.fetchone()[0]))
                cursor.execute("UPDATE book_copies SET status = 'BORROWED' WHERE copy_id = ?", (copy_id,))
                cursor.execute(
                    """
                    UPDATE reservations SET status = 'FULFILLED'
                    WHERE assigned_copy_id = ? AND member_id = ? AND status = 'READY_FOR_PICKUP'
                    """,
                    (copy_id, member_id),
                )
            self.conn.commit()
            return loan_ids, due_date
        except Exception:
            self.conn.rollback()
            raise

    # ------------------------------------------------------------------
    # UC-09: Check-in + fines + FIFO
    # ------------------------------------------------------------------
    def execute_checkin(
        self,
        barcode: str,
        return_condition: str,
        librarian_id: Optional[int],
        fine_per_day: int,
        hold_hours: int,
        damage_percent: int,
    ) -> dict:
        cursor = self.conn.cursor()
        try:
            return_date = datetime.now()
            cursor.execute(
                """
                SELECT TOP 1 lt.loan_id, lt.member_id, lt.due_date,
                       bc.copy_id, bc.book_id, bt.cover_price
                FROM loan_transactions lt
                JOIN book_copies bc ON lt.copy_id = bc.copy_id
                JOIN book_titles bt ON bc.book_id = bt.book_id
                WHERE bc.barcode = ? AND lt.return_date IS NULL
                ORDER BY lt.borrow_date DESC
                """,
                (barcode.strip(),),
            )
            loan = cursor.fetchone()
            if not loan:
                raise ValueError(f"No active loan matches barcode {barcode}.")

            loan_id, member_id, due_date, copy_id, book_id, cover_price = loan
            cover_price = Decimal(str(cover_price or 0))

            cursor.execute(
                """
                UPDATE loan_transactions
                SET return_date = ?, return_condition = ?, status = 'RETURNED', checkin_librarian_id = ?
                WHERE loan_id = ?
                """,
                (return_date, return_condition, librarian_id, loan_id),
            )

            fines = []
            overdue_days = max(0, (return_date.date() - due_date.date()).days)
            if overdue_days > 0:
                amount = Decimal(overdue_days * fine_per_day)
                cursor.execute(
                    """
                    INSERT INTO fines (loan_id, member_id, fine_type, overdue_days, amount, status)
                    VALUES (?, ?, 'OVERDUE', ?, ?, 'UNPAID')
                    """,
                    (loan_id, member_id, overdue_days, amount),
                )
                fines.append(("OVERDUE", amount))

            if return_condition in ("DAMAGED", "LOST"):
                if return_condition == "LOST":
                    amount = cover_price
                else:
                    amount = (cover_price * Decimal(damage_percent) / Decimal(100)).quantize(Decimal("1"))
                cursor.execute(
                    """
                    INSERT INTO fines (loan_id, member_id, fine_type, overdue_days, amount, status)
                    VALUES (?, ?, ?, 0, ?, 'UNPAID')
                    """,
                    (loan_id, member_id, return_condition, amount),
                )
                fines.append((return_condition, amount))

            reserved_for = None
            if return_condition == "GOOD":
                reserved_for = self._pass_copy_to_next_in_queue(cursor, copy_id, book_id, hold_hours)
                next_status = "RESERVED" if reserved_for else "AVAILABLE"
            else:
                next_status = return_condition
                cursor.execute("UPDATE book_copies SET status = ? WHERE copy_id = ?", (next_status, copy_id))

            self.conn.commit()
            return {
                "loan_id": loan_id,
                "member_id": member_id,
                "overdue_days": overdue_days,
                "fines": fines,
                "fine_amount": float(sum(a for _, a in fines)),
                "next_copy_status": next_status,
                "reserved_for_member": reserved_for,
            }
        except Exception:
            self.conn.rollback()
            raise

    # ------------------------------------------------------------------
    # UC-10: Renew
    # ------------------------------------------------------------------
    def get_loan(self, loan_id: int) -> Optional[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT lt.loan_id, lt.member_id, lt.copy_id, lt.borrow_date, lt.due_date,
                   lt.return_date, lt.renewal_count, lt.status, bc.book_id
            FROM loan_transactions lt
            JOIN book_copies bc ON lt.copy_id = bc.copy_id
            WHERE lt.loan_id = ?
            """,
            (loan_id,),
        )
        return _row_to_dict(cursor, cursor.fetchone())

    def execute_renew(self, loan_id: int, new_due_date: datetime) -> None:
        cursor = self.conn.cursor()
        try:
            cursor.execute(
                """
                UPDATE loan_transactions
                SET due_date = ?, renewal_count = renewal_count + 1
                WHERE loan_id = ? AND return_date IS NULL
                """,
                (new_due_date, loan_id),
            )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    # ------------------------------------------------------------------
    # Read models (circulation desk, dashboard, profile)
    # ------------------------------------------------------------------
    def list_active_loans(self, limit: int = 50, member_id: Optional[int] = None) -> List[dict]:
        cursor = self.conn.cursor()
        where = "lt.return_date IS NULL"
        params: list = []
        if member_id:
            where += " AND lt.member_id = ?"
            params.append(member_id)
        cursor.execute(
            f"""
            SELECT TOP {int(limit)} lt.loan_id, u.card_number, u.full_name, bt.title, bc.barcode,
                   lt.borrow_date, lt.due_date, lt.renewal_count, bc.book_id,
                   CASE WHEN lt.due_date < SYSDATETIME() THEN 'OVERDUE' ELSE lt.status END AS status
            FROM loan_transactions lt
            JOIN users u ON lt.member_id = u.user_id
            JOIN book_copies bc ON lt.copy_id = bc.copy_id
            JOIN book_titles bt ON bc.book_id = bt.book_id
            WHERE {where}
            ORDER BY lt.due_date ASC
            """,
            params,
        )
        return _rows_to_dicts(cursor, cursor.fetchall())

    def list_open_reservations(self, limit: int = 50) -> List[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            f"""
            SELECT TOP {int(limit)} r.reservation_id, bt.isbn, bt.title, u.card_number, u.full_name,
                   r.reservation_date, r.hold_until, r.status
            FROM reservations r
            JOIN book_titles bt ON r.book_id = bt.book_id
            JOIN users u ON r.member_id = u.user_id
            WHERE r.status IN ('WAITING', 'READY_FOR_PICKUP')
            ORDER BY r.book_id, r.reservation_date ASC, r.reservation_id ASC
            """
        )
        return _rows_to_dicts(cursor, cursor.fetchall())

    def list_member_reservations(self, member_id: int) -> List[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT r.reservation_id, bt.title, bt.isbn, r.reservation_date, r.hold_until, r.status,
                   CASE WHEN r.status = 'WAITING' THEN (
                       SELECT COUNT(*) FROM reservations q
                       WHERE q.book_id = r.book_id AND q.status = 'WAITING'
                         AND (q.reservation_date < r.reservation_date
                              OR (q.reservation_date = r.reservation_date AND q.reservation_id <= r.reservation_id))
                   ) END AS queue_position
            FROM reservations r
            JOIN book_titles bt ON r.book_id = bt.book_id
            WHERE r.member_id = ?
            ORDER BY CASE WHEN r.status IN ('WAITING', 'READY_FOR_PICKUP') THEN 0 ELSE 1 END,
                     r.reservation_date DESC
            """,
            (member_id,),
        )
        return _rows_to_dicts(cursor, cursor.fetchall())

    def list_loan_history(self, member_id: int, limit: int = 50) -> List[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            f"""
            SELECT TOP {int(limit)} lt.loan_id, bt.title, bc.barcode, lt.borrow_date, lt.due_date,
                   lt.return_date, lt.return_condition
            FROM loan_transactions lt
            JOIN book_copies bc ON lt.copy_id = bc.copy_id
            JOIN book_titles bt ON bc.book_id = bt.book_id
            WHERE lt.member_id = ? AND lt.return_date IS NOT NULL
            ORDER BY lt.return_date DESC
            """,
            (member_id,),
        )
        return _rows_to_dicts(cursor, cursor.fetchall())

    def list_member_fines(self, member_id: int) -> List[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT f.fine_id, bt.title, f.fine_type, f.overdue_days, f.amount, f.status, f.created_at
            FROM fines f
            JOIN loan_transactions lt ON f.loan_id = lt.loan_id
            JOIN book_copies bc ON lt.copy_id = bc.copy_id
            JOIN book_titles bt ON bc.book_id = bt.book_id
            WHERE f.member_id = ?
            ORDER BY CASE WHEN f.status = 'UNPAID' THEN 0 ELSE 1 END, f.created_at DESC
            """,
            (member_id,),
        )
        return _rows_to_dicts(cursor, cursor.fetchall())

    def get_dashboard_stats(self) -> dict:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM loan_transactions WHERE return_date IS NULL) AS checked_out,
                (SELECT COUNT(*) FROM loan_transactions
                  WHERE return_date IS NULL AND CAST(due_date AS DATE) <= CAST(SYSDATETIME() AS DATE)) AS due_or_overdue,
                (SELECT COUNT(*) FROM users WHERE role = 'MEMBER' AND status = 'ACTIVE') AS active_members,
                (SELECT COUNT(*) FROM reservations WHERE status IN ('WAITING', 'READY_FOR_PICKUP')) AS reservations
            """
        )
        return _row_to_dict(cursor, cursor.fetchone())

    def list_recent_activity(self, limit: int = 5) -> List[dict]:
        """Most recent check-outs / check-ins."""
        cursor = self.conn.cursor()
        cursor.execute(
            f"""
            SELECT TOP {int(limit)} lt.loan_id, u.full_name, bt.title,
                   CASE WHEN lt.return_date IS NULL THEN 'BORROWED' ELSE 'RETURNED' END AS action,
                   COALESCE(lt.return_date, lt.borrow_date) AS action_time
            FROM loan_transactions lt
            JOIN users u ON lt.member_id = u.user_id
            JOIN book_copies bc ON lt.copy_id = bc.copy_id
            JOIN book_titles bt ON bc.book_id = bt.book_id
            ORDER BY COALESCE(lt.return_date, lt.borrow_date) DESC
            """
        )
        return _rows_to_dicts(cursor, cursor.fetchall())
