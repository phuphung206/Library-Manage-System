"""Business logic for circulation (UC-08 .. UC-11).

All business thresholds are read dynamically from system_configs (FR-16, NFR-04).
This service contains no SQL; every query lives in CirculationRepository.
"""
from datetime import date, datetime, timedelta
from typing import Callable, List, Optional, Union

from src.repositories.circulation_repo import CirculationRepository

RETURN_CONDITIONS = ("GOOD", "DAMAGED", "LOST")


class CirculationService:
    def __init__(self, repo: Optional[CirculationRepository] = None):
        self.repo = repo or CirculationRepository()
        # Optional callback fired after notifications were written (used to send e-mails right away)
        self.after_notifications_created: Optional[Callable[[], object]] = None

    def _notify(self):
        if self.after_notifications_created:
            try:
                self.after_notifications_created()
            except Exception as exc:  # e-mail problems must never break circulation
                print("Notification dispatch failed:", exc)

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------
    def _cfg(self, key: str, default: int) -> int:
        return self.repo.get_config_value(key, default)

    # ------------------------------------------------------------------
    # Member eligibility (shared by borrow / reserve / renew)
    # ------------------------------------------------------------------
    def resolve_member(self, member_ref: Union[int, str]) -> dict:
        """Accept a user_id (int) or a card_number (str) and return the member record."""
        if isinstance(member_ref, int) or (isinstance(member_ref, str) and member_ref.strip().isdigit()):
            member = self.repo.get_member(int(member_ref))
        else:
            member = self.repo.find_member_by_card(str(member_ref))
        if not member:
            raise ValueError("No member found with this card number / ID.")
        return member

    def _assert_member_eligible(self, member: dict, action: str) -> None:
        if member.get("role") != "MEMBER":
            raise ValueError("This account is not a member account.")
        if member.get("status") != "ACTIVE":
            raise ValueError(f"Library card is not valid (status: {member.get('status')}).")
        expiry = member.get("membership_expiry_date")
        if expiry is not None:
            if isinstance(expiry, datetime):
                expiry = expiry.date()
            if expiry < date.today():
                raise ValueError(f"Library card expired on {expiry:%d/%m/%Y}. Please renew the card.")
        unpaid = self.repo.get_unpaid_fines_total(member["user_id"])
        if unpaid > 0:
            raise ValueError(
                f"Member has {unpaid:,.0f} VND in unpaid fines. Please pay them before {action}."
            )

    def get_member_eligibility(self, member_ref: Union[int, str]) -> dict:
        """Data for the 'Active Loans X/5, Unpaid Fines' badge at the check-out desk (SCR-03)."""
        member = self.resolve_member(member_ref)
        max_books = self._cfg("MAX_BORROW_BOOKS", 5)
        active = self.repo.count_active_loans(member["user_id"])
        unpaid = self.repo.get_unpaid_fines_total(member["user_id"])
        try:
            self._assert_member_eligible(member, "borrowing")
            eligible, reason = active < max_books, ("" if active < max_books else "Borrowing limit reached.")
        except ValueError as exc:
            eligible, reason = False, str(exc)
        return {
            **member,
            "active_loans": active,
            "max_books": max_books,
            "unpaid_fines": unpaid,
            "eligible": eligible,
            "reason": reason,
        }

    # ------------------------------------------------------------------
    # UC-08: Check-out
    # ------------------------------------------------------------------
    def checkout_books(self, member_ref: Union[int, str], librarian_id: int, barcodes: List[str]) -> dict:
        barcodes = [b.strip() for b in (barcodes or []) if b and b.strip()]
        if not barcodes:
            raise ValueError("Please scan at least one copy barcode.")
        if len(set(barcodes)) != len(barcodes):
            raise ValueError("The same barcode was scanned twice.")
        if not librarian_id:
            raise ValueError("The librarian performing the check-out is unknown.")

        max_books = self._cfg("MAX_BORROW_BOOKS", 5)
        borrow_days = self._cfg("MAX_BORROW_DAYS", 14)

        member = self.resolve_member(member_ref)
        self._assert_member_eligible(member, "borrowing")
        member_id = member["user_id"]

        current = self.repo.count_active_loans(member_id)
        if current + len(barcodes) > max_books:
            raise ValueError(
                f"Borrowing limit exceeded (max {max_books} books). "
                f"Currently borrowed: {current}, requested: {len(barcodes)}."
            )

        copy_ids = []
        for bc in barcodes:
            copy = self.repo.get_copy_by_barcode(bc)
            if not copy:
                raise ValueError(f"Barcode {bc} does not exist in the inventory.")
            if copy.get("is_deleted"):
                raise ValueError(f"The title of copy {bc} has been removed from the catalog.")
            status = copy["status"]
            if status == "RESERVED":
                if not self.repo.get_ready_reservation_for_copy(copy["copy_id"], member_id):
                    raise ValueError(f"Copy {bc} is on hold for another member.")
            elif status != "AVAILABLE":
                raise ValueError(f"Copy {bc} is not available for check-out (status: {status}).")
            copy_ids.append(copy["copy_id"])

        loan_ids, due_date = self.repo.execute_checkout(member_id, librarian_id, copy_ids, borrow_days)
        return {
            "loan_ids": loan_ids,
            "member_id": member_id,
            "member_name": member.get("full_name"),
            "due_date": due_date,
            "count": len(loan_ids),
        }

    # ------------------------------------------------------------------
    # UC-09: Check-in
    # ------------------------------------------------------------------
    def checkin_book(self, barcode: str, return_condition: str = "GOOD", librarian_id: Optional[int] = None) -> dict:
        if not barcode or not barcode.strip():
            raise ValueError("Please scan the copy barcode.")
        if return_condition not in RETURN_CONDITIONS:
            raise ValueError("Return condition must be GOOD, DAMAGED or LOST.")

        result = self.repo.execute_checkin(
            barcode=barcode.strip(),
            return_condition=return_condition,
            librarian_id=librarian_id,
            fine_per_day=self._cfg("FINE_PER_DAY_VND", 5000),
            hold_hours=self._cfg("RESERVATION_HOLD_HOURS", 48),
            damage_percent=self._cfg("DAMAGE_FINE_PERCENT", 50),
        )
        if result.get("reserved_for_member"):
            self._notify()
        return result

    # ------------------------------------------------------------------
    # UC-10: Renew
    # ------------------------------------------------------------------
    def renew_loan(self, loan_id: int, requester_member_id: Optional[int] = None) -> dict:
        """Renew one loan.

        requester_member_id: pass it when the member renews their own loan (ownership check);
        leave it None when a librarian renews on the member's behalf.
        """
        borrow_days = self._cfg("MAX_BORROW_DAYS", 14)
        max_renewals = self._cfg("MAX_RENEWAL_TIMES", 2)

        loan = self.repo.get_loan(loan_id)
        if not loan:
            raise ValueError("Loan not found.")
        if requester_member_id is not None and loan["member_id"] != requester_member_id:
            raise PermissionError("You can only renew your own loans.")
        if loan["return_date"] is not None:
            raise ValueError("This book has already been returned.")
        if datetime.now() > loan["due_date"]:
            raise ValueError("The loan is overdue and cannot be renewed. Please return the book.")
        if loan["renewal_count"] >= max_renewals:
            raise ValueError(f"Maximum number of renewals reached ({max_renewals}).")
        if self.repo.get_unpaid_fines_total(loan["member_id"]) > 0:
            raise ValueError("Loans cannot be renewed while there are unpaid fines.")
        if self.repo.count_waiting_reservations(loan["book_id"], exclude_member_id=loan["member_id"]) > 0:
            raise ValueError("Another member has reserved this title, so the loan cannot be renewed.")

        new_due = loan["due_date"] + timedelta(days=borrow_days)
        self.repo.execute_renew(loan_id, new_due)
        return {
            "loan_id": loan_id,
            "new_due_date": new_due,
            "renewal_count": loan["renewal_count"] + 1,
            "max_renewals": max_renewals,
        }

    # ------------------------------------------------------------------
    # UC-11: FIFO reservations
    # ------------------------------------------------------------------
    def reserve_book(self, member_ref: Union[int, str], isbn: str) -> dict:
        if not isbn or not isbn.strip():
            raise ValueError("Please enter the ISBN of the title.")
        member = self.resolve_member(member_ref)
        self._assert_member_eligible(member, "reserving books")
        member_id = member["user_id"]

        book = self.repo.get_book_by_isbn(isbn)
        if not book or book.get("is_deleted"):
            raise ValueError(f"No title found with ISBN {isbn}.")
        book_id = book["book_id"]

        if self.repo.count_copies(book_id) == 0:
            raise ValueError("This title has no physical copies yet.")
        if self.repo.count_copies(book_id, "AVAILABLE") > 0:
            raise ValueError("A copy is still available on the shelf, so it can be borrowed directly.")
        if self.repo.has_open_reservation(book_id, member_id):
            raise ValueError("You already have an open reservation for this title.")
        if self.repo.is_borrowing_title(book_id, member_id):
            raise ValueError("You are currently borrowing a copy of this title.")

        created = self.repo.create_reservation(book_id, member_id)
        position = self.repo.get_queue_position(created["reservation_id"])
        return {
            "reservation_id": created["reservation_id"],
            "status": "WAITING",
            "reservation_date": created["reservation_date"],
            "queue_position": position,
            "title": book.get("title"),
        }

    def cancel_reservation(self, reservation_id: int, requester_member_id: Optional[int] = None) -> dict:
        res = self.repo.get_reservation(reservation_id)
        if not res:
            raise ValueError("Reservation not found.")
        if requester_member_id is not None and res["member_id"] != requester_member_id:
            raise PermissionError("You can only cancel your own reservations.")
        if res["status"] not in ("WAITING", "READY_FOR_PICKUP"):
            raise ValueError(f"The reservation is already {res['status']} and cannot be cancelled.")
        result = self.repo.cancel_reservation(reservation_id, self._cfg("RESERVATION_HOLD_HOURS", 48))
        if result.get("next_member_id"):
            self._notify()
        return result

    def expire_holds(self) -> int:
        """Scheduled job: holds not collected within 48h become EXPIRED and pass to the next member."""
        expired = self.repo.expire_overdue_holds(self._cfg("RESERVATION_HOLD_HOURS", 48))
        if expired:
            self._notify()
        return expired

    # ------------------------------------------------------------------
    # Read models for the views
    # ------------------------------------------------------------------
    def list_active_loans(self, limit: int = 50, member_id: Optional[int] = None) -> List[dict]:
        return self.repo.list_active_loans(limit, member_id)

    def list_open_reservations(self, limit: int = 50) -> List[dict]:
        return self.repo.list_open_reservations(limit)

    def get_member_overview(self, member_id: int) -> dict:
        """Data for the member profile page (SCR-05, FR-03)."""
        loans = self.repo.list_active_loans(limit=100, member_id=member_id)
        max_renewals = self._cfg("MAX_RENEWAL_TIMES", 2)
        for loan in loans:
            loan["can_renew"] = loan["status"] != "OVERDUE" and loan["renewal_count"] < max_renewals
        fines = self.repo.list_member_fines(member_id)
        return {
            "loans": loans,
            "max_books": self._cfg("MAX_BORROW_BOOKS", 5),
            "max_renewals": max_renewals,
            "reservations": self.repo.list_member_reservations(member_id),
            "history": self.repo.list_loan_history(member_id),
            "fines": fines,
            "unpaid_total": float(sum(f["amount"] for f in fines if f["status"] == "UNPAID")),
        }

    def get_dashboard_stats(self) -> dict:
        return self.repo.get_dashboard_stats()

    def list_recent_activity(self, limit: int = 5) -> List[dict]:
        return self.repo.list_recent_activity(limit)
