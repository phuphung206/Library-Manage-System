"""Catalog (SCR-02, SCR-06) and user management (UC-12).

The view only calls services (CatalogService, UserService, CirculationService); it contains no SQL.
Permissions are enforced in the services; the view only hides tabs by role.
"""
import tkinter as tk
from datetime import date, datetime, timedelta
from decimal import Decimal
from tkinter import messagebox, simpledialog, ttk
from typing import Callable, Optional

PRIMARY = "#1a362f"
ACCENT_GREEN = "#1e7e5c"
ACCENT_BLUE = "#2563eb"
ACCENT_RED = "#dc2626"
MUTED = "#5a6b65"
BG_MAIN = "#f4f7f6"

SORT_OPTIONS = {"Title": "title", "Publication year": "year", "Popularity": "popularity"}
PAGE_SIZE = 30


def _fmt_date(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.date()
    return value.strftime("%d/%m/%Y") if hasattr(value, "strftime") else str(value)


def _parse_date(text: str) -> Optional[date]:
    text = (text or "").strip()
    if not text:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise ValueError("Dates must be in dd/mm/yyyy format.")


def _parse_year(text: str) -> Optional[int]:
    text = (text or "").strip()
    if not text:
        return None
    if not text.isdigit():
        raise ValueError("Publication year must be a number.")
    return int(text)


class AuthCatalogView(tk.Frame):
    TAB_OPAC, TAB_CATALOG, TAB_USERS = range(3)

    def __init__(
        self,
        parent,
        catalog_service=None,
        auth_service=None,
        user_service=None,
        circ_service=None,
        current_user_provider: Optional[Callable[[], object]] = None,
        on_auth_changed=None,
        default_tab: int = 0,
    ):
        super().__init__(parent, bg=BG_MAIN)
        self.catalog_service = catalog_service
        self.auth_service = auth_service
        self.user_service = user_service
        self.circ_service = circ_service
        self._current_user_provider = current_user_provider
        self.on_auth_changed = on_auth_changed

        self._opac_page = 1
        self._opac_total = 0
        self._categories = []          # [(id, name)]
        self._selected_book_id = None  # catalog management tab
        self._selected_copy_id = None
        self._user_page = 1
        self._user_total = 0
        self._selected_user_id = None

        self._setup_header()
        self._setup_tabs()
        self.refresh_permissions()

        self._load_categories()
        self._search_opac()
        if 0 <= default_tab < 3:
            self.notebook.select(default_tab)

    # ------------------------------------------------------------------
    @property
    def current_user(self):
        return self._current_user_provider() if self._current_user_provider else None

    def _role(self) -> str:
        return getattr(self.current_user, "role", "GUEST") or "GUEST"

    def select_mode(self, mode: str):
        if mode == "members" and self._role() == "ADMIN":
            self.notebook.select(self.tab_user_mgr)
            self._load_users()
        else:
            self.notebook.select(self.tab_opac)
            self._search_opac()

    def refresh_permissions(self):
        """Hide tabs by role (UI side of RBAC)."""
        role = self._role()
        user = self.current_user
        self.lbl_session.config(
            text=f"● {user.full_name} [{role}] — {user.card_number}" if user else "● Guest (not logged in)")
        self.notebook.tab(self.tab_catalog_mgr, state="normal" if role in ("LIBRARIAN", "ADMIN") else "hidden")
        self.notebook.tab(self.tab_user_mgr, state="normal" if role == "ADMIN" else "hidden")

    # ------------------------------------------------------------------
    # Khung chung
    # ------------------------------------------------------------------
    def _setup_header(self):
        header = tk.Frame(self, bg=PRIMARY, padx=16, pady=10)
        header.pack(fill="x")
        tk.Label(header, text="📖 LIBRARY — CATALOG & USERS", font=("Segoe UI", 13, "bold"),
                 bg=PRIMARY, fg="white").pack(side="left")
        self.lbl_session = tk.Label(header, text="", font=("Segoe UI", 10, "bold"), bg=PRIMARY, fg="#a7f3d0")
        self.lbl_session.pack(side="right")

    def _setup_tabs(self):
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=14, pady=12)
        self.tab_opac = tk.Frame(self.notebook, bg=BG_MAIN)
        self.tab_catalog_mgr = tk.Frame(self.notebook, bg=BG_MAIN)
        self.tab_user_mgr = tk.Frame(self.notebook, bg=BG_MAIN)
        self.notebook.add(self.tab_opac, text="Search catalog (OPAC)")
        self.notebook.add(self.tab_catalog_mgr, text="Titles & copies")
        self.notebook.add(self.tab_user_mgr, text="Users & roles")
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        self._build_opac_tab()
        self._build_catalog_manager_tab()
        self._build_user_manager_tab()

    def _on_tab_changed(self, _e=None):
        idx = self.notebook.index(self.notebook.select())
        if idx == self.TAB_CATALOG:
            self._load_mgr_books()
        elif idx == self.TAB_USERS:
            self._load_users()

    @staticmethod
    def _btn(parent, text, cmd, color=ACCENT_GREEN, **kw):
        return tk.Button(parent, text=text, command=cmd, bg=color, fg="white", bd=0, padx=12, pady=4,
                         font=("Segoe UI", 9, "bold"), cursor="hand2", **kw)

    @staticmethod
    def _tree(parent, columns, height=14):
        box = tk.Frame(parent, bg="white")
        tree = ttk.Treeview(box, columns=[c[0] for c in columns], show="headings", height=height,
                            selectmode="browse")
        for key, text, width, anchor in columns:
            tree.heading(key, text=text)
            tree.column(key, width=width, minwidth=40, anchor=anchor, stretch=anchor == "w")
        ys = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=ys.set)
        tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        return box, tree

    def _error(self, title, exc):
        messagebox.showerror(title, str(exc))

    # ==================================================================
    # TAB 1: OPAC (UC-01, UC-02)
    # ==================================================================
    def _build_opac_tab(self):
        bar = tk.Frame(self.tab_opac, bg="white", padx=10, pady=10, bd=1, relief="groove")
        bar.pack(fill="x", padx=10, pady=8)

        def lbl(text, row, col):
            tk.Label(bar, text=text, bg="white", font=("Segoe UI", 9, "bold")).grid(
                row=row, column=col, padx=4, pady=2, sticky="w")

        lbl("Keyword:", 0, 0)
        self.ent_opac_kw = tk.Entry(bar, width=40)
        self.ent_opac_kw.grid(row=0, column=1, columnspan=3, padx=4, sticky="w")
        self.ent_opac_kw.bind("<Return>", lambda e: self._search_opac(reset_page=True))
        tk.Label(bar, text="(title, author, ISBN or category)", bg="white", fg=MUTED,
                 font=("Segoe UI", 8)).grid(row=0, column=4, columnspan=3, sticky="w")
        self._btn(bar, "🔍 Search", lambda: self._search_opac(reset_page=True)).grid(row=0, column=7, padx=6)
        lbl("Category:", 1, 0)
        self.cmb_opac_cat = ttk.Combobox(bar, state="readonly", width=22)
        self.cmb_opac_cat.grid(row=1, column=1, padx=4, sticky="w")
        lbl("Year:", 1, 2)
        self.ent_opac_year = tk.Entry(bar, width=6)
        self.ent_opac_year.grid(row=1, column=3, padx=4, sticky="w")
        lbl("Sort by:", 1, 4)
        self.cmb_opac_sort = ttk.Combobox(bar, state="readonly", width=12, values=list(SORT_OPTIONS))
        self.cmb_opac_sort.current(0)
        self.cmb_opac_sort.grid(row=1, column=5, padx=4, sticky="w")
        self.cmb_opac_dir = ttk.Combobox(bar, state="readonly", width=6, values=["Asc", "Desc"])
        self.cmb_opac_dir.current(0)
        self.cmb_opac_dir.grid(row=1, column=6, padx=4, sticky="w")
        for cmb in (self.cmb_opac_cat, self.cmb_opac_sort, self.cmb_opac_dir):
            cmb.bind("<<ComboboxSelected>>", lambda e: self._search_opac(reset_page=True))

        cols = [("isbn", "ISBN", 120, "center"), ("title", "Title", 280, "w"), ("author", "Author", 180, "w"),
                ("category", "Category", 150, "w"), ("year", "Year", 60, "center"),
                ("avail", "Available / Total", 110, "center")]
        box, self.tree_opac = self._tree(self.tab_opac, cols, height=16)
        box.pack(fill="both", expand=True, padx=10)
        self.tree_opac.bind("<Double-1>", lambda e: self._show_book_details())
        self.tree_opac.bind("<<TreeviewSelect>>", self._on_opac_select)
        self.tree_opac.tag_configure("none", foreground=ACCENT_RED)

        foot = tk.Frame(self.tab_opac, bg=BG_MAIN)
        foot.pack(fill="x", padx=10, pady=8)
        self.lbl_opac_info = tk.Label(foot, text="", bg=BG_MAIN, fg=MUTED, font=("Segoe UI", 9))
        self.lbl_opac_info.pack(side="left")
        self.btn_reserve = self._btn(foot, "🔖 Reserve Book", self._reserve_selected, ACCENT_BLUE, state="disabled")
        self.btn_reserve.pack(side="right", padx=4)
        self._btn(foot, "View details", self._show_book_details, PRIMARY).pack(side="right", padx=4)
        self._btn(foot, "Next ▶", lambda: self._change_opac_page(1), "#6b7280").pack(side="right", padx=4)
        self._btn(foot, "◀ Previous", lambda: self._change_opac_page(-1), "#6b7280").pack(side="right", padx=4)

    def _load_categories(self):
        try:
            self._categories = self.catalog_service.get_categories() if self.catalog_service else []
        except Exception as exc:
            self._categories = []
            print("Failed to load categories:", exc)
        self.cmb_opac_cat["values"] = ["All"] + [name for _, name in self._categories]
        self.cmb_opac_cat.current(0)
        if hasattr(self, "cmb_book_cat"):
            self.cmb_book_cat["values"] = [name for _, name in self._categories]

    def _change_opac_page(self, delta):
        pages = max(1, -(-self._opac_total // PAGE_SIZE))
        new_page = min(max(1, self._opac_page + delta), pages)
        if new_page != self._opac_page:
            self._opac_page = new_page
            self._search_opac()

    def _search_opac(self, reset_page: bool = False):
        if reset_page:
            self._opac_page = 1
        self.tree_opac.delete(*self.tree_opac.get_children())
        self.btn_reserve.config(state="disabled")
        if not self.catalog_service:
            return
        try:
            cat_idx = self.cmb_opac_cat.current()
            category_id = self._categories[cat_idx - 1][0] if cat_idx > 0 else None
            books, total = self.catalog_service.browse_or_search(
                keyword=self.ent_opac_kw.get().strip() or None,
                category_id=category_id,
                publication_year=_parse_year(self.ent_opac_year.get()),
                sort_by=SORT_OPTIONS.get(self.cmb_opac_sort.get(), "title"),
                sort_dir="DESC" if self.cmb_opac_dir.get() == "Desc" else "ASC",
                page=self._opac_page,
                page_size=PAGE_SIZE,
            )
        except Exception as exc:
            self._error("Search failed", exc)
            return

        self._opac_total = total
        for b in books:
            self.tree_opac.insert("", tk.END, iid=str(b.book_id), tags=("none",) if b.available_copies == 0 else (),
                                  values=(b.isbn, b.title, b.author_names or "", b.category_name or "",
                                          b.publication_year or "", f"{b.available_copies} / {b.total_copies}"))
        if total == 0:
            self.lbl_opac_info.config(text="No matching books found in the catalog. Try broader search criteria.",
                                      fg=ACCENT_RED)
        else:
            pages = max(1, -(-total // PAGE_SIZE))
            self.lbl_opac_info.config(text=f"{total} title(s) · Page {self._opac_page}/{pages}"
                                      " · Double-click a row for details", fg=MUTED)

    def _on_opac_select(self, _e=None):
        sel = self.tree_opac.selection()
        if not sel:
            self.btn_reserve.config(state="disabled")
            return
        avail = str(self.tree_opac.item(sel[0])["values"][5]).split("/")[0].strip()
        self.btn_reserve.config(state="normal" if avail == "0" else "disabled")

    def _show_book_details(self):
        sel = self.tree_opac.selection()
        if not sel:
            messagebox.showinfo("Book details", "Select a title first.")
            return
        try:
            book = self.catalog_service.get_book_details(int(sel[0]))
        except Exception as exc:
            self._error("Could not load details", exc)
            return
        if not book:
            return

        win = tk.Toplevel(self)
        win.title(book.title)
        win.geometry("640x460")
        win.configure(bg="white")
        info = tk.Frame(win, bg="white", padx=16, pady=12)
        info.pack(fill="x")
        tk.Label(info, text=book.title, font=("Segoe UI", 14, "bold"), bg="white", fg=PRIMARY,
                 wraplength=600, justify="left").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        rows = [("ISBN", book.isbn), ("Author(s)", book.author_names or "—"), ("Category", book.category_name or "—"),
                ("Publisher", book.publisher_name or "—"), ("Year", book.publication_year or "—"),
                ("Cover price", f"{float(book.cover_price):,.0f} VND"),
                ("Availability", f"{book.available_copies} of {book.total_copies} copies on the shelf")]
        for i, (k, v) in enumerate(rows, start=1):
            tk.Label(info, text=k + ":", font=("Segoe UI", 9, "bold"), bg="white").grid(row=i, column=0, sticky="w")
            tk.Label(info, text=str(v), font=("Segoe UI", 9), bg="white").grid(row=i, column=1, sticky="w", padx=8)
        tk.Label(info, text=book.summary or "", font=("Segoe UI", 9, "italic"), bg="white", fg=MUTED,
                 wraplength=600, justify="left").grid(row=len(rows) + 1, column=0, columnspan=2, sticky="w", pady=6)

        cols = [("barcode", "Barcode", 110, "center"), ("loc", "Location (Floor - Zone - Shelf)", 260, "w"),
                ("status", "Status", 120, "center")]
        box, tree = self._tree(win, cols, height=6)
        box.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        for c in book.copies:
            tree.insert("", tk.END, values=(c.barcode, c.full_location, c.status))

    def _reserve_selected(self):
        sel = self.tree_opac.selection()
        if not sel or not self.circ_service:
            return
        isbn = str(self.tree_opac.item(sel[0])["values"][0])
        user = self.current_user
        if user is not None and user.role == "MEMBER":
            member_ref = user.user_id
        else:
            member_ref = simpledialog.askstring("Reserve book", "Card number of the member making the reservation:", parent=self)
            if not member_ref:
                return
        try:
            res = self.circ_service.reserve_book(member_ref, isbn)
            messagebox.showinfo("Reservation placed",
                                f"'{res['title']}' has been reserved.\nQueue position: {res['queue_position']}")
        except Exception as exc:
            self._error("Reservation failed", exc)

    # ==================================================================
    # TAB 2: BOOK TITLES & PHYSICAL COPIES (UC-03)
    # ==================================================================
    def _build_catalog_manager_tab(self):
        tab = self.tab_catalog_mgr
        tab.columnconfigure(0, weight=3)
        tab.columnconfigure(1, weight=2)
        tab.rowconfigure(1, weight=1)
        tab.rowconfigure(3, weight=1)

        # --- Title list ---
        top = tk.Frame(tab, bg=BG_MAIN)
        top.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 4))
        tk.Label(top, text="Titles", font=("Segoe UI", 11, "bold"), bg=BG_MAIN, fg=PRIMARY).pack(side="left")
        self.ent_mgr_kw = tk.Entry(top, width=24)
        self.ent_mgr_kw.pack(side="left", padx=8)
        self.ent_mgr_kw.bind("<Return>", lambda e: self._load_mgr_books())
        self._btn(top, "Filter", self._load_mgr_books).pack(side="left")

        cols = [("id", "ID", 40, "center"), ("isbn", "ISBN", 115, "center"), ("title", "Title", 180, "w"),
                ("author", "Author", 120, "w"), ("year", "Year", 50, "center"), ("copies", "Avail/Total", 75, "center")]
        box, self.tree_cat_mgr = self._tree(tab, cols, height=12)
        box.grid(row=1, column=0, sticky="nsew", padx=10)
        self.tree_cat_mgr.bind("<<TreeviewSelect>>", self._on_mgr_book_select)

        # --- Title form ---
        form = tk.LabelFrame(tab, text=" Title details ", bg="white", font=("Segoe UI", 10, "bold"),
                             padx=10, pady=8)
        form.grid(row=0, column=1, rowspan=2, sticky="nsew", padx=10, pady=(10, 0))
        self.book_fields = {}
        specs = [("isbn", "ISBN *"), ("title", "Title *"), ("authors", "Authors (comma separated)"),
                 ("category", "Category"), ("publisher", "Publisher"), ("year", "Publication year"),
                 ("price", "Cover price (VND)")]
        for i, (key, label) in enumerate(specs):
            tk.Label(form, text=label, bg="white", font=("Segoe UI", 9)).grid(row=i, column=0, sticky="w", pady=2)
            if key == "category":
                w = ttk.Combobox(form, width=30)
                self.cmb_book_cat = w
            else:
                w = tk.Entry(form, width=33)
            w.grid(row=i, column=1, sticky="ew", pady=2)
            self.book_fields[key] = w
        tk.Label(form, text="Summary", bg="white", font=("Segoe UI", 9)).grid(row=len(specs), column=0, sticky="nw")
        self.txt_summary = tk.Text(form, width=33, height=4, font=("Segoe UI", 9))
        self.txt_summary.grid(row=len(specs), column=1, sticky="ew", pady=2)
        btns = tk.Frame(form, bg="white")
        btns.grid(row=len(specs) + 1, column=0, columnspan=2, pady=(8, 0))
        self._btn(btns, "＋ New", self._clear_book_form, "#6b7280").pack(side="left", padx=3)
        self._btn(btns, "💾 Save", self._save_book).pack(side="left", padx=3)
        self._btn(btns, "🗑 Soft delete", self._soft_delete_book, ACCENT_RED).pack(side="left", padx=3)

        # --- Physical copies ---
        tk.Label(tab, text="Physical copies of the selected title", font=("Segoe UI", 11, "bold"),
                 bg=BG_MAIN, fg=PRIMARY).grid(row=2, column=0, sticky="w", padx=10, pady=(10, 4))
        cols = [("id", "ID", 45, "center"), ("barcode", "Barcode", 110, "center"), ("floor", "Floor", 60, "center"),
                ("zone", "Zone", 60, "center"), ("shelf", "Shelf", 70, "center"), ("status", "Status", 100, "center")]
        box, self.tree_copies = self._tree(tab, cols, height=6)
        box.grid(row=3, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self.tree_copies.bind("<<TreeviewSelect>>", self._on_copy_select)

        cform = tk.LabelFrame(tab, text=" Copy ", bg="white", font=("Segoe UI", 10, "bold"), padx=10, pady=8)
        cform.grid(row=2, column=1, rowspan=2, sticky="nsew", padx=10, pady=(10, 10))
        self.copy_fields = {}
        for i, (key, label) in enumerate([("barcode", "Barcode *"), ("floor", "Floor"), ("zone", "Zone"),
                                          ("shelf", "Shelf")]):
            tk.Label(cform, text=label, bg="white", font=("Segoe UI", 9)).grid(row=i, column=0, sticky="w", pady=2)
            e = tk.Entry(cform, width=22)
            e.grid(row=i, column=1, sticky="ew", pady=2)
            self.copy_fields[key] = e
        tk.Label(cform, text="Status", bg="white", font=("Segoe UI", 9)).grid(row=4, column=0, sticky="w")
        self.cmb_copy_status = ttk.Combobox(cform, state="readonly", width=19,
                                            values=["AVAILABLE", "DAMAGED", "LOST"])
        self.cmb_copy_status.current(0)
        self.cmb_copy_status.grid(row=4, column=1, sticky="ew", pady=2)
        cb = tk.Frame(cform, bg="white")
        cb.grid(row=5, column=0, columnspan=2, pady=(8, 0))
        self._btn(cb, "＋ Add copy", self._add_copy).pack(side="left", padx=3)
        self._btn(cb, "💾 Update", self._update_copy, ACCENT_BLUE).pack(side="left", padx=3)

    def _load_mgr_books(self):
        if not self.catalog_service or self._role() not in ("LIBRARIAN", "ADMIN"):
            return
        self._load_categories()
        self.tree_cat_mgr.delete(*self.tree_cat_mgr.get_children())
        try:
            books, _ = self.catalog_service.browse_or_search(
                keyword=self.ent_mgr_kw.get().strip() or None, page=1, page_size=500)
        except Exception as exc:
            self._error("Could not load the catalog", exc)
            return
        for b in books:
            self.tree_cat_mgr.insert("", tk.END, iid=str(b.book_id), values=(
                b.book_id, b.isbn, b.title, b.author_names or "", b.publication_year or "",
                f"{b.available_copies}/{b.total_copies}"))
        if self._selected_book_id and self.tree_cat_mgr.exists(str(self._selected_book_id)):
            self.tree_cat_mgr.selection_set(str(self._selected_book_id))

    def _on_mgr_book_select(self, _e=None):
        sel = self.tree_cat_mgr.selection()
        if not sel:
            return
        try:
            book = self.catalog_service.get_book_details(int(sel[0]))
        except Exception as exc:
            self._error("Could not load the title", exc)
            return
        if not book:
            return
        self._selected_book_id = book.book_id
        values = {"isbn": book.isbn, "title": book.title, "authors": book.author_names or "",
                  "category": book.category_name or "", "publisher": book.publisher_name or "",
                  "year": book.publication_year or "", "price": f"{float(book.cover_price):.0f}"}
        for k, w in self.book_fields.items():
            w.delete(0, tk.END)
            w.insert(0, str(values[k]))
        self.txt_summary.delete("1.0", tk.END)
        self.txt_summary.insert("1.0", book.summary or "")
        self._fill_copies(book.copies)

    def _fill_copies(self, copies):
        self._selected_copy_id = None
        self.tree_copies.delete(*self.tree_copies.get_children())
        for c in copies:
            self.tree_copies.insert("", tk.END, iid=str(c.copy_id), values=(
                c.copy_id, c.barcode, c.floor or "", c.zone or "", c.shelf or "", c.status))

    def _reload_selected_book(self):
        if self._selected_book_id:
            book = self.catalog_service.get_book_details(self._selected_book_id)
            self._fill_copies(book.copies if book else [])
        self._load_mgr_books()

    def _clear_book_form(self):
        self._selected_book_id = None
        for w in self.book_fields.values():
            w.delete(0, tk.END)
        self.txt_summary.delete("1.0", tk.END)
        self.tree_cat_mgr.selection_remove(*self.tree_cat_mgr.selection())
        self._fill_copies([])
        self.book_fields["isbn"].focus_set()

    def _save_book(self):
        f = {k: w.get().strip() for k, w in self.book_fields.items()}
        try:
            price = Decimal(f["price"].replace(",", "")) if f["price"] else Decimal("0")
        except Exception:
            self._error("Invalid data", ValueError("Cover price must be a number."))
            return
        try:
            kwargs = dict(actor=self.current_user, isbn=f["isbn"], title=f["title"], author_names_csv=f["authors"],
                          category_name=f["category"], publisher_name=f["publisher"],
                          publication_year=_parse_year(f["year"]), cover_price=price,
                          summary=self.txt_summary.get("1.0", tk.END).strip())
            if self._selected_book_id:
                self.catalog_service.update_book_title(book_id=self._selected_book_id, **kwargs)
                messagebox.showinfo("Saved", "The title has been updated.")
            else:
                book = self.catalog_service.add_book_title(**kwargs)
                self._selected_book_id = book.book_id
                messagebox.showinfo("Added", f"Title #{book.book_id} added. Now add its physical copies below.")
            self._reload_selected_book()
        except Exception as exc:
            self._error("Saving the title failed", exc)

    def _soft_delete_book(self):
        if not self._selected_book_id:
            messagebox.showwarning("Soft delete", "Select a title first.")
            return
        if not messagebox.askyesno("Soft delete", "Hide this title from the catalog? Its loan history is kept."):
            return
        try:
            self.catalog_service.soft_delete_book_title(self.current_user, self._selected_book_id)
            self._clear_book_form()
            self._load_mgr_books()
        except Exception as exc:
            self._error("Cannot delete", exc)

    def _on_copy_select(self, _e=None):
        sel = self.tree_copies.selection()
        if not sel:
            return
        cid, barcode, floor, zone, shelf, status = self.tree_copies.item(sel[0])["values"]
        self._selected_copy_id = int(cid)
        for key, val in (("barcode", barcode), ("floor", floor), ("zone", zone), ("shelf", shelf)):
            self.copy_fields[key].delete(0, tk.END)
            self.copy_fields[key].insert(0, str(val))
        self.cmb_copy_status.set(status)

    def _add_copy(self):
        if not self._selected_book_id:
            messagebox.showwarning("Add copy", "Select or save a title first.")
            return
        f = {k: w.get().strip() for k, w in self.copy_fields.items()}
        try:
            self.catalog_service.add_physical_copy(self.current_user, self._selected_book_id, f["barcode"],
                                                   zone=f["zone"], shelf=f["shelf"], floor=f["floor"])
            self.copy_fields["barcode"].delete(0, tk.END)
            self._reload_selected_book()
        except Exception as exc:
            self._error("Adding the copy failed", exc)

    def _update_copy(self):
        if not self._selected_copy_id:
            messagebox.showwarning("Update copy", "Select a copy in the table.")
            return
        f = {k: w.get().strip() for k, w in self.copy_fields.items()}
        try:
            self.catalog_service.update_physical_copy(self.current_user, self._selected_copy_id, f["zone"],
                                                      f["shelf"], f["floor"], self.cmb_copy_status.get())
            self._reload_selected_book()
        except Exception as exc:
            self._error("Updating the copy failed", exc)

    # ==================================================================
    # TAB 3: USER MANAGEMENT (UC-12)
    # ==================================================================
    def _build_user_manager_tab(self):
        tab = self.tab_user_mgr
        tab.columnconfigure(0, weight=3)
        tab.columnconfigure(1, weight=1)
        tab.rowconfigure(1, weight=1)

        bar = tk.Frame(tab, bg=BG_MAIN)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(10, 4))
        tk.Label(bar, text="Role:", bg=BG_MAIN, font=("Segoe UI", 9, "bold")).pack(side="left")
        self.cmb_user_role = ttk.Combobox(bar, state="readonly", width=11,
                                          values=["ALL", "MEMBER", "LIBRARIAN", "ADMIN"])
        self.cmb_user_role.current(0)
        self.cmb_user_role.pack(side="left", padx=4)
        tk.Label(bar, text="Status:", bg=BG_MAIN, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(8, 0))
        self.cmb_user_status = ttk.Combobox(bar, state="readonly", width=9,
                                            values=["ALL", "ACTIVE", "LOCKED", "EXPIRED"])
        self.cmb_user_status.current(0)
        self.cmb_user_status.pack(side="left", padx=4)
        tk.Label(bar, text="Search:", bg=BG_MAIN, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(8, 0))
        self.ent_user_kw = tk.Entry(bar, width=22)
        self.ent_user_kw.pack(side="left", padx=4)
        self.ent_user_kw.bind("<Return>", lambda e: self._load_users(reset_page=True))
        self._btn(bar, "Filter", lambda: self._load_users(reset_page=True)).pack(side="left", padx=4)
        self._btn(bar, "＋ Create account", self._open_create_user, ACCENT_BLUE).pack(side="right")

        cols = [("id", "ID", 45, "center"), ("card", "Card no.", 130, "center"), ("name", "Full name", 160, "w"),
                ("email", "E-mail", 170, "w"), ("role", "Role", 90, "center"), ("status", "Status", 80, "center"),
                ("expiry", "Card expiry", 95, "center")]
        box, self.tree_users = self._tree(tab, cols, height=16)
        box.grid(row=1, column=0, sticky="nsew", padx=10)
        self.tree_users.bind("<<TreeviewSelect>>", self._on_user_select)
        self.tree_users.tag_configure("locked", foreground=ACCENT_RED)

        pager = tk.Frame(tab, bg=BG_MAIN)
        pager.grid(row=2, column=0, sticky="ew", padx=10, pady=6)
        self.lbl_user_page = tk.Label(pager, text="", bg=BG_MAIN, fg=MUTED, font=("Segoe UI", 9))
        self.lbl_user_page.pack(side="left")
        self._btn(pager, "Next ▶", lambda: self._change_user_page(1), "#6b7280").pack(side="right", padx=4)
        self._btn(pager, "◀ Previous", lambda: self._change_user_page(-1), "#6b7280").pack(side="right", padx=4)

        form = tk.LabelFrame(tab, text=" Role & status ", bg="white", font=("Segoe UI", 10, "bold"),
                             padx=10, pady=8)
        form.grid(row=1, column=1, sticky="new", padx=10)
        self.lbl_user_selected = tk.Label(form, text="No user selected", bg="white", fg=MUTED,
                                          font=("Segoe UI", 9, "italic"), wraplength=220, justify="left")
        self.lbl_user_selected.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        tk.Label(form, text="Role", bg="white").grid(row=1, column=0, sticky="w")
        self.cmb_edit_role = ttk.Combobox(form, state="readonly", width=14, values=["MEMBER", "LIBRARIAN", "ADMIN"])
        self.cmb_edit_role.grid(row=1, column=1, pady=2)
        tk.Label(form, text="Status", bg="white").grid(row=2, column=0, sticky="w")
        self.cmb_edit_status = ttk.Combobox(form, state="readonly", width=14, values=["ACTIVE", "LOCKED", "EXPIRED"])
        self.cmb_edit_status.grid(row=2, column=1, pady=2)
        tk.Label(form, text="Card expiry\n(dd/mm/yyyy)", bg="white", justify="left").grid(row=3, column=0, sticky="w")
        self.ent_edit_expiry = tk.Entry(form, width=16)
        self.ent_edit_expiry.grid(row=3, column=1, pady=2)
        self._btn(form, "+1 year", self._extend_expiry_one_year, "#6b7280").grid(row=4, column=1, sticky="e", pady=2)
        self._btn(form, "💾 Save changes", self._save_user_access).grid(row=5, column=0, columnspan=2, pady=(8, 0))

    def _change_user_page(self, delta):
        pages = max(1, -(-self._user_total // PAGE_SIZE))
        new_page = min(max(1, self._user_page + delta), pages)
        if new_page != self._user_page:
            self._user_page = new_page
            self._load_users()

    def _load_users(self, reset_page: bool = False):
        if not self.user_service or self._role() != "ADMIN":
            return
        if reset_page:
            self._user_page = 1
        self.tree_users.delete(*self.tree_users.get_children())
        try:
            users, total = self.user_service.list_users(
                self.current_user, role_filter=self.cmb_user_role.get(), status_filter=self.cmb_user_status.get(),
                keyword=self.ent_user_kw.get().strip(), page=self._user_page, page_size=PAGE_SIZE)
        except Exception as exc:
            self._error("Could not load users", exc)
            return
        self._user_total = total
        for u in users:
            self.tree_users.insert("", tk.END, iid=str(u.user_id), tags=("locked",) if u.status != "ACTIVE" else (),
                                   values=(u.user_id, u.card_number, u.full_name, u.email, u.role, u.status,
                                           _fmt_date(u.membership_expiry_date)))
        pages = max(1, -(-total // PAGE_SIZE))
        self.lbl_user_page.config(text=f"{total} user(s) · Page {self._user_page}/{pages}")

    def _on_user_select(self, _e=None):
        sel = self.tree_users.selection()
        if not sel:
            return
        uid, card, name, email, role, status, expiry = self.tree_users.item(sel[0])["values"]
        self._selected_user_id = int(uid)
        self.lbl_user_selected.config(text=f"{name}\n{card} · {email}", fg=PRIMARY)
        self.cmb_edit_role.set(role)
        self.cmb_edit_status.set(status)
        self.ent_edit_expiry.delete(0, tk.END)
        self.ent_edit_expiry.insert(0, expiry)

    def _extend_expiry_one_year(self):
        try:
            base = _parse_date(self.ent_edit_expiry.get()) or date.today()
        except ValueError:
            base = date.today()
        base = max(base, date.today())
        try:
            new = base.replace(year=base.year + 1)
        except ValueError:  # 29/02
            new = base + timedelta(days=365)
        self.ent_edit_expiry.delete(0, tk.END)
        self.ent_edit_expiry.insert(0, new.strftime("%d/%m/%Y"))

    def _save_user_access(self):
        if not self._selected_user_id:
            messagebox.showwarning("Role & status", "Select a user first.")
            return
        try:
            self.user_service.update_user_access(
                self.current_user, self._selected_user_id, self.cmb_edit_role.get(), self.cmb_edit_status.get(),
                _parse_date(self.ent_edit_expiry.get()))
            messagebox.showinfo("Saved", "The account has been updated.")
            self._load_users()
            if self.tree_users.exists(str(self._selected_user_id)):
                self.tree_users.selection_set(str(self._selected_user_id))
        except Exception as exc:
            self._error("Update failed", exc)

    def _open_create_user(self):
        win = tk.Toplevel(self)
        win.title("Create account")
        win.configure(bg="white", padx=16, pady=12)
        win.transient(self.winfo_toplevel())
        fields = {}
        specs = [("full_name", "Full name *"), ("email", "E-mail *"), ("password", "Password * (≥ 6 chars)"),
                 ("identity_number", "ID / Student no. *"), ("phone", "Phone"), ("address", "Address")]
        for i, (key, label) in enumerate(specs):
            tk.Label(win, text=label, bg="white").grid(row=i, column=0, sticky="w", pady=3)
            e = tk.Entry(win, width=32, show="•" if key == "password" else "")
            e.grid(row=i, column=1, pady=3)
            fields[key] = e
        tk.Label(win, text="Role", bg="white").grid(row=len(specs), column=0, sticky="w")
        cmb = ttk.Combobox(win, state="readonly", width=29, values=["MEMBER", "LIBRARIAN", "ADMIN"])
        cmb.current(0)
        cmb.grid(row=len(specs), column=1, pady=3)

        def submit():
            try:
                u = self.user_service.create_staff_or_member(
                    self.current_user, role=cmb.get(), **{k: e.get() for k, e in fields.items()})
                messagebox.showinfo("Account created", f"{u.role} account created\nCard number: {u.card_number}", parent=win)
                win.destroy()
                self._load_users(reset_page=True)
            except Exception as exc:
                messagebox.showerror("Account creation failed", str(exc), parent=win)

        self._btn(win, "Create account", submit).grid(row=len(specs) + 1, column=0, columnspan=2, pady=(10, 0))
