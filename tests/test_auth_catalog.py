import pytest
from decimal import Decimal
from datetime import date, timedelta
from unittest.mock import MagicMock

from src.models.user import Member, Librarian, Admin
from src.models.book import BookTitle, BookCopy
from src.services.auth_service import AuthService, UserService
from src.services.catalog_service import CatalogService
from src.utils.security import hash_password

# PART A: ACCOUNTS, AUTHENTICATION & ROLES (UC-04, 05, 06, 07, 12)
class TestAuthAndUserManagement:

    def test_register_member_success(self):
        mock_repo = MagicMock()
        mock_repo.exists_email_or_identity.return_value = False
        mock_repo.create_user.return_value = 10

        service = AuthService(user_repo=mock_repo)
        member = service.register_member(
            full_name="Nguyen Van An",
            email="an.nguyen@lms.edu.vn",
            password="Password123",
            identity_number="079203001122",
            phone="0909123456",
            address="TP.HCM",
        )

        assert member.user_id == 10
        assert member.role == "MEMBER"
        assert member.status == "ACTIVE"
        assert member.card_number.startswith("LIB-")
        assert member.password_hash != "Password123"
        assert member.membership_expiry_date == date.today() + timedelta(days=365)

    @pytest.mark.parametrize("bad_email", ["khong_co_a_cong", "abc@", "@domain.com"])
    def test_register_invalid_email_raises(self, bad_email):
        service = AuthService(user_repo=MagicMock())
        with pytest.raises(ValueError, match="Invalid e-mail"):
            service.register_member("Test", bad_email, "123456", "079203009999")

    def test_register_short_password_raises(self):
        service = AuthService(user_repo=MagicMock())
        with pytest.raises(ValueError, match="at least 6 characters"):
            service.register_member("Test", "ok@lms.vn", "12345", "079203009999")

    def test_register_duplicate_email_or_cccd_raises(self):
        mock_repo = MagicMock()
        mock_repo.exists_email_or_identity.return_value = True
        service = AuthService(user_repo=mock_repo)

        with pytest.raises(ValueError, match="already registered"):
            service.register_member("Test", "dup@lms.vn", "123456", "079203009999")

    def test_login_success_creates_session(self):
        mock_repo = MagicMock()
        user = Member(
            user_id=5,
            card_number="LIB-2026-888888",
            full_name="Tran Thi Binh",
            email="binh@lms.vn",
            password_hash=hash_password("secret99"),
            identity_number="001199887766",
            status="ACTIVE",
        )
        mock_repo.find_by_email_or_card.return_value = user

        service = AuthService(user_repo=mock_repo)
        logged_in = service.login("LIB-2026-888888", "secret99")

        assert logged_in.user_id == 5
        assert service.current_user == user

    def test_login_wrong_password_raises(self):
        mock_repo = MagicMock()
        user = Member(5, "LIB-01", "Binh", "binh@lms.vn", hash_password("secret99"), "123")
        mock_repo.find_by_email_or_card.return_value = user

        service = AuthService(user_repo=mock_repo)
        with pytest.raises(ValueError, match="Invalid username or password"):
            service.login("binh@lms.vn", "wrong_pass")

    def test_login_locked_account_raises(self):
        mock_repo = MagicMock()
        locked = Member(5, "LIB-01", "Binh", "binh@lms.vn", hash_password("secret99"), "123", status="LOCKED")
        mock_repo.find_by_email_or_card.return_value = locked

        service = AuthService(user_repo=mock_repo)
        with pytest.raises(PermissionError, match="locked"):
            service.login("binh@lms.vn", "secret99")

    def test_update_profile_and_password(self):
        mock_repo = MagicMock()
        updated_user = Member(5, "LIB-01", "New Name", "binh@lms.vn", "new_hash", "123", phone="0912345678")
        mock_repo.find_by_id.return_value = updated_user

        service = AuthService(user_repo=mock_repo)
        res = service.update_profile(5, "New Name", "0912345678", "Ha Noi", new_password="newpassword")

        mock_repo.update_profile.assert_called_once_with(user_id=5, full_name="New Name", phone="0912345678", address="Ha Noi")
        mock_repo.update_password.assert_called_once()
        assert res.full_name == "New Name"

    def test_reset_password_generates_temp_password(self):
        mock_repo = MagicMock()
        mock_repo.find_by_email.return_value = Member(5, "LIB-01", "Binh", "binh@lms.vn", "old_hash", "123")

        service = AuthService(user_repo=mock_repo)
        temp_pwd = service.reset_password("binh@lms.vn")

        assert len(temp_pwd) == 10
        mock_repo.update_password.assert_called_once()

    def test_admin_manage_users_rbac_enforced(self):
        member_actor = Member(2, "LIB-02", "Reader", "m@lms.vn", "h", "111")
        admin_actor = Admin(1, "ADM-01", "Administrator", "a@lms.vn", "h", "000")

        mock_repo = MagicMock()
        user_service = UserService(user_repo=mock_repo)

        # a regular member is rejected
        with pytest.raises(PermissionError, match="administrators"):
            user_service.update_user_access(member_actor, target_user_id=3, role="LIBRARIAN", status="ACTIVE")

        # an admin succeeds
        mock_repo.admin_update_user.return_value = True
        assert user_service.update_user_access(admin_actor, target_user_id=3, role="LIBRARIAN", status="ACTIVE") is True

