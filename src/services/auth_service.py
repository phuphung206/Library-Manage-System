import time
from datetime import date, timedelta
from typing import Callable, Dict, List, Optional, Tuple
from src.models.user import User, Member, Librarian, Admin
from src.repositories.user_repository import UserRepository
from src.utils.security import (
    hash_password,
    verify_password,
    generate_card_number,
    generate_temp_password,
)
from src.utils import email_templates
from src.utils.validators import is_valid_email, is_valid_password, is_valid_phone


MAX_FAILED_LOGINS = 5            # consecutive failures before a temporary lockout
LOGIN_LOCK_SECONDS = 5 * 60      # lockout duration
MAX_SELF_REGISTRATIONS = 3       # bot protection: max self-registrations ...
REGISTRATION_WINDOW_SECONDS = 10 * 60  # ... within this window


class AuthService:
    def __init__(self, user_repo: Optional[UserRepository] = None,
                 mailer: Optional[Callable[[str, str, str], None]] = None):
        self.user_repo = user_repo or UserRepository()
        self.current_user: Optional[User] = None  # current login session
        # mailer(to_email, subject, body) sends e-mail; None = SMTP not configured
        self.mailer = mailer
        self._failed_logins: Dict[str, Tuple[int, float]] = {}
        self._self_registrations: List[float] = []

    # --- UC-05: Register member ---
    def register_member(
        self,
        full_name: str,
        email: str,
        password: str,
        identity_number: str,
        phone: str = "",
        address: str = "",
        self_service: bool = False,
    ) -> Member:
        """self_service=True when a guest registers from the login screen (rate limited)."""
        if self_service:
            now = time.time()
            self._self_registrations = [t for t in self._self_registrations
                                        if now - t < REGISTRATION_WINDOW_SECONDS]
            if len(self._self_registrations) >= MAX_SELF_REGISTRATIONS:
                raise PermissionError("Too many registrations. Please try again in a few minutes "
                                      "or ask at the circulation desk.")
        if not all([full_name.strip(), email.strip(), identity_number.strip()]):
            raise ValueError("Full name, e-mail and identity number are required.")
        if not is_valid_email(email):
            raise ValueError("Invalid e-mail address.")
        if not is_valid_password(password):
            raise ValueError("Password must be at least 6 characters.")
        if not is_valid_phone(phone):
            raise ValueError("Invalid phone number.")

        if self.user_repo.exists_email_or_identity(email, identity_number):
            raise ValueError("This e-mail or identity number is already registered.")

        card_number = generate_card_number()
        hashed_pwd = hash_password(password)
        expiry_date = date.today() + timedelta(days=365)  # card valid for 1 year

        member = Member(
            user_id=None,
            card_number=card_number,
            full_name=full_name.strip(),
            email=email.strip(),
            password_hash=hashed_pwd,
            phone=phone.strip() or None,
            identity_number=identity_number.strip(),
            address=address.strip() or None,
            status="ACTIVE",
            membership_expiry_date=expiry_date,
        )
        member.user_id = self.user_repo.create_user(member)
        if self_service:
            self._self_registrations.append(time.time())
        return member

    # --- UC-04: Login / logout ---
    def login(self, identifier: str, password: str) -> User:
        if not identifier.strip() or not password:
            raise ValueError("Please enter your e-mail / card number and password.")

        key = identifier.strip().lower()
        count, since = self._failed_logins.get(key, (0, 0.0))
        if count >= MAX_FAILED_LOGINS:
            remaining = LOGIN_LOCK_SECONDS - (time.time() - since)
            if remaining > 0:
                raise PermissionError(
                    f"Too many failed attempts ({MAX_FAILED_LOGINS}). Try again in {int(remaining // 60) + 1} minute(s).")
            self._failed_logins.pop(key, None)

        user = self.user_repo.find_by_email_or_card(identifier)
        if not user or not verify_password(password, user.password_hash):
            count, since = self._failed_logins.get(key, (0, time.time()))
            self._failed_logins[key] = (count + 1, time.time() if count + 1 >= MAX_FAILED_LOGINS else since)
            raise ValueError("Invalid username or password.")
        self._failed_logins.pop(key, None)

        if user.status == "LOCKED":
            raise PermissionError("Your account is locked. Please contact the library administrator.")
        if user.status == "EXPIRED":
            raise PermissionError("Your library card has expired. Please renew it at the desk.")

        self.current_user = user
        return user

    def logout(self) -> None:
        self.current_user = None

    # --- UC-06: Update profile ---
    def update_profile(
        self,
        user_id: int,
        full_name: str,
        phone: str,
        address: str,
        new_password: Optional[str] = None,
    ) -> User:
        if not full_name.strip():
            raise ValueError("Full name is required.")
        if not is_valid_phone(phone):
            raise ValueError("Invalid phone number.")
        if new_password and not is_valid_password(new_password):
            raise ValueError("New password must be at least 6 characters.")

        self.user_repo.update_profile(
            user_id=user_id,
            full_name=full_name.strip(),
            phone=phone.strip() or None,
            address=address.strip() or None,
        )

        if new_password:
            self.user_repo.update_password(user_id, hash_password(new_password))

        updated = self.user_repo.find_by_id(user_id)
        if self.current_user and self.current_user.user_id == user_id:
            self.current_user = updated
        return updated

    def change_password(self, user_id: int, current_password: str, new_password: str, confirm_password: str) -> None:
        """Change password from the profile page (UC-06); the current password is required."""
        user = self.user_repo.find_by_id(user_id)
        if not user or not verify_password(current_password or "", user.password_hash):
            raise ValueError("Current password is incorrect.")
        if not is_valid_password(new_password):
            raise ValueError("New password must be at least 6 characters.")
        if new_password != confirm_password:
            raise ValueError("Password confirmation does not match.")
        if new_password == current_password:
            raise ValueError("New password must be different from the current one.")
        self.user_repo.update_password(user_id, hash_password(new_password))

    # --- UC-07: Reset password ---
    def reset_password(self, email: str) -> str:
        if not is_valid_email(email):
            raise ValueError("Invalid e-mail address.")

        user = self.user_repo.find_by_email(email)
        if not user:
            raise ValueError("No account found with this e-mail address.")

        temp_pwd = generate_temp_password(10)
        old_hash = user.password_hash
        self.user_repo.update_password(user.user_id, hash_password(temp_pwd))
        if self.mailer:
            try:
                title, message = email_templates.temporary_password(
                    user.full_name, user.email, user.card_number, temp_pwd)
                self.mailer(user.email, email_templates.subject(title), message)
            except Exception:
                # The user never received the temporary password: keep the old one so they are not locked out
                self.user_repo.update_password(user.user_id, old_hash)
                raise
        return temp_pwd


