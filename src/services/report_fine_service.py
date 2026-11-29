"""Business logic: fines & payments (UC-13) and system configuration (FR-16)."""
import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional, Union

# Allowed range for each configuration key (UC-14: reject negative / non-numeric values)
CONFIG_RULES = {
    "MAX_BORROW_BOOKS":       (1, 50,        "Maximum books per member"),
    "MAX_BORROW_DAYS":        (1, 365,       "Loan period (days)"),
    "MAX_RENEWAL_TIMES":      (0, 10,        "Maximum renewals"),
    "RESERVATION_HOLD_HOURS": (1, 720,       "Reservation hold (hours)"),
    "FINE_PER_DAY_VND":       (0, 1_000_000, "Fine per overdue day (VND)"),
    "DAMAGE_FINE_PERCENT":    (0, 100,       "Damaged book compensation (%)"),
}
PAYMENT_METHODS = ("CASH", "ONLINE")
FINE_TYPE_LABEL = {"OVERDUE": "Overdue return", "DAMAGED": "Damaged book", "LOST": "Lost book"}


class PaymentDeclined(Exception):
    """The payment gateway declined the transaction."""


class SimulatedPaymentGateway:
    """SIMULATED payment gateway used to demo the ONLINE flow (no real money is charged).

    Replace it with a real VNPay/MoMo integration: any class with charge() and refund() works.
    """

    def charge(self, amount: Decimal, description: str) -> str:
        if amount <= 0:
            raise PaymentDeclined("Invalid payment amount.")
        return f"SIM-{datetime.now():%Y%m%d%H%M%S}-{uuid.uuid4().hex[:6].upper()}"

    def refund(self, transaction_ref: str) -> None:
        pass


