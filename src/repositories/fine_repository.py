"""Data access for fines & payments (UC-13), configuration (FR-16) and simple reports."""
from datetime import datetime
from decimal import Decimal
from typing import List, Optional


def _rows_to_dicts(cursor, rows) -> List[dict]:
    cols = [c[0] for c in cursor.description]
    return [dict(zip(cols, r)) for r in rows]


class FineRepository:
    def __init__(self, connection):
        self.conn = connection

    # ================= 1. SYSTEM CONFIGURATION =================
    def get_all_configs(self):
        cursor = self.conn.cursor()
        cursor.execute("SELECT config_key, config_value, description FROM system_configs ORDER BY config_key")
        return cursor.fetchall()

    def update_config(self, key, new_value, admin_id) -> bool:
        cursor = self.conn.cursor()
        try:
            cursor.execute(
                """
                UPDATE system_configs
                SET config_value = ?, updated_by = ?, updated_at = SYSDATETIME()
                WHERE config_key = ?
                """,
                (str(new_value), admin_id, key),
            )
            updated = cursor.rowcount > 0
            self.conn.commit()
            return updated
        except Exception:
            self.conn.rollback()
            raise

    def get_config_value(self, key):
        cursor = self.conn.cursor()
        cursor.execute("SELECT config_value FROM system_configs WHERE config_key = ?", (key,))
        row = cursor.fetchone()
        return float(row[0]) if row else 0.0

    # ================= 2. FINES =================
    def find_member(self, card_or_email: str) -> Optional[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT user_id, card_number, full_name, email, role, status
            FROM users WHERE card_number = ? OR email = ?
            """,
            (card_or_email.strip(), card_or_email.strip()),
        )
        row = cursor.fetchone()
        return _rows_to_dicts(cursor, [row])[0] if row else None

    def get_unpaid_fines(self, member_id) -> List[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            """
            SELECT f.fine_id, f.loan_id, bt.title, bc.barcode, f.fine_type, f.overdue_days,
                   f.amount, f.created_at
            FROM fines f
            JOIN loan_transactions lt ON f.loan_id = lt.loan_id
            JOIN book_copies bc ON lt.copy_id = bc.copy_id
            JOIN book_titles bt ON bc.book_id = bt.book_id
            WHERE f.member_id = ? AND f.status = 'UNPAID'
            ORDER BY f.created_at ASC, f.fine_id ASC
            """,
            (member_id,),
        )
        return _rows_to_dicts(cursor, cursor.fetchall())

    def pay_fines(self, fine_ids: List[int], member_id: int, librarian_id: Optional[int],
                  payment_method: str, receipt_code: str) -> dict:
        """ACID: lock the fines, check they are UNPAID and belong to the member, write receipts, mark PAID.

        Each fine gets one fine_payments row with its own receipt code <receipt_code>-<n>.
        """
        cursor = self.conn.cursor()
        try:
            items = []
            for idx, fine_id in enumerate(fine_ids, start=1):
                cursor.execute(
                    """
                    SELECT fine_id, member_id, amount, status, fine_type
                    FROM fines WITH (UPDLOCK, ROWLOCK)
                    WHERE fine_id = ?
                    """,
                    (fine_id,),
                )
                row = cursor.fetchone()
                if not row:
                    raise ValueError(f"Fine #{fine_id} not found.")
                _, owner, amount, status, fine_type = row
                if owner != member_id:
                    raise ValueError(f"Fine #{fine_id} does not belong to this member.")
                if status != "UNPAID":
                    raise ValueError(f"Fine #{fine_id} has already been paid.")
                line_code = f"{receipt_code}-{idx}"
                cursor.execute(
                    """
                    INSERT INTO fine_payments (fine_id, librarian_id, payment_method, amount_paid, receipt_code, payment_date)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (fine_id, librarian_id, payment_method, amount, line_code, datetime.now()),
                )
                cursor.execute("UPDATE fines SET status = 'PAID' WHERE fine_id = ?", (fine_id,))
                items.append({"fine_id": fine_id, "fine_type": fine_type,
                              "amount": Decimal(str(amount)), "line_code": line_code})
            self.conn.commit()
            return {"receipt_code": receipt_code, "items": items,
                    "total": sum((i["amount"] for i in items), Decimal(0))}
        except Exception:
            self.conn.rollback()
            raise

    def process_fine_payment(self, fine_id, librarian_id, payment_method, amount, receipt_code):
        """Backwards-compatible API: pay a single fine."""
        cursor = self.conn.cursor()
        cursor.execute("SELECT member_id FROM fines WHERE fine_id = ?", (fine_id,))
        row = cursor.fetchone()
        if not row:
            return False, "Fine not found."
        try:
            self.pay_fines([fine_id], row[0], librarian_id, payment_method, receipt_code)
            return True, "Payment successful."
        except Exception as e:
            return False, f"Transaction failed: {e}"

    def list_recent_payments(self, limit: int = 30) -> List[dict]:
        cursor = self.conn.cursor()
        cursor.execute(
            f"""
            SELECT TOP {int(limit)} fp.receipt_code, fp.payment_date, fp.payment_method, fp.amount_paid,
                   u.card_number, u.full_name, f.fine_type, lib.full_name AS librarian_name
            FROM fine_payments fp
            JOIN fines f ON fp.fine_id = f.fine_id
            JOIN users u ON f.member_id = u.user_id
            LEFT JOIN users lib ON fp.librarian_id = lib.user_id
            ORDER BY fp.payment_date DESC, fp.payment_id DESC
            """
        )
        return _rows_to_dicts(cursor, cursor.fetchall())

    # ================= 3. REPORTS =================
    def get_top_borrowed_books(self, limit: int = 10):
        """Most borrowed titles (counts rows in loan_transactions)."""
        cursor = self.conn.cursor()
        cursor.execute(f"""
            SELECT TOP {int(limit)} bt.title, COUNT(lt.loan_id) AS borrow_count
            FROM loan_transactions lt
            JOIN book_copies bc ON lt.copy_id = bc.copy_id
            JOIN book_titles bt ON bc.book_id = bt.book_id
            GROUP BY bt.book_id, bt.title
            ORDER BY borrow_count DESC, bt.title ASC
        """)
        return cursor.fetchall()

    def get_overdue_readers_report(self):
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT u.card_number, u.full_name, COUNT(f.fine_id) AS total_unpaid_fines, SUM(f.amount) AS total_debt
            FROM fines f
            JOIN users u ON f.member_id = u.user_id
            WHERE f.status = 'UNPAID'
            GROUP BY u.card_number, u.full_name
            ORDER BY total_debt DESC
        """)
        return cursor.fetchall()
