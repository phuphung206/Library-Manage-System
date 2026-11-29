from datetime import date
from decimal import Decimal, InvalidOperation
from typing import List, Optional, Tuple
from src.models.book import BookTitle, BookCopy
from src.models.user import User
from src.repositories.book_repository import BookRepository


EDITABLE_COPY_STATUSES = ("AVAILABLE", "DAMAGED", "LOST")


def _validate_title_fields(isbn: str, title: str, publication_year, cover_price) -> Decimal:
    if not (isbn or "").strip() or not (title or "").strip():
        raise ValueError("ISBN and title are required.")
    if len(isbn.strip()) > 20:
        raise ValueError("ISBN can be at most 20 characters.")
    if publication_year is not None:
        if not isinstance(publication_year, int) or not (1000 <= publication_year <= date.today().year + 1):
            raise ValueError("Invalid publication year.")
    try:
        price = Decimal(str(cover_price if cover_price not in (None, "") else 0))
    except InvalidOperation:
        raise ValueError("Cover price must be a number.")
    if price < 0:
        raise ValueError("Cover price cannot be negative.")
    return price


class CatalogService:
    def __init__(self, book_repo: Optional[BookRepository] = None):
        self.book_repo = book_repo or BookRepository()

    def _require_staff(self, actor: User):
        if not actor or actor.role not in ("LIBRARIAN", "ADMIN"):
            raise PermissionError("Only librarians or administrators can edit the catalog.")

    # --- UC-01 & UC-02: OPAC browse / search (everyone, including guests) ---
    def browse_or_search(
        self,
        keyword: Optional[str] = None,
        category_id: Optional[int] = None,
        publication_year: Optional[int] = None,
        sort_by: str = "title",
        sort_dir: str = "ASC",
        page: int = 1,
        page_size: int = 30,
    ) -> Tuple[List[BookTitle], int]:
        return self.book_repo.search_and_browse_books(
            keyword=keyword,
            category_id=category_id,
            publication_year=publication_year,
            sort_by=sort_by,
            sort_dir=sort_dir,
            page=page,
            page_size=page_size,
        )

    def get_book_details(self, book_id: int) -> Optional[BookTitle]:
        return self.book_repo.get_book_detail(book_id)

    def get_categories(self) -> List[Tuple[int, str]]:
        return self.book_repo.get_all_categories()

    # --- UC-03: Add / update / soft-delete book titles ---
    def add_book_title(
        self,
        actor: User,
        isbn: str,
        title: str,
        author_names_csv: str,
        category_name: str,
        publisher_name: str,
        publication_year: Optional[int],
        cover_price: Decimal,
        summary: str = "",
    ) -> BookTitle:
        self._require_staff(actor)
        cover_price = _validate_title_fields(isbn, title, publication_year, cover_price)
        if self.book_repo.exists_isbn(isbn):
            raise ValueError(f"ISBN '{isbn}' already exists.")

        cat_id = self.book_repo.get_or_create_category(category_name) if category_name.strip() else None
        pub_id = self.book_repo.get_or_create_publisher(publisher_name) if publisher_name.strip() else None

        author_ids = []
        for name in [n.strip() for n in author_names_csv.split(",") if n.strip()]:
            author_ids.append(self.book_repo.get_or_create_author(name))

        book = BookTitle(
            book_id=None,
            isbn=isbn.strip(),
            title=title.strip(),
            category_id=cat_id,
            publisher_id=pub_id,
            publication_year=publication_year,
            summary=summary.strip() or None,
            cover_price=Decimal(str(cover_price or 0)),
        )
        book.book_id = self.book_repo.create_book_title(book, author_ids)
        return book

    def update_book_title(
        self,
        actor: User,
        book_id: int,
        isbn: str,
        title: str,
        author_names_csv: str,
        category_name: str,
        publisher_name: str,
        publication_year: Optional[int],
        cover_price: Decimal,
        summary: str = "",
    ) -> bool:
        self._require_staff(actor)
        cover_price = _validate_title_fields(isbn, title, publication_year, cover_price)
        if self.book_repo.exists_isbn(isbn, exclude_book_id=book_id):
            raise ValueError(f"ISBN '{isbn}' already belongs to another title.")

        cat_id = self.book_repo.get_or_create_category(category_name) if category_name.strip() else None
        pub_id = self.book_repo.get_or_create_publisher(publisher_name) if publisher_name.strip() else None

        author_ids = []
        for name in [n.strip() for n in author_names_csv.split(",") if n.strip()]:
            author_ids.append(self.book_repo.get_or_create_author(name))

        book = BookTitle(
            book_id=book_id,
            isbn=isbn.strip(),
            title=title.strip(),
            category_id=cat_id,
            publisher_id=pub_id,
            publication_year=publication_year,
            summary=summary.strip() or None,
            cover_price=Decimal(str(cover_price or 0)),
        )
        return self.book_repo.update_book_title(book, author_ids)

    def soft_delete_book_title(self, actor: User, book_id: int) -> bool:
        """Soft-delete a title (is_deleted = 1); blocked while any copy is BORROWED (UC-03)."""
        self._require_staff(actor)
        borrowed_count = self.book_repo.count_borrowed_copies(book_id)
        if borrowed_count > 0:
            raise ValueError(f"Cannot delete this title: {borrowed_count} copy(ies) are currently borrowed.")
        return self.book_repo.soft_delete_book_title(book_id)

    # --- UC-03: Physical copy inventory ---
    def add_physical_copy(
        self,
        actor: User,
        book_id: int,
        barcode: str,
        zone: str = "",
        shelf: str = "",
        floor: str = "",
    ) -> BookCopy:
        self._require_staff(actor)
        if not barcode.strip():
            raise ValueError("Barcode is required.")
        if self.book_repo.exists_barcode(barcode):
            raise ValueError(f"Barcode '{barcode}' already exists.")

        copy = BookCopy(
            copy_id=None,
            book_id=book_id,
            barcode=barcode.strip(),
            zone=zone.strip() or None,
            shelf=shelf.strip() or None,
            floor=floor.strip() or None,
            status="AVAILABLE",
        )
        copy.copy_id = self.book_repo.add_book_copy(copy)
        return copy

    def update_physical_copy(
        self,
        actor: User,
        copy_id: int,
        zone: str,
        shelf: str,
        floor: str,
        status: str,
    ) -> bool:
        self._require_staff(actor)
        current = self.book_repo.get_copy(copy_id)
        if not current:
            raise ValueError("Copy not found.")
        if current.status in ("BORROWED", "RESERVED") and status != current.status:
            raise ValueError(
                f"The copy is {current.status}; this status can only change at the circulation desk."
            )
        if status != current.status and status not in EDITABLE_COPY_STATUSES:
            raise ValueError("Copy status can only be set to AVAILABLE, DAMAGED or LOST.")
        return self.book_repo.update_book_copy(copy_id, zone.strip(), shelf.strip(), floor.strip(), status)