class ReportFineService:
    def __init__(self, fine_repo, payment_gateway=None):
        self.fine_repo = fine_repo
        self.payment_gateway = payment_gateway or SimulatedPaymentGateway()

    # ------------------------------------------------------------------
    # Configuration (FR-16)
    # ------------------------------------------------------------------
    @staticmethod
    def validate_config_value(key: str, raw_value) -> int:
        text = str(raw_value).strip().replace(",", "")
        try:
            value = Decimal(text)
        except Exception:
            raise ValueError("Configuration value must be a number.")
        if value != value.to_integral_value():
            raise ValueError("Configuration value must be a whole number.")
        value = int(value)
        if key in CONFIG_RULES:
            lo, hi, label = CONFIG_RULES[key]
            if not lo <= value <= hi:
                raise ValueError(f"{label} must be between {lo:,} and {hi:,}.")
        elif value < 0:
            raise ValueError("Configuration value cannot be negative.")
        return value

    def update_config(self, actor, key: str, raw_value) -> int:
        if not actor or getattr(actor, "role", None) != "ADMIN":
            raise PermissionError("Only administrators can change the system configuration.")
        value = self.validate_config_value(key, raw_value)
        if not self.fine_repo.update_config(key, value, actor.user_id):
            raise ValueError(f"Configuration key '{key}' not found.")
        return value

    # ------------------------------------------------------------------
    # Fines
    # ------------------------------------------------------------------
    def calculate_overdue_amount(self, overdue_days):
        daily_rate = self.fine_repo.get_config_value("FINE_PER_DAY_VND")
        return overdue_days * daily_rate

    def find_member(self, card_or_email: str) -> dict:
        if not card_or_email or not card_or_email.strip():
            raise ValueError("Please enter the member's card number or e-mail.")
        member = self.fine_repo.find_member(card_or_email)
        if not member:
            raise ValueError("Member not found.")
        return member

    def get_unpaid_fines(self, member_id: int) -> List[dict]:
        return self.fine_repo.get_unpaid_fines(member_id)

    @staticmethod
    def _new_receipt_code() -> str:
        return f"RCP-{datetime.now():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"

    def pay_fines(self, actor, member_id: int, fine_ids: List[int], payment_method: str) -> dict:
        """Pay one or more fines (UC-13).

        - CASH: collected at the desk by a librarian/admin.
        - ONLINE: a member pays their own fines through the payment gateway.
        If the gateway declines, the fines stay UNPAID.
        """
        if not actor:
            raise PermissionError("Please log in.")
        if payment_method not in PAYMENT_METHODS:
            raise ValueError("Payment method must be CASH or ONLINE.")
        fine_ids = list(dict.fromkeys(int(f) for f in (fine_ids or [])))
        if not fine_ids:
            raise ValueError("Select at least one fine.")

        role = getattr(actor, "role", None)
        if role == "MEMBER":
            if actor.user_id != member_id:
                raise PermissionError("You can only pay your own fines.")
            if payment_method != "ONLINE":
                raise PermissionError("Members pay ONLINE; cash is paid at the circulation desk.")
        elif role not in ("LIBRARIAN", "ADMIN"):
            raise PermissionError("You are not allowed to collect fines.")

        unpaid = {f["fine_id"]: f for f in self.fine_repo.get_unpaid_fines(member_id)}
        missing = [f for f in fine_ids if f not in unpaid]
        if missing:
            raise ValueError(f"Fine #{missing[0]} does not exist, is already paid, or belongs to another member.")
        total = sum((Decimal(str(unpaid[f]["amount"])) for f in fine_ids), Decimal(0))

        txn_ref = None
        if payment_method == "ONLINE":
            try:
                txn_ref = self.payment_gateway.charge(total, f"Thanh toan tien phat thu vien - {len(fine_ids)} khoan")
            except PaymentDeclined as exc:
                raise ValueError(f"Payment failed: {exc}. The fines remain unpaid.")

        librarian_id = actor.user_id if role in ("LIBRARIAN", "ADMIN") else None
        try:
            result = self.fine_repo.pay_fines(fine_ids, member_id, librarian_id, payment_method,
                                              self._new_receipt_code())
        except Exception:
            if txn_ref:
                self.payment_gateway.refund(txn_ref)  # refund if the database write fails
            raise

        for item in result["items"]:
            src = unpaid[item["fine_id"]]
            item.update(title=src["title"], barcode=src.get("barcode"), overdue_days=src.get("overdue_days"))
        result.update(member_id=member_id, payment_method=payment_method, transaction_ref=txn_ref,
                      paid_at=datetime.now(), collected_by=getattr(actor, "full_name", None) if librarian_id else None)
        return result

    def pay_fine(self, fine_id, librarian_id, payment_method, amount):
        """Legacy API (kept for compatibility)."""
        return self.fine_repo.process_fine_payment(fine_id, librarian_id, payment_method, amount,
                                                   self._new_receipt_code())

    @staticmethod
    def format_receipt(result: dict, member: dict) -> str:
        lines = [
            "LIBRARY — FINE PAYMENT RECEIPT",
            "=" * 44,
            f"Receipt no.  : {result['receipt_code']}",
            f"Date / time  : {result['paid_at']:%d/%m/%Y %H:%M}",
            f"Member       : {member.get('full_name')} ({member.get('card_number')})",
            f"Method       : {'Cash' if result['payment_method'] == 'CASH' else 'Online'}",
        ]
        if result.get("transaction_ref"):
            lines.append(f"Transaction  : {result['transaction_ref']}")
        if result.get("collected_by"):
            lines.append(f"Collected by : {result['collected_by']}")
        lines.append("-" * 44)
        for i in result["items"]:
            reason = FINE_TYPE_LABEL.get(i["fine_type"], i["fine_type"])
            if i["fine_type"] == "OVERDUE" and i.get("overdue_days"):
                reason += f" ({i['overdue_days']} days)"
            lines.append(f"{i['line_code']}")
            lines.append(f"  {i.get('title', '')[:30]:<30} {float(i['amount']):>10,.0f} VND")
            lines.append(f"  {reason}")
        lines += ["-" * 44, f"{'TOTAL':<32} {float(result['total']):>10,.0f} VND", "=" * 44,
                  "Borrowing is unblocked once no unpaid fines remain."]
        return "\n".join(lines)

    def list_recent_payments(self, limit: int = 30) -> List[dict]:
        return self.fine_repo.list_recent_payments(limit)
