"""E-mail / notification texts (FR-14, UC-07, UC-09, UC-11).

The wording follows the Requirement Specification:
  FR-14  Automated SMTP e-mails for (1) Due reminder (2 days prior), (2) Overdue alert,
         (3) Reservation ready for pickup (48h hold).
  UC-07  Reset Password: a random temporary password is generated and e-mailed.
  UC-09  Check-in: the copy is RESERVED for the first member in the FIFO queue (hold_until = +48 hours)
         and a pickup e-mail is sent.
  FR-12  Overdue fine = Overdue Days x FINE_PER_DAY_VND (default 5,000 VND).
  FR-08  Borrowing requires unpaid fines = 0 VND.

Each function returns (title, message). The title is stored in notifications.title, shown in the
in-app inbox and used as the e-mail subject (prefixed with SUBJECT_PREFIX).
"""
from datetime import datetime
from typing import Tuple

SUBJECT_PREFIX = "[LMS]"
SIGNATURE = (
    "\n\n--\n"
    "Library Management System (LMS) — Group 12\n"
    "This is an automated message. Please do not reply to this e-mail."
)


def _d(value, with_time: bool = False) -> str:
    if value is None:
        return "-"
    if isinstance(value, datetime) and with_time:
        return value.strftime("%d/%m/%Y %H:%M")
    return value.strftime("%d/%m/%Y")


def _vnd(amount) -> str:
    return f"{float(amount):,.0f} VND"


def subject(title: str) -> str:
    return f"{SUBJECT_PREFIX} {title}"


# ----------------------------------------------------------------------------------------------
# FR-14 (1) Due reminder — sent DUE_REMINDER_DAYS (2) days before the due date
# ----------------------------------------------------------------------------------------------
def due_reminder(loan: dict, days_before: int, fine_per_day: int, max_renewals: int) -> Tuple[str, str]:
    title = f"Due Reminder: \"{loan['title']}\" is due on {_d(loan['due_date'])} (Loan #{loan['loan_id']})"
    message = (
        f"Dear {loan['full_name']},\n\n"
        f"This is a reminder that the following book is due in {days_before} day(s):\n\n"
        f"  Book title   : {loan['title']}\n"
        f"  Barcode      : {loan.get('barcode', '-')}\n"
        f"  Card number  : {loan.get('card_number', '-')}\n"
        f"  Borrow date  : {_d(loan.get('borrow_date'))}\n"
        f"  Due date     : {_d(loan['due_date'], with_time=True)}\n"
        f"  Renewals used: {loan.get('renewal_count', 0)}/{max_renewals}\n\n"
        "Please return the book to the circulation desk by the due date, or renew it under My profile.\n"
        f"A loan can be renewed before its due date if it has been renewed fewer than {max_renewals} times "
        "and no other member is waiting in the reservation queue.\n\n"
        f"Overdue fine: {_vnd(fine_per_day)} per overdue day."
        + SIGNATURE
    )
    return title, message


# ----------------------------------------------------------------------------------------------
# FR-14 (2) Overdue alert — sent once when a loan passes its due date
# ----------------------------------------------------------------------------------------------
def overdue_alert(loan: dict, overdue_days: int, fine_per_day: int) -> Tuple[str, str]:
    title = f"Overdue Alert: \"{loan['title']}\" was due on {_d(loan['due_date'])} (Loan #{loan['loan_id']})"
    message = (
        f"Dear {loan['full_name']},\n\n"
        "The following book has not been returned and is now OVERDUE:\n\n"
        f"  Book title   : {loan['title']}\n"
        f"  Barcode      : {loan.get('barcode', '-')}\n"
        f"  Card number  : {loan.get('card_number', '-')}\n"
        f"  Due date     : {_d(loan['due_date'], with_time=True)}\n"
        f"  Days overdue : {overdue_days}\n\n"
        f"Overdue fine = Overdue Days x {_vnd(fine_per_day)}. "
        f"Fine so far: {_vnd(overdue_days * fine_per_day)} (it keeps increasing until the book is returned).\n\n"
        "Please return the book to the circulation desk as soon as possible. The fine is recorded when the "
        "book is checked in. While you have unpaid fines you cannot borrow, renew or reserve books; fines can be "
        "paid in cash at the desk or online under My profile."
        + SIGNATURE
    )
    return title, message


# ----------------------------------------------------------------------------------------------
# FR-14 (3) / UC-09 / UC-11 Reservation ready for pickup — 48h hold
# ----------------------------------------------------------------------------------------------
def reservation_ready(member_name: str, card_number: str, book_title: str, barcode: str,
                      hold_until: datetime, hold_hours: int) -> Tuple[str, str]:
    title = f"Reservation Ready for Pickup: \"{book_title}\""
    message = (
        f"Dear {member_name},\n\n"
        "Good news! A copy of the book you reserved has been returned and is now held for you "
        "(you were first in the FIFO reservation queue):\n\n"
        f"  Book title   : {book_title}\n"
        f"  Barcode      : {barcode}\n"
        f"  Card number  : {card_number}\n"
        f"  Held until   : {_d(hold_until, with_time=True)} ({hold_hours} hours)\n\n"
        "Please bring your library card to the circulation desk to check it out before the hold expires.\n"
        f"If the book is not collected within {hold_hours} hours, the reservation becomes EXPIRED and the copy "
        "is passed to the next member in the queue."
        + SIGNATURE
    )
    return title, message


# ----------------------------------------------------------------------------------------------
# UC-07 Reset password
# ----------------------------------------------------------------------------------------------
def temporary_password(full_name: str, email: str, card_number: str, temp_password: str) -> Tuple[str, str]:
    title = "Password Reset: your temporary password"
    message = (
        f"Dear {full_name},\n\n"
        "We received a request to reset the password of your library account.\n\n"
        f"  E-mail / login     : {email}\n"
        f"  Card number        : {card_number}\n"
        f"  Temporary password : {temp_password}\n\n"
        "Log in with this temporary password and change it immediately under My profile > Change password.\n"
        "If you did not request a password reset, please contact the library administrator."
        + SIGNATURE
    )
    return title, message