# PART B: OPAC CATALOG & COPY INVENTORY (UC-01, UC-02, UC-03)
class TestCatalogAndInventory:

    def test_guest_can_search_opac(self):
        mock_repo = MagicMock()
        sample_books = [BookTitle(book_id=1, isbn="978-0132350884", title="Clean Code", available_copies=3, total_copies=5)]
        mock_repo.search_and_browse_books.return_value = (sample_books, 1)

        catalog_service = CatalogService(book_repo=mock_repo)
        books, total = catalog_service.browse_or_search(keyword="Clean Code")

        assert total == 1
        assert books[0].title == "Clean Code"
        assert books[0].available_copies == 3

    def test_add_book_title_success_by_librarian(self):
        librarian = Librarian(2, "EMP-01", "Librarian", "lib@lms.vn", "h", "222")
        mock_repo = MagicMock()
        mock_repo.exists_isbn.return_value = False
        mock_repo.get_or_create_category.return_value = 1
        mock_repo.get_or_create_publisher.return_value = 2
        mock_repo.get_or_create_author.side_effect = [10, 11]
        mock_repo.create_book_title.return_value = 99

        catalog_service = CatalogService(book_repo=mock_repo)
        book = catalog_service.add_book_title(
            actor=librarian,
            isbn="978-604-999",
            title="Software Design",
            author_names_csv="Author A, Author B",
            category_name="Information Technology",
            publisher_name="Science Press",
            publication_year=2025,
            cover_price=Decimal("180000"),
        )

        assert book.book_id == 99
        mock_repo.create_book_title.assert_called_once()

    def test_add_book_duplicate_isbn_raises(self):
        admin = Admin(1, "ADM-01", "Admin", "a@lms.vn", "h", "000")
        mock_repo = MagicMock()
        mock_repo.exists_isbn.return_value = True

        catalog_service = CatalogService(book_repo=mock_repo)
        with pytest.raises(ValueError, match="already exists"):
            catalog_service.add_book_title(
                actor=admin,
                isbn="978-604-999",
                title="Duplicate ISBN Book",
                author_names_csv="Author A",
                category_name="IT",
                publisher_name="NXB",
                publication_year=2024,
                cover_price=Decimal("100000"),
            )

    def test_soft_delete_blocked_when_copies_borrowed(self):
        librarian = Librarian(2, "EMP-01", "Librarian", "lib@lms.vn", "h", "222")
        mock_repo = MagicMock()
        mock_repo.count_borrowed_copies.return_value = 1

        catalog_service = CatalogService(book_repo=mock_repo)
        with pytest.raises(ValueError, match="1 copy\\(ies\\) are currently borrowed"):
            catalog_service.soft_delete_book_title(actor=librarian, book_id=15)

        mock_repo.soft_delete_book_title.assert_not_called()

    def test_soft_delete_success_when_no_borrowed_copies(self):
        librarian = Librarian(2, "EMP-01", "Librarian", "lib@lms.vn", "h", "222")
        mock_repo = MagicMock()
        mock_repo.count_borrowed_copies.return_value = 0
        mock_repo.soft_delete_book_title.return_value = True

        catalog_service = CatalogService(book_repo=mock_repo)
        assert catalog_service.soft_delete_book_title(actor=librarian, book_id=15) is True

    def test_add_physical_copy_duplicate_barcode_raises(self):
        librarian = Librarian(2, "EMP-01", "Librarian", "lib@lms.vn", "h", "222")
        mock_repo = MagicMock()
        mock_repo.exists_barcode.return_value = True

        catalog_service = CatalogService(book_repo=mock_repo)
        with pytest.raises(ValueError, match="Barcode"):
            catalog_service.add_physical_copy(actor=librarian, book_id=15, barcode="BC-2026-001")


