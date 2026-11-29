"""Domain entities that complement user.py and book.py (see the class diagram, section 5.2).

These dataclasses mirror the tables in Database/schema.sql.
"""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Optional


@dataclass
class Category:
    """categories"""
    category_id: Optional[int]
    category_name: str
    description: Optional[str] = None


@dataclass
class Publisher:
    """publishers"""
    publisher_id: Optional[int]
    publisher_name: str
    address: Optional[str] = None
    contact_email: Optional[str] = None


@dataclass
class Author:
    """authors"""
    author_id: Optional[int]
    author_name: str
    biography: Optional[str] = None


@dataclass
class LoanTransaction:
    """loan_transactions — one row per borrowed physical copy."""
    loan_id: Optional[int]
    copy_id: int
    member_id: int
    borrow_date: datetime
    due_date: datetime
    checkout_librarian_id: Optional[int] = None
    checkin_librarian_id: Optional[int] = None
    return_date: Optional[datetime] = None
    renewal_count: int = 0
    return_condition: Optional[str] = None  # GOOD, DAMAGED, LOST
    status: str = "BORROWED"                # BORROWED, RETURNED, OVERDUE


@dataclass
class Reservation:
    """reservations — FIFO hold queue per book title."""
    reservation_id: Optional[int]
    book_id: int
    member_id: int
    reservation_date: datetime
    assigned_copy_id: Optional[int] = None
    hold_until: Optional[datetime] = None
    status: str = "WAITING"  # WAITING, READY_FOR_PICKUP, FULFILLED, CANCELLED, EXPIRED


@dataclass
class Fine:
    """fines"""
    fine_id: Optional[int]
    loan_id: int
    member_id: int
    fine_type: str            # OVERDUE, DAMAGED, LOST
    amount: Decimal
    overdue_days: int = 0
    status: str = "UNPAID"    # UNPAID, PAID
    created_at: Optional[datetime] = None


@dataclass
class FinePayment:
    """fine_payments — one receipt line per paid fine."""
    payment_id: Optional[int]
    fine_id: int
    payment_method: str       # CASH, ONLINE
    amount_paid: Decimal
    receipt_code: str
    librarian_id: Optional[int] = None
    payment_date: Optional[datetime] = None


@dataclass
class Notification:
    """notifications — in-app inbox and e-mail outbox."""
    notification_id: Optional[int]
    user_id: int
    notification_type: str    # DUE_REMINDER, OVERDUE_ALERT, RESERVATION_READY
    title: str
    message: str
    is_read: bool = False
    email_sent: bool = False
    sent_at: Optional[datetime] = None


@dataclass
class SystemConfig:
    """system_configs — business thresholds editable by admins (FR-16)."""
    config_key: str
    config_value: str
    description: Optional[str] = None
    updated_by: Optional[int] = None
    updated_at: Optional[datetime] = None
