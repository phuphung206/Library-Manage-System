"""Read-only analytical queries for reports (FR-15)."""
from datetime import date, datetime, timedelta
from typing import List


def _rows_to_dicts(cursor, rows) -> List[dict]:
    cols = [c[0] for c in cursor.description]
    return [dict(zip(cols, r)) for r in rows]


def _bounds(date_from: date, date_to: date):
    """[from 00:00, to+1 00:00) — inclusive date range as datetimes."""
    start = datetime.combine(date_from, datetime.min.time())
    end = datetime.combine(date_to + timedelta(days=1), datetime.min.time())
    return start, end


class ReportRepository:
    def __init__(self, connection):
        self.conn = connection

    def daily_counts(self, column: str, date_from: date, date_to: date) -> List[dict]:
        """Number of loans per day by borrow_date or return_date."""
        if column not in ("borrow_date", "return_date"):
            raise ValueError("Invalid column")
        start, end = _bounds(date_from, date_to)
        cursor = self.conn.cursor()
        cursor.execute(
            f"""
            SELECT CAST({column} AS DATE) AS day, COUNT(*) AS total
            FROM loan_transactions
            WHERE {column} >= ? AND {column} < ?
            GROUP BY CAST({column} AS DATE)
            ORDER BY day
            """,
            (start, end),
        )
        return _rows_to_dicts(cursor, cursor.fetchall())

    def summary(self, date_from: date, date_to: date) -> dict:
        start, end = _bounds(date_from, date_to)
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM loan_transactions WHERE borrow_date >= ? AND borrow_date < ?) AS borrowed,
                (SELECT COUNT(*) FROM loan_transactions WHERE return_date >= ? AND return_date < ?) AS returned,
                (SELECT COUNT(DISTINCT member_id) FROM loan_transactions WHERE borrow_date >= ? AND borrow_date < ?) AS active_readers,
                (SELECT COUNT(*) FROM users WHERE role = 'MEMBER' AND created_at >= ? AND created_at < ?) AS new_members,
                (SELECT ISNULL(SUM(amount_paid), 0) FROM fine_payments WHERE payment_date >= ? AND payment_date < ?) AS fines_collected,
                (SELECT ISNULL(SUM(amount), 0) FROM fines WHERE status = 'UNPAID') AS fines_outstanding,
                (SELECT COUNT(*) FROM loan_transactions WHERE return_date IS NULL AND due_date < ?) AS overdue_now
            """,
            (start, end, start, end, start, end, start, end, start, end, datetime.now()),
        )
        return _rows_to_dicts(cursor, [cursor.fetchone()])[0]

    def top_books(self, date_from: date, date_to: date, limit: int = 10) -> List[dict]:
        start, end = _bounds(date_from, date_to)
        cursor = self.conn.cursor()
        cursor.execute(
            f"""
            SELECT TOP {int(limit)} bt.isbn, bt.title, COUNT(lt.loan_id) AS borrow_count
            FROM loan_transactions lt
            JOIN book_copies bc ON lt.copy_id = bc.copy_id
            JOIN book_titles bt ON bc.book_id = bt.book_id
            WHERE lt.borrow_date >= ? AND lt.borrow_date < ?
            GROUP BY bt.book_id, bt.isbn, bt.title
            ORDER BY borrow_count DESC, bt.title ASC
            """,
            (start, end),
        )
        return _rows_to_dicts(cursor, cursor.fetchall())

    def overdue_loans(self) -> List[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT u.card_number, u.full_name, u.email, u.phone, bt.title, bc.barcode, lt.due_date
            FROM loan_transactions lt
            JOIN users u ON lt.member_id = u.user_id
            JOIN book_copies bc ON lt.copy_id = bc.copy_id
            JOIN book_titles bt ON bc.book_id = bt.book_id
            WHERE lt.return_date IS NULL AND lt.due_date < ?
            ORDER BY lt.due_date ASC
            """,
            (datetime.now(),),
        )
        return _rows_to_dicts(cursor, cursor.fetchall())

    def unpaid_fines_by_reader(self) -> List[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT u.card_number, u.full_name, COUNT(f.fine_id) AS fine_count, SUM(f.amount) AS total_debt
            FROM fines f
            JOIN users u ON f.member_id = u.user_id
            WHERE f.status = 'UNPAID'
            GROUP BY u.card_number, u.full_name
            ORDER BY total_debt DESC
            """
        )
        return _rows_to_dicts(cursor, cursor.fetchall())
