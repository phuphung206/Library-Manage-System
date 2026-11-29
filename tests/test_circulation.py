import pytest
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock

from src.services.circulation_service import CirculationService

CONFIGS = {
    "MAX_BORROW_BOOKS": 5,
    "MAX_BORROW_DAYS": 14,
    "MAX_RENEWAL_TIMES": 2,
    "RESERVATION_HOLD_HOURS": 48,
    "FINE_PER_DAY_VND": 5000,
    "DAMAGE_FINE_PERCENT": 50,
}


def make_member(**over):
    m = {
        "user_id": 3, "card_number": "MEM-2026-001", "full_name": "Nguyen Van A",
        "email": "a@gmail.com", "role": "MEMBER", "status": "ACTIVE",
        "membership_expiry_date": date.today() + timedelta(days=100),
    }
    m.update(over)
    return m


@pytest.fixture
def repo():
    r = MagicMock()
    r.get_config_value.side_effect = lambda key, default: CONFIGS.get(key, default)
    r.get_member.return_value = make_member()
    r.find_member_by_card.return_value = make_member()
    r.get_unpaid_fines_total.return_value = 0.0
    r.count_active_loans.return_value = 0
    r.get_copy_by_barcode.return_value = {
        "copy_id": 1, "book_id": 10, "barcode": "BC-001", "status": "AVAILABLE",
        "title": "Clean Code", "isbn": "978", "cover_price": 120000, "is_deleted": False,
    }
    return r


@pytest.fixture
def service(repo):
    return CirculationService(repo=repo)


# ---------------- UC-08: Check-out ----------------
def test_checkout_success(service, repo):
    due = datetime.now() + timedelta(days=14)
    repo.execute_checkout.return_value = ([101], due)

    res = service.checkout_books("MEM-2026-001", librarian_id=2, barcodes=["BC-001"])

    assert res["loan_ids"] == [101] and res["count"] == 1
    repo.execute_checkout.assert_called_once_with(3, 2, [1], 14)


def test_checkout_accepts_numeric_member_id(service, repo):
    repo.execute_checkout.return_value = ([5], datetime.now())
    service.checkout_books(3, 2, ["BC-001"])
    repo.get_member.assert_called_once_with(3)


def test_checkout_fail_exceed_max_books(service, repo):
    repo.count_active_loans.return_value = 5
    with pytest.raises(ValueError, match="Borrowing limit exceeded"):
        service.checkout_books("MEM-2026-001", 2, ["BC-002"])


def test_checkout_fail_unpaid_fines(service, repo):
    repo.get_unpaid_fines_total.return_value = 15000.0
    with pytest.raises(ValueError, match="15,000 VND in unpaid fines"):
        service.checkout_books("MEM-2026-001", 2, ["BC-001"])


def test_checkout_fail_locked_card(service, repo):
    repo.find_member_by_card.return_value = make_member(status="LOCKED")
    with pytest.raises(ValueError, match="LOCKED"):
        service.checkout_books("MEM-2026-001", 2, ["BC-001"])


def test_checkout_fail_expired_card(service, repo):
    repo.find_member_by_card.return_value = make_member(membership_expiry_date=date.today() - timedelta(days=1))
    with pytest.raises(ValueError, match="expired"):
        service.checkout_books("MEM-2026-001", 2, ["BC-001"])


def test_checkout_fail_copy_reserved_for_other(service, repo):
    repo.get_copy_by_barcode.return_value["status"] = "RESERVED"
    repo.get_ready_reservation_for_copy.return_value = None
    with pytest.raises(ValueError, match="on hold for another member"):
        service.checkout_books("MEM-2026-001", 2, ["BC-001"])


def test_checkout_reserved_copy_for_same_member_ok(service, repo):
    repo.get_copy_by_barcode.return_value["status"] = "RESERVED"
    repo.get_ready_reservation_for_copy.return_value = {"reservation_id": 9}
    repo.execute_checkout.return_value = ([7], datetime.now())
    assert service.checkout_books("MEM-2026-001", 2, ["BC-001"])["loan_ids"] == [7]


def test_checkout_fail_duplicate_barcodes(service):
    with pytest.raises(ValueError, match="scanned twice"):
        service.checkout_books("MEM-2026-001", 2, ["BC-001", "BC-001"])


