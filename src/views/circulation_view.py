"""Circulation desk (SCR-03, SCR-04): check-out, check-in, renewal, FIFO reservations.

The view only calls CirculationService; it contains no SQL.
"""
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Callable, Optional

from src.services.circulation_service import CirculationService

PRIMARY = "#1a362f"
MUTED = "#5a6b65"
OK_BG, OK_FG = "#dcfce7", "#166534"
ERR_BG, ERR_FG = "#fee2e2", "#991b1b"


def _fmt_dt(value, with_time: bool = False) -> str:
    if value is None:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%d/%m/%Y %H:%M" if with_time else "%d/%m/%Y")
    return str(value)


class CirculationView(tk.Frame):
    def __init__(
        self,
        parent=None,
        service: Optional[CirculationService] = None,
        bg_color: str = "#f4f7f6",
        current_user_provider: Optional[Callable[[], object]] = None,
        auth_service=None,
    ):
        self._standalone = parent is None
        if self._standalone:
            root = tk.Tk()
            root.title("Circulation & FIFO Reservation - LMS")
            root.geometry("1280x800")
            parent = root
            self._root = root

        super().__init__(parent, bg=bg_color)
        self.bg_color = bg_color
        self.service = service or CirculationService()
        self._current_user_provider = current_user_provider
        self.auth_service = auth_service
        self._checkout_member = None      # member verified at the check-out desk
        self._checkout_barcodes = []      # barcodes scanned in this check-out session

        self._build_ui()
        self.refresh_tables()

    # ------------------------------------------------------------------
    # Current user (librarian) from the login session; manual ID only in standalone mode
    # ------------------------------------------------------------------
    def _librarian_id(self) -> Optional[int]:
        user = self._current_user_provider() if self._current_user_provider else None
        if user is not None and getattr(user, "user_id", None):
            return int(user.user_id)
        raw = self.ent_librarian.get().strip()
        return int(raw) if raw.isdigit() else None

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------
    def _build_ui(self):
        header = tk.Frame(self, bg=self.bg_color)
        header.pack(fill=tk.X, padx=24, pady=(18, 10))
        box = tk.Frame(header, bg=self.bg_color)
        box.pack(side=tk.LEFT)
        tk.Label(box, text="Circulation & FIFO Reservation Desk", font=("Segoe UI", 18, "bold"),
                 bg=self.bg_color, fg=PRIMARY).pack(anchor="w")
        tk.Label(box, text="Check-out (UC-08) · Check-in (UC-09) · Renew (UC-10) · Reserve (UC-11)",
                 font=("Segoe UI", 10), bg=self.bg_color, fg=MUTED).pack(anchor="w")

        right = tk.Frame(header, bg=self.bg_color)
        right.pack(side=tk.RIGHT)
        self._lib_box = tk.Frame(right, bg=self.bg_color)
        self._lib_box.pack(side=tk.LEFT, padx=(0, 12))
        tk.Label(self._lib_box, text="Librarian ID:", bg=self.bg_color, font=("Segoe UI", 10)).pack(side=tk.LEFT)
        self.ent_librarian = tk.Entry(self._lib_box, width=6, font=("Segoe UI", 10))
        self.ent_librarian.insert(0, "2")
        self.ent_librarian.pack(side=tk.LEFT, padx=4)
        if self._current_user_provider:
            self._lib_box.pack_forget()
        if self.auth_service:
            tk.Button(right, text="＋ Register member", font=("Segoe UI", 10, "bold"), bg="#2563eb", fg="white",
                      bd=0, padx=14, pady=8, cursor="hand2", command=self._open_register_member).pack(side=tk.LEFT, padx=(0, 8))
        tk.Button(right, text="↻ Refresh", font=("Segoe UI", 10, "bold"), bg=PRIMARY, fg="white",
                  bd=0, padx=14, pady=8, cursor="hand2", command=self.refresh_tables).pack(side=tk.LEFT)

        kpi = tk.Frame(self, bg=self.bg_color)
        kpi.pack(fill=tk.X, padx=24, pady=(4, 12))
        self.lbl_active_loans = self._kpi(kpi, "Active Loans", 0, dark=True)
        self.lbl_overdue = self._kpi(kpi, "Overdue", 1)
        self.lbl_waiting_queue = self._kpi(kpi, "FIFO Waiting", 2)
        self.lbl_ready_holds = self._kpi(kpi, "Ready Holds", 3)

        nb_frame = tk.Frame(self, bg="white", highlightbackground="#dce3e0", highlightthickness=1)
        nb_frame.pack(fill=tk.X, padx=24, pady=(0, 10))
        ttk.Style().configure("Circ.TNotebook.Tab", font=("Segoe UI", 10, "bold"), padding=[14, 8])
        self.notebook = ttk.Notebook(nb_frame, style="Circ.TNotebook")
        self.notebook.pack(fill=tk.X, padx=10, pady=8)
        self._build_checkout_tab()
        self._build_checkin_tab()
        self._build_renew_tab()
        self._build_reserve_tab()

        self.status_var = tk.StringVar(value="Ready.")
        self.status_bar = tk.Label(self, textvariable=self.status_var, font=("Segoe UI", 10, "bold"),
                                   bg="#e6efec", fg=PRIMARY, anchor="w", padx=14, pady=8)
        self.status_bar.pack(fill=tk.X, padx=24, pady=(0, 10))

        tables = tk.Frame(self, bg=self.bg_color)
        tables.pack(fill=tk.BOTH, expand=True, padx=24, pady=(0, 18))
        tables.columnconfigure(0, weight=3)
        tables.columnconfigure(1, weight=2)
        tables.rowconfigure(0, weight=1)

        self.loans_tree = self._table(
            tables, 0, "Active Loans",
            [("loan_id", "Loan", 45), ("card", "Card", 105), ("member", "Member", 120),
             ("title", "Title", 130), ("barcode", "Barcode", 70), ("due", "Due", 80),
             ("renew", "Renew", 48), ("status", "Status", 80)],
        )
        self.loans_tree.bind("<<TreeviewSelect>>", self._on_loan_selected)
        self.loans_tree.tag_configure("overdue", foreground="#dc2626")

        self.res_tree = self._table(
            tables, 1, "FIFO Reservation Queue",
            [("res_id", "Res", 40), ("title", "Title", 110), ("card", "Card", 105),
             ("date", "Reserved", 115), ("hold", "Hold until", 115), ("status", "Status", 125)],
        )
        self.res_tree.tag_configure("ready", foreground="#166534")

    def _kpi(self, parent, label, col, dark=False):
        bg, fg = (PRIMARY, "white") if dark else ("white", PRIMARY)
        card = tk.Frame(parent, bg=bg, highlightbackground="#dce3e0", highlightthickness=1, padx=16, pady=10)
        card.grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 8, 0))
        parent.columnconfigure(col, weight=1)
        tk.Label(card, text=label, font=("Segoe UI", 9, "bold"), bg=bg,
                 fg="#c7ddd6" if dark else MUTED).pack(anchor="w")
        val = tk.Label(card, text="0", font=("Segoe UI", 16, "bold"), bg=bg, fg=fg)
        val.pack(anchor="w")
        return val

    def _table(self, parent, col, title, columns):
        card = tk.Frame(parent, bg="white", highlightbackground="#dce3e0", highlightthickness=1)
        card.grid(row=0, column=col, sticky="nsew", padx=(0, 8) if col == 0 else (8, 0))
        tk.Label(card, text=title, font=("Segoe UI", 11, "bold"), bg="white", fg=PRIMARY).pack(
            anchor="w", padx=12, pady=(10, 6))
        body = tk.Frame(card, bg="white")
        body.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 12))
        tree = ttk.Treeview(body, columns=[c[0] for c in columns], show="headings", height=9)
        for key, text, width in columns:
            tree.heading(key, text=text)
            tree.column(key, width=width, minwidth=width, stretch=key == "title",
                        anchor="w" if key in ("member", "title") else "center")
        xscroll = ttk.Scrollbar(body, orient="horizontal", command=tree.xview)
        yscroll = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        tree.configure(xscrollcommand=xscroll.set, yscrollcommand=yscroll.set)
        tree.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll.grid(row=1, column=0, sticky="ew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        return tree

    def _btn(self, parent, text, cmd, color=PRIMARY):
        return tk.Button(parent, text=text, font=("Segoe UI", 10, "bold"), bg=color, fg="white", bd=0,
                         padx=14, pady=6, cursor="hand2", command=cmd)

    # ---------------- Tab 1: Check-out ----------------
    def _build_checkout_tab(self):
        tab = tk.Frame(self.notebook, bg="white", padx=12, pady=10)
        self.notebook.add(tab, text="1. Check-out (UC-08)")

        row1 = tk.Frame(tab, bg="white")
        row1.pack(fill=tk.X)
        tk.Label(row1, text="Member card no.:", font=("Segoe UI", 10), bg="white").pack(side=tk.LEFT)
        self.ent_co_card = tk.Entry(row1, width=20, font=("Segoe UI", 10))
        self.ent_co_card.pack(side=tk.LEFT, padx=6)
        self.ent_co_card.bind("<Return>", lambda e: self.handle_verify_member())
        self._btn(row1, "Verify Card", self.handle_verify_member).pack(side=tk.LEFT)
        self.lbl_member_badge = tk.Label(row1, text="No member verified", font=("Segoe UI", 10, "bold"),
                                         bg="#f3f4f6", fg=MUTED, padx=10, pady=4)
        self.lbl_member_badge.pack(side=tk.LEFT, padx=12)

        row2 = tk.Frame(tab, bg="white")
        row2.pack(fill=tk.X, pady=(10, 0))
        tk.Label(row2, text="Copy barcode:", font=("Segoe UI", 10), bg="white").pack(side=tk.LEFT)
        self.ent_co_barcode = tk.Entry(row2, width=20, font=("Segoe UI", 10))
        self.ent_co_barcode.pack(side=tk.LEFT, padx=6)
        self.ent_co_barcode.bind("<Return>", lambda e: self.handle_add_barcode())
        self._btn(row2, "+ Add Copy", self.handle_add_barcode, "#2563eb").pack(side=tk.LEFT)
        self._btn(row2, "Clear list", self._clear_checkout_session, "#6b7280").pack(side=tk.LEFT, padx=6)
        self.lbl_co_list = tk.Label(row2, text="(no copies yet)", font=("Segoe UI", 10), bg="white", fg=MUTED)
        self.lbl_co_list.pack(side=tk.LEFT, padx=10)
        self._btn(row2, "Confirm Check-out", self.handle_checkout).pack(side=tk.RIGHT)

    # ---------------- Tab 2: Check-in ----------------
    def _build_checkin_tab(self):
        tab = tk.Frame(self.notebook, bg="white", padx=12, pady=10)
        self.notebook.add(tab, text="2. Check-in & FIFO (UC-09)")
        tk.Label(tab, text="Copy barcode:", font=("Segoe UI", 10), bg="white").grid(row=0, column=0)
        self.ent_ci_barcode = tk.Entry(tab, width=20, font=("Segoe UI", 10))
        self.ent_ci_barcode.grid(row=0, column=1, padx=(6, 18))
        self.ent_ci_barcode.bind("<Return>", lambda e: self.handle_checkin())

        tk.Label(tab, text="Condition:", font=("Segoe UI", 10), bg="white").grid(row=0, column=2)
        self.ci_condition = tk.StringVar(value="GOOD")
        for i, cond in enumerate(("GOOD", "DAMAGED", "LOST")):
            tk.Radiobutton(tab, text=cond, value=cond, variable=self.ci_condition, bg="white",
                           font=("Segoe UI", 10)).grid(row=0, column=3 + i, padx=4)
        self._btn(tab, "Check-in Book", self.handle_checkin).grid(row=0, column=6, padx=(18, 0))

    # ---------------- Tab 3: Renew ----------------
    def _build_renew_tab(self):
        tab = tk.Frame(self.notebook, bg="white", padx=12, pady=10)
        self.notebook.add(tab, text="3. Renew Loan (UC-10)")
        tk.Label(tab, text="Loan ID:", font=("Segoe UI", 10), bg="white").grid(row=0, column=0)
        self.ent_rn_loan = tk.Entry(tab, width=12, font=("Segoe UI", 10))
        self.ent_rn_loan.grid(row=0, column=1, padx=(6, 14))
        self._btn(tab, "Renew loan", self.handle_renew).grid(row=0, column=2)
        tk.Label(tab, text="Tip: select a row in Active Loans to fill in the Loan ID.",
                 font=("Segoe UI", 9), bg="white", fg=MUTED).grid(row=0, column=3, padx=14)

    # ---------------- Tab 4: Reserve ----------------
    def _build_reserve_tab(self):
        tab = tk.Frame(self.notebook, bg="white", padx=12, pady=10)
        self.notebook.add(tab, text="4. Reserve Book FIFO (UC-11)")
        tk.Label(tab, text="Member card no.:", font=("Segoe UI", 10), bg="white").grid(row=0, column=0)
        self.ent_rs_card = tk.Entry(tab, width=18, font=("Segoe UI", 10))
        self.ent_rs_card.grid(row=0, column=1, padx=(6, 14))
        tk.Label(tab, text="ISBN:", font=("Segoe UI", 10), bg="white").grid(row=0, column=2)
        self.ent_rs_isbn = tk.Entry(tab, width=20, font=("Segoe UI", 10))
        self.ent_rs_isbn.grid(row=0, column=3, padx=(6, 14))
        self._btn(tab, "Join FIFO Queue", self.handle_reserve).grid(row=0, column=4)
        self._btn(tab, "Cancel selected reservation", self.handle_cancel_reservation, "#dc2626").grid(
            row=0, column=5, padx=10)

    # ------------------------------------------------------------------
    # Feedback
    # ------------------------------------------------------------------
    def _ok(self, msg: str, popup_title: Optional[str] = None):
        self.status_var.set(msg)
        self.status_bar.config(bg=OK_BG, fg=OK_FG)
        if popup_title:
            messagebox.showinfo(popup_title, msg)

    def _err(self, title: str, exc: Exception):
        self.status_var.set(f"{title}: {exc}")
        self.status_bar.config(bg=ERR_BG, fg=ERR_FG)
        messagebox.showerror(title, str(exc))

    # ------------------------------------------------------------------
    # Handlers
    # ------------------------------------------------------------------
    def handle_verify_member(self):
        try:
            info = self.service.get_member_eligibility(self.ent_co_card.get().strip())
            self._checkout_member = info
            text = (f"{info['full_name']} · Loans {info['active_loans']}/{info['max_books']}"
                    f" · Unpaid {info['unpaid_fines']:,.0f} VND")
            if info["eligible"]:
                self.lbl_member_badge.config(text="✔ " + text, bg=OK_BG, fg=OK_FG)
                self.ent_co_barcode.focus_set()
            else:
                self.lbl_member_badge.config(text=f"✖ {text} — {info['reason']}", bg=ERR_BG, fg=ERR_FG)
        except Exception as exc:
            self._checkout_member = None
            self.lbl_member_badge.config(text="No member verified", bg="#f3f4f6", fg=MUTED)
            self._err("Card verification failed", exc)

    def handle_add_barcode(self):
        bc = self.ent_co_barcode.get().strip()
        if not bc:
            return
        if bc not in self._checkout_barcodes:
            self._checkout_barcodes.append(bc)
        self.ent_co_barcode.delete(0, tk.END)
        self.lbl_co_list.config(text=", ".join(self._checkout_barcodes), fg=PRIMARY)

    def _clear_checkout_session(self):
        self._checkout_barcodes = []
        self.lbl_co_list.config(text="(no copies yet)", fg=MUTED)

    def handle_checkout(self):
        try:
            if not self._checkout_member:
                raise ValueError("Please scan / verify the member card first.")
            self.handle_add_barcode()  # also take a barcode still in the input box
            res = self.service.checkout_books(
                self._checkout_member["card_number"], self._librarian_id(), self._checkout_barcodes)
            self._ok(f"Checked out {res['count']} book(s) to {res['member_name']} · "
                     f"Due: {_fmt_dt(res['due_date'])} · Loan ID: {', '.join(map(str, res['loan_ids']))}",
                     "Check-out")
            self._clear_checkout_session()
            self.handle_verify_member()
            self.refresh_tables()
        except Exception as exc:
            self._err("Check-out failed", exc)

    def handle_checkin(self):
        try:
            res = self.service.checkin_book(
                self.ent_ci_barcode.get().strip(), self.ci_condition.get(), self._librarian_id())
            parts = [f"Checked in · Loan #{res['loan_id']}", f"Copy → {res['next_copy_status']}"]
            if res["fine_amount"]:
                detail = ", ".join(f"{t}: {float(a):,.0f} VND" for t, a in res["fines"])
                parts.append(f"Fine {res['fine_amount']:,.0f} VND ({detail}) — collect it under 'Fine payments'")
            if res.get("reserved_for_member"):
                parts.append(f"Held for member #{res['reserved_for_member']} (FIFO)")
            self._ok(" · ".join(parts), "Check-in")
            self.ent_ci_barcode.delete(0, tk.END)
            self.ci_condition.set("GOOD")
            self.refresh_tables()
        except Exception as exc:
            self._err("Check-in failed", exc)

    def handle_renew(self):
        try:
            raw = self.ent_rn_loan.get().strip()
            if not raw.isdigit():
                raise ValueError("Loan ID must be a number.")
            res = self.service.renew_loan(int(raw))
            self._ok(f"Renewed · Loan #{res['loan_id']} · New due date: {_fmt_dt(res['new_due_date'])}"
                     f" · Renewal {res['renewal_count']}/{res['max_renewals']}", "Renew")
            self.refresh_tables()
        except Exception as exc:
            self._err("Renewal failed", exc)

    def handle_reserve(self):
        try:
            res = self.service.reserve_book(self.ent_rs_card.get().strip(), self.ent_rs_isbn.get().strip())
            self._ok(f"Reserved '{res['title']}' · Reservation #{res['reservation_id']}"
                     f" · Queue position: {res['queue_position']}", "Reserve")
            self.refresh_tables()
        except Exception as exc:
            self._err("Reservation failed", exc)

    def handle_cancel_reservation(self):
        sel = self.res_tree.selection()
        if not sel:
            messagebox.showwarning("Cancel reservation", "Select a row in the FIFO Reservation Queue.")
            return
        res_id = int(self.res_tree.item(sel[0])["values"][0])
        if not messagebox.askyesno("Cancel reservation", f"Cancel reservation #{res_id}?"):
            return
        try:
            res = self.service.cancel_reservation(res_id)
            extra = f" · Copy passed to member #{res['next_member_id']}" if res.get("next_member_id") else ""
            self._ok(f"Reservation #{res_id} cancelled{extra}")
            self.refresh_tables()
        except Exception as exc:
            self._err("Cancellation failed", exc)

    def _open_register_member(self):
        """UC-05: a librarian registers a new member at the desk, then the card is ready for check-out."""
        from src.views.auth_views import open_register_dialog

        def done(member):
            self.notebook.select(0)
            self.ent_co_card.delete(0, tk.END)
            self.ent_co_card.insert(0, member.card_number)
            self.handle_verify_member()

        open_register_dialog(self, self.auth_service, on_done=done, self_service=False)

    def _on_loan_selected(self, _event=None):
        sel = self.loans_tree.selection()
        if sel:
            self.ent_rn_loan.delete(0, tk.END)
            self.ent_rn_loan.insert(0, str(self.loans_tree.item(sel[0])["values"][0]))

    # ------------------------------------------------------------------
    def refresh_tables(self):
        for tree in (self.loans_tree, self.res_tree):
            tree.delete(*tree.get_children())
        try:
            self.service.expire_holds()
            loans = self.service.list_active_loans(limit=100)
            reservations = self.service.list_open_reservations(limit=100)
        except Exception as exc:
            self.status_var.set(f"Could not load data: {exc}")
            self.status_bar.config(bg=ERR_BG, fg=ERR_FG)
            return

        overdue = 0
        for r in loans:
            is_over = r["status"] == "OVERDUE"
            overdue += is_over
            self.loans_tree.insert("", tk.END, tags=("overdue",) if is_over else (), values=(
                r["loan_id"], r["card_number"], r["full_name"], r["title"], r["barcode"],
                _fmt_dt(r["due_date"]), r["renewal_count"], r["status"]))
        for r in reservations:
            self.res_tree.insert("", tk.END, tags=("ready",) if r["status"] == "READY_FOR_PICKUP" else (), values=(
                r["reservation_id"], r["title"], r["card_number"], _fmt_dt(r["reservation_date"], True),
                _fmt_dt(r["hold_until"], True), r["status"]))

        self.lbl_active_loans.config(text=str(len(loans)))
        self.lbl_overdue.config(text=str(overdue))
        self.lbl_waiting_queue.config(text=str(sum(r["status"] == "WAITING" for r in reservations)))
        self.lbl_ready_holds.config(text=str(sum(r["status"] == "READY_FOR_PICKUP" for r in reservations)))

    def run(self):
        if self._standalone:
            self.pack(fill=tk.BOTH, expand=True)
            self._root.mainloop()


if __name__ == "__main__":
    CirculationView().run()