# PART C: INPUT VALIDATION & EXTRA RULES
class TestValidationRules:

    def _lib(self):
        return Librarian(2, "EMP-01", "Librarian", "lib@lms.vn", "h", "222")

    @pytest.mark.parametrize("year,price,msg", [(3000, 100, "publication year"), (2020, -1, "negative"), (2020, "abc", "must be a number")])
    def test_add_book_invalid_year_or_price(self, year, price, msg):
        repo = MagicMock()
        repo.exists_isbn.return_value = False
        with pytest.raises(ValueError, match=msg):
            CatalogService(book_repo=repo).add_book_title(
                self._lib(), "978-1", "Book", "", "", "", year, price)

    def test_cannot_manually_change_borrowed_copy_status(self):
        repo = MagicMock()
        repo.get_copy.return_value = BookCopy(copy_id=1, book_id=1, barcode="B1", status="BORROWED")
        with pytest.raises(ValueError, match="circulation desk"):
            CatalogService(book_repo=repo).update_physical_copy(self._lib(), 1, "A", "A1", "1", "AVAILABLE")
        repo.update_book_copy.assert_not_called()

    def test_cannot_set_copy_to_reserved_manually(self):
        repo = MagicMock()
        repo.get_copy.return_value = BookCopy(copy_id=1, book_id=1, barcode="B1", status="AVAILABLE")
        with pytest.raises(ValueError, match="AVAILABLE, DAMAGED or LOST"):
            CatalogService(book_repo=repo).update_physical_copy(self._lib(), 1, "", "", "", "RESERVED")

    def test_admin_cannot_lock_self(self):
        admin = Admin(1, "ADM-01", "Admin", "a@lms.vn", "h", "000")
        with pytest.raises(ValueError, match="cannot demote or lock your own"):
            UserService(user_repo=MagicMock()).update_user_access(admin, 1, "ADMIN", "LOCKED")

    def test_admin_create_user_validates_email(self):
        admin = Admin(1, "ADM-01", "Admin", "a@lms.vn", "h", "000")
        with pytest.raises(ValueError, match="e-mail"):
            UserService(user_repo=MagicMock()).create_staff_or_member(
                admin, "Name", "bad-email", "123456", "0792", "LIBRARIAN")


# PART D: LOGIN SECURITY, PASSWORD CHANGE, REGISTRATION RATE LIMIT
class TestAuthSecurity:

    def _service_with_user(self, pwd="secret99", **kw):
        repo = MagicMock()
        user = Member(5, "LIB-01", "Binh", "binh@lms.vn", hash_password(pwd), "123", **kw)
        repo.find_by_email_or_card.return_value = user
        repo.find_by_id.return_value = user
        return AuthService(user_repo=repo), repo

    def test_login_locked_out_after_5_failures(self):
        service, _ = self._service_with_user()
        for _ in range(5):
            with pytest.raises(ValueError):
                service.login("binh@lms.vn", "sai")
        with pytest.raises(PermissionError, match="Too many failed attempts"):
            service.login("binh@lms.vn", "secret99")  # even the right password is temporarily blocked

    def test_successful_login_resets_failure_counter(self):
        service, _ = self._service_with_user()
        for _ in range(4):
            with pytest.raises(ValueError):
                service.login("binh@lms.vn", "sai")
        service.login("binh@lms.vn", "secret99")
        with pytest.raises(ValueError):
            service.login("binh@lms.vn", "sai")  # counter was reset, so not locked yet

    def test_change_password_requires_current_password(self):
        service, repo = self._service_with_user()
        with pytest.raises(ValueError, match="Current password is incorrect"):
            service.change_password(5, "sai", "newpass1", "newpass1")
        with pytest.raises(ValueError, match="does not match"):
            service.change_password(5, "secret99", "newpass1", "newpass2")
        service.change_password(5, "secret99", "newpass1", "newpass1")
        repo.update_password.assert_called_once()

    def test_update_profile_rejects_weak_password_before_saving(self):
        service, repo = self._service_with_user()
        with pytest.raises(ValueError, match="at least 6"):
            service.update_profile(5, "Binh", "", "", new_password="123")
        repo.update_profile.assert_not_called()

    def test_self_registration_rate_limited(self):
        repo = MagicMock()
        repo.exists_email_or_identity.return_value = False
        repo.create_user.return_value = 1
        service = AuthService(user_repo=repo)
        for i in range(3):
            service.register_member("Name", f"u{i}@lms.vn", "123456", f"id{i}", self_service=True)
        with pytest.raises(PermissionError, match="Too many registrations"):
            service.register_member("Name", "u9@lms.vn", "123456", "id9", self_service=True)
        # no limit when a librarian registers on behalf of a member
        service.register_member("Name", "u10@lms.vn", "123456", "id10")

    def test_reset_password_sends_email_when_mailer_configured(self):
        repo = MagicMock()
        repo.find_by_email.return_value = Member(5, "LIB-01", "Binh", "binh@lms.vn", "h", "123")
        sent = []
        service = AuthService(user_repo=repo, mailer=lambda to, subj, body: sent.append((to, body)))
        temp = service.reset_password("binh@lms.vn")
        assert sent and sent[0][0] == "binh@lms.vn" and temp in sent[0][1]

    def test_reset_password_keeps_old_password_when_email_fails(self):
        repo = MagicMock()
        repo.find_by_email.return_value = Member(5, "LIB-01", "Binh", "binh@lms.vn", "OLD_HASH", "123")

        def broken_mailer(*_):
            raise OSError("Connection unexpectedly closed")

        service = AuthService(user_repo=repo, mailer=broken_mailer)
        with pytest.raises(OSError):
            service.reset_password("binh@lms.vn")
        assert repo.update_password.call_args_list[-1][0] == (5, "OLD_HASH")