# ---------------- UC-09: Check-in ----------------
def test_checkin_passes_configs_to_repo(service, repo):
    repo.execute_checkin.return_value = {"next_copy_status": "RESERVED", "reserved_for_member": 4}
    res = service.checkin_book("BC-001", "GOOD", librarian_id=2)

    assert res["reserved_for_member"] == 4
    repo.execute_checkin.assert_called_once_with(
        barcode="BC-001", return_condition="GOOD", librarian_id=2,
        fine_per_day=5000, hold_hours=48, damage_percent=50,
    )


def test_checkin_invalid_condition(service):
    with pytest.raises(ValueError, match="GOOD, DAMAGED or LOST"):
        service.checkin_book("BC-001", "BROKEN")


# ---------------- UC-10: Renew ----------------
def _loan(**over):
    l = {"loan_id": 101, "member_id": 3, "book_id": 10, "return_date": None,
         "due_date": datetime.now() + timedelta(days=5), "renewal_count": 0}
    l.update(over)
    return l


def test_renew_loan_success(service, repo):
    loan = _loan()
    repo.get_loan.return_value = loan
    repo.count_waiting_reservations.return_value = 0

    res = service.renew_loan(101)

    assert res["new_due_date"] == loan["due_date"] + timedelta(days=14)
    assert res["renewal_count"] == 1
    repo.execute_renew.assert_called_once_with(101, res["new_due_date"])


def test_renew_loan_fail_has_reservation(service, repo):
    repo.get_loan.return_value = _loan()
    repo.count_waiting_reservations.return_value = 1
    with pytest.raises(ValueError, match="Another member has reserved"):
        service.renew_loan(101)


def test_renew_loan_fail_max_renewals(service, repo):
    repo.get_loan.return_value = _loan(renewal_count=2)
    with pytest.raises(ValueError, match="Maximum number of renewals"):
        service.renew_loan(101)


def test_renew_loan_fail_overdue(service, repo):
    repo.get_loan.return_value = _loan(due_date=datetime.now() - timedelta(days=1))
    with pytest.raises(ValueError, match="overdue"):
        service.renew_loan(101)


def test_member_cannot_renew_others_loan(service, repo):
    repo.get_loan.return_value = _loan(member_id=99)
    with pytest.raises(PermissionError):
        service.renew_loan(101, requester_member_id=3)


# ---------------- UC-11: FIFO reservations ----------------
def test_reserve_book_success(service, repo):
    repo.get_book_by_isbn.return_value = {"book_id": 10, "title": "Clean Code", "is_deleted": False}
    repo.count_copies.side_effect = lambda book_id, status=None: 0 if status == "AVAILABLE" else 2
    repo.has_open_reservation.return_value = False
    repo.is_borrowing_title.return_value = False
    repo.create_reservation.return_value = {"reservation_id": 55, "reservation_date": datetime.now()}
    repo.get_queue_position.return_value = 3

    res = service.reserve_book("MEM-2026-001", "978-0132350884")

    assert res["reservation_id"] == 55 and res["status"] == "WAITING"
    assert res["queue_position"] == 3


def test_reserve_book_fail_copy_available(service, repo):
    repo.get_book_by_isbn.return_value = {"book_id": 10, "title": "Clean Code", "is_deleted": False}
    repo.count_copies.return_value = 2
    with pytest.raises(ValueError, match="still available on the shelf"):
        service.reserve_book("MEM-2026-001", "978-0132350884")


def test_reserve_book_fail_duplicate(service, repo):
    repo.get_book_by_isbn.return_value = {"book_id": 10, "title": "Clean Code", "is_deleted": False}
    repo.count_copies.side_effect = lambda book_id, status=None: 0 if status == "AVAILABLE" else 2
    repo.has_open_reservation.return_value = True
    with pytest.raises(ValueError, match="already have an open reservation"):
        service.reserve_book("MEM-2026-001", "978-0132350884")


def test_cancel_reservation_of_other_member_denied(service, repo):
    repo.get_reservation.return_value = {"reservation_id": 1, "member_id": 99, "status": "WAITING"}
    with pytest.raises(PermissionError):
        service.cancel_reservation(1, requester_member_id=3)