class UserService:
    """UC-12: User & role management (administrators only)."""

    def __init__(self, user_repo: Optional[UserRepository] = None):
        self.user_repo = user_repo or UserRepository()

    def _require_admin(self, actor: User):
        if not actor or actor.role != "ADMIN":
            raise PermissionError("This function is restricted to administrators (ADMIN).")

    def list_users(
        self,
        actor: User,
        role_filter: str = "ALL",
        status_filter: str = "ALL",
        keyword: str = "",
        page: int = 1,
        page_size: int = 30,
    ) -> Tuple[List[User], int]:
        self._require_admin(actor)
        return self.user_repo.get_all_users(role_filter, status_filter, keyword, page, page_size)

    def create_staff_or_member(
        self,
        actor: User,
        full_name: str,
        email: str,
        password: str,
        identity_number: str,
        role: str,
        phone: str = "",
        address: str = "",
    ) -> User:
        self._require_admin(actor)
        if role not in ("MEMBER", "LIBRARIAN", "ADMIN"):
            raise ValueError("Invalid role.")
        if not all([full_name.strip(), email.strip(), identity_number.strip()]):
            raise ValueError("Full name, e-mail and identity number are required.")
        if not is_valid_email(email):
            raise ValueError("Invalid e-mail address.")
        if not is_valid_password(password):
            raise ValueError("Password must be at least 6 characters.")
        if not is_valid_phone(phone):
            raise ValueError("Invalid phone number.")
        if self.user_repo.exists_email_or_identity(email, identity_number):
            raise ValueError("This e-mail or identity number already exists.")

        card_number = generate_card_number()
        hashed = hash_password(password)
        expiry = date.today() + timedelta(days=365) if role == "MEMBER" else None

        cls_map = {"MEMBER": Member, "LIBRARIAN": Librarian, "ADMIN": Admin}
        new_user = cls_map[role](
            user_id=None,
            card_number=card_number,
            full_name=full_name.strip(),
            email=email.strip(),
            password_hash=hashed,
            phone=phone.strip() or None,
            identity_number=identity_number.strip(),
            address=address.strip() or None,
            status="ACTIVE",
            membership_expiry_date=expiry,
        )
        new_user.user_id = self.user_repo.create_user(new_user)
        return new_user

    def update_user_access(
        self,
        actor: User,
        target_user_id: int,
        role: str,
        status: str,
        expiry_date: Optional[date] = None,
    ) -> bool:
        self._require_admin(actor)
        if role not in ("MEMBER", "LIBRARIAN", "ADMIN"):
            raise ValueError("Invalid role.")
        if status not in ("ACTIVE", "LOCKED", "EXPIRED"):
            raise ValueError("Invalid account status.")
        if target_user_id == actor.user_id and (role != "ADMIN" or status != "ACTIVE"):
            raise ValueError("You cannot demote or lock your own administrator account.")
        if role == "MEMBER" and expiry_date is None:
            raise ValueError("Member accounts need a card expiry date.")
        return self.user_repo.admin_update_user(target_user_id, role, status, expiry_date)
