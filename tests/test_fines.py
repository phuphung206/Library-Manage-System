import pytest
from decimal import Decimal
from unittest.mock import MagicMock

from src.models.user import Admin, Librarian, Member
from src.services.report_fine_service import PaymentDeclined, ReportFineService

LIB = Librarian(2, "LIB-02", "Librarian Minh", "lib@lms.vn", "h", "222")
ADMIN = Admin(1, "LIB-01", "Admin", "a@lms.vn", "h", "000")
MEMBER = Member(7, "MEM-07", "Le Thi Mai", "mai@lms.vn", "h", "777")

UNPAID = [
    {"fine_id": 2, "title": "Dune", "barcode": "M-1", "fine_type": "OVERDUE", "overdue_days": 6, "amount": Decimal("30000")},
    {"fine_id": 3, "title": "Dune", "barcode": "M-1", "fine_type": "DAMAGED", "overdue_days": 0, "amount": Decimal("40000")},
]


@pytest.fixture
def repo():
    r = MagicMock()
    r.get_unpaid_fines.return_value = UNPAID
    r.pay_fines.side_effect = lambda ids, member_id, lib_id, method, code: {
        "receipt_code": code,
        "items": [{"fine_id": i, "fine_type": "OVERDUE", "amount": Decimal("30000"), "line_code": f"{code}-{n}"}
                  for n, i in enumerate(ids, 1)],
        "total": Decimal("30000") * len(ids),
    }
    r.update_config.return_value = True
    return r


# ---------------- UC-13: Payments ----------------
def test_librarian_collects_cash(repo):
    res = ReportFineService(repo).pay_fines(LIB, 7, [2, 3], "CASH")
    repo.pay_fines.assert_called_once()
    ids, member_id, lib_id, method, code = repo.pay_fines.call_args[0]
    assert ids == [2, 3] and member_id == 7 and lib_id == 2 and method == "CASH"
    assert code.startswith("RCP-") and res["collected_by"] == "Librarian Minh"


def test_member_pays_online_through_gateway(repo):
    gateway = MagicMock()
    gateway.charge.return_value = "TXN-1"
    res = ReportFineService(repo, payment_gateway=gateway).pay_fines(MEMBER, 7, [2, 3], "ONLINE")
    gateway.charge.assert_called_once()
    assert gateway.charge.call_args[0][0] == Decimal("70000")
    assert res["transaction_ref"] == "TXN-1"
    assert repo.pay_fines.call_args[0][2] is None  # no librarian for online payments


def test_online_payment_declined_keeps_fines_unpaid(repo):
    gateway = MagicMock()
    gateway.charge.side_effect = PaymentDeclined("Card declined")
    with pytest.raises(ValueError, match="Payment failed"):
        ReportFineService(repo, payment_gateway=gateway).pay_fines(MEMBER, 7, [2], "ONLINE")
    repo.pay_fines.assert_not_called()


def test_refund_when_db_write_fails_after_charge(repo):
    gateway = MagicMock()
    gateway.charge.return_value = "TXN-9"
    repo.pay_fines.side_effect = RuntimeError("DB down")
    with pytest.raises(RuntimeError):
        ReportFineService(repo, payment_gateway=gateway).pay_fines(MEMBER, 7, [2], "ONLINE")
    gateway.refund.assert_called_once_with("TXN-9")


def test_member_cannot_pay_cash_or_for_others(repo):
    svc = ReportFineService(repo)
    with pytest.raises(PermissionError, match="ONLINE"):
        svc.pay_fines(MEMBER, 7, [2], "CASH")
    with pytest.raises(PermissionError, match="your own fines"):
        svc.pay_fines(MEMBER, 8, [2], "ONLINE")


def test_cannot_pay_fine_not_in_unpaid_list(repo):
    with pytest.raises(ValueError, match="#99"):
        ReportFineService(repo).pay_fines(LIB, 7, [99], "CASH")


def test_invalid_method_and_empty_selection(repo):
    svc = ReportFineService(repo)
    with pytest.raises(ValueError, match="CASH or ONLINE"):
        svc.pay_fines(LIB, 7, [2], "BITCOIN")
    with pytest.raises(ValueError, match="at least one"):
        svc.pay_fines(LIB, 7, [], "CASH")


def test_receipt_contains_code_and_total(repo):
    svc = ReportFineService(repo)
    res = svc.pay_fines(LIB, 7, [2], "CASH")
    text = svc.format_receipt(res, {"full_name": "Le Thi Mai", "card_number": "MEM-07"})
    assert res["receipt_code"] in text and "30,000" in text and "Le Thi Mai" in text


# ---------------- FR-16: Configuration ----------------
@pytest.mark.parametrize("key,value,msg", [
    ("MAX_BORROW_BOOKS", "-1", "between"),
    ("MAX_BORROW_BOOKS", "abc", "must be a number"),
    ("MAX_BORROW_DAYS", "2.5", "whole number"),
    ("DAMAGE_FINE_PERCENT", "150", "between"),
    ("FINE_PER_DAY_VND", "-5000", "between"),
])
def test_invalid_config_values_rejected(repo, key, value, msg):
    with pytest.raises(ValueError, match=msg):
        ReportFineService(repo).update_config(ADMIN, key, value)
    repo.update_config.assert_not_called()


def test_valid_config_saved_as_int(repo):
    assert ReportFineService(repo).update_config(ADMIN, "FINE_PER_DAY_VND", " 10,000 ") == 10000
    repo.update_config.assert_called_once_with("FINE_PER_DAY_VND", 10000, 1)


def test_only_admin_can_update_config(repo):
    with pytest.raises(PermissionError):
        ReportFineService(repo).update_config(LIB, "MAX_BORROW_BOOKS", "6")
