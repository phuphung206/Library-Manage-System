"""My profile (SCR-05, UC-06, FR-03): personal details, password change, current loans + renewal,
FIFO reservations, fines + online payment, borrowing history and notifications."""
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk
from typing import Callable

PRIMARY = "#1a362f"
MUTED = "#5a6b65"
RED = "#dc2626"
GREEN = "#166534"


def _d(v, time=False):
    if v is None:
        return ""
    if hasattr(v, "strftime"):
        return v.strftime("%d/%m/%Y %H:%M" if time else "%d/%m/%Y")
    return str(v)


FINE_LABEL = {"OVERDUE": "Overdue return", "DAMAGED": "Damaged book", "LOST": "Lost book"}
RES_LABEL = {"WAITING": "Waiting", "READY_FOR_PICKUP": "Ready for pickup", "FULFILLED": "Collected",
             "CANCELLED": "Cancelled", "EXPIRED": "Hold expired"}
NOTIF_LABEL = {"DUE_REMINDER": "Due reminder", "OVERDUE_ALERT": "Overdue", "RESERVATION_READY": "Reservation ready"}


class MemberProfileView(tk.Frame):
    def __init__(self, parent, auth_service, circ_service, current_user_provider: Callable, bg_color="#f4f7f6",
                 on_profile_changed: Callable = None, fine_service=None, notification_service=None):
        super().__init__(parent, bg=bg_color)
        self.bg = bg_color
        self.auth_service = auth_service
        self.circ_service = circ_service
        self._user = current_user_provider
        self.on_profile_changed = on_profile_changed
        self.fine_service = fine_service
        self.notification_service = notification_service
        self._unpaid_total = 0.0
        self._build()
        self.refresh()

    # ------------------------------------------------------------------
    def _btn(self, parent, text, cmd, color=PRIMARY):
        return tk.Button(parent, text=text, command=cmd, bg=color, fg="white", bd=0, padx=12, pady=5,
                         font=("Segoe UI", 9, "bold"), cursor="hand2")

    def _tree(self, parent, cols, height=5):
        box = tk.Frame(parent, bg="white")
        tree = ttk.Treeview(box, columns=[c[0] for c in cols], show="headings", height=height, selectmode="browse")
        for key, text, w in cols:
            tree.heading(key, text=text)
            tree.column(key, width=w, minwidth=40, anchor="w" if key in ("title", "msg") else "center",
                        stretch=key in ("title", "msg"))
        sb = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        return box, tree

    def _section(self, parent, title):
        f = tk.Frame(parent, bg="white", highlightbackground="#dce3e0", highlightthickness=1, padx=12, pady=8)
        tk.Label(f, text=title, font=("Segoe UI", 11, "bold"), bg="white", fg=PRIMARY).pack(anchor="w", pady=(0, 6))
        return f

    def _build(self):
        head = tk.Frame(self, bg=self.bg)
        head.pack(fill="x", padx=24, pady=(18, 8))
        self.lbl_title = tk.Label(head, text="My profile", font=("Segoe UI", 18, "bold"), bg=self.bg, fg=PRIMARY)
        self.lbl_title.pack(side="left")
        self._btn(head, "↻ Refresh", self.refresh).pack(side="right")
        self.lbl_summary = tk.Label(self, text="", font=("Segoe UI", 10), bg=self.bg, fg=MUTED, anchor="w")
        self.lbl_summary.pack(fill="x", padx=24)

        body = tk.Frame(self, bg=self.bg)
        body.pack(fill="both", expand=True, padx=24, pady=10)
        body.columnconfigure(0, weight=0, minsize=330)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        # ---------- left: personal details & password ----------
        left = tk.Frame(body, bg=self.bg)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))

        info = self._section(left, "Personal details")
        info.pack(fill="x")
        self.ro_labels = {}
        for key, label in (("card_number", "Card no."), ("email", "E-mail"), ("identity_number", "ID no."),
                           ("expiry", "Valid until"), ("status", "Status")):
            row = tk.Frame(info, bg="white")
            row.pack(fill="x")
            tk.Label(row, text=label + ":", width=11, anchor="w", bg="white", font=("Segoe UI", 9, "bold")).pack(side="left")
            lbl = tk.Label(row, text="", anchor="w", bg="white", font=("Segoe UI", 9))
            lbl.pack(side="left")
            self.ro_labels[key] = lbl
        self.edit = {}
        for key, label in (("full_name", "Full name *"), ("phone", "Phone"), ("address", "Address")):
            tk.Label(info, text=label, bg="white", font=("Segoe UI", 9), anchor="w").pack(fill="x", pady=(6, 0))
            e = tk.Entry(info, font=("Segoe UI", 10))
            e.pack(fill="x")
            self.edit[key] = e
        self._btn(info, "💾 Save details", self._save_profile).pack(anchor="e", pady=(8, 0))

        pwd = self._section(left, "Change password")
        pwd.pack(fill="x", pady=(12, 0))
        self.pwd = {}
        for key, label in (("current", "Current password"), ("new", "New password (≥ 6 chars)"),
                           ("confirm", "Confirm new password")):
            tk.Label(pwd, text=label, bg="white", font=("Segoe UI", 9), anchor="w").pack(fill="x", pady=(4, 0))
            e = tk.Entry(pwd, font=("Segoe UI", 10), show="•")
            e.pack(fill="x")
            self.pwd[key] = e
        self._btn(pwd, "🔑 Change password", self._change_password).pack(anchor="e", pady=(8, 0))

        # ---------- right: loans / reservations / fines / history / notifications ----------
        right = tk.Frame(body, bg=self.bg)
        right.grid(row=0, column=1, sticky="nsew")

        loans = self._section(right, "Current loans")
        loans.pack(fill="both", expand=True)
        box, self.tree_loans = self._tree(loans, [("loan_id", "ID", 50), ("title", "Title", 220),
                                                  ("barcode", "Barcode", 80), ("borrow", "Borrowed", 90),
                                                  ("due", "Due", 90), ("renew", "Renewals", 70),
                                                  ("status", "Status", 90)])
        box.pack(fill="both", expand=True)
        self.tree_loans.tag_configure("overdue", foreground=RED)
        bar = tk.Frame(loans, bg="white")
        bar.pack(fill="x", pady=(6, 0))
        self._btn(bar, "⟳ Renew", self._renew).pack(side="right")
        self.lbl_loan_hint = tk.Label(bar, text="", bg="white", fg=MUTED, font=("Segoe UI", 9),
                                      wraplength=480, justify="left")
        self.lbl_loan_hint.pack(side="left", fill="x", expand=True, anchor="w")

        res = self._section(right, "My reservations (FIFO queue)")
        res.pack(fill="both", expand=True, pady=(10, 0))
        box, self.tree_res = self._tree(res, [("id", "ID", 50), ("title", "Title", 220),
                                              ("date", "Reserved", 120), ("pos", "Position", 65),
                                              ("hold", "Hold until", 120), ("status", "Status", 120)], height=4)
        box.pack(fill="both", expand=True)
        self.tree_res.tag_configure("ready", foreground=GREEN)
        bar = tk.Frame(res, bg="white")
        bar.pack(fill="x", pady=(6, 0))
        self._btn(bar, "Cancel reservation", self._cancel_reservation, RED).pack(side="right")

        self.nb = ttk.Notebook(right)
        self.nb.pack(fill="both", expand=True, pady=(10, 0))
        tab_f = tk.Frame(self.nb, bg="white", padx=8, pady=6)
        tab_h = tk.Frame(self.nb, bg="white", padx=8, pady=6)
        self.tab_n = tk.Frame(self.nb, bg="white", padx=8, pady=6)
        self.nb.add(tab_f, text="Fines")
        self.nb.add(tab_h, text="Borrowing history")
        if self.notification_service:
            self.nb.add(self.tab_n, text="Notifications")

        fbar = tk.Frame(tab_f, bg="white")
        fbar.pack(fill="x", pady=(0, 4))
        self.lbl_fine_total = tk.Label(fbar, text="", bg="white", font=("Segoe UI", 10, "bold"))
        self.lbl_fine_total.pack(side="left")
        if self.fine_service:
            self.btn_pay_online = self._btn(fbar, "💳 Pay online", self._pay_online, "#2563eb")
            self.btn_pay_online.pack(side="right")
        box, self.tree_fines = self._tree(tab_f, [("id", "ID", 50), ("title", "Title", 200),
                                                  ("type", "Reason", 120), ("days", "Days late", 80),
                                                  ("amount", "Amount", 100), ("status", "Status", 90)], height=4)
        box.pack(fill="both", expand=True)
        self.tree_fines.tag_configure("unpaid", foreground=RED)

        box, self.tree_hist = self._tree(tab_h, [("id", "ID", 50), ("title", "Title", 220),
                                                 ("borrow", "Borrowed", 90), ("due", "Due", 90),
                                                 ("ret", "Returned", 90), ("cond", "Condition", 90)], height=5)
        box.pack(fill="both", expand=True)

        if self.notification_service:
            nbar = tk.Frame(self.tab_n, bg="white")
            nbar.pack(fill="x", pady=(0, 4))
            self.lbl_notif = tk.Label(nbar, text="", bg="white", font=("Segoe UI", 9), fg=MUTED)
            self.lbl_notif.pack(side="left")
            self._btn(nbar, "Mark all as read", self._mark_read, "#6b7280").pack(side="right")
            box, self.tree_notif = self._tree(self.tab_n, [("date", "Date", 120), ("type", "Type", 120),
                                                           ("msg", "Message", 420)], height=4)
            box.pack(fill="both", expand=True)
            self.tree_notif.tag_configure("unread", font=("Segoe UI", 9, "bold"))
            self.tree_notif.bind("<Double-1>", self._show_notification)
            self._notif_rows = {}

    # ------------------------------------------------------------------
    def refresh(self):
        user = self._user()
        if not user:
            return
        # Reload from the database (an admin may have just extended the card)
        fresh = self.auth_service.user_repo.find_by_id(user.user_id) or user
        self.lbl_title.config(text=f"My profile — {fresh.full_name}")
        expiry = fresh.membership_expiry_date
        expired = expiry is not None and (expiry.date() if isinstance(expiry, datetime) else expiry) < datetime.now().date()
        values = {"card_number": fresh.card_number, "email": fresh.email,
                  "identity_number": fresh.identity_number, "expiry": _d(expiry) + (" (expired)" if expired else ""),
                  "status": fresh.status}
        for k, lbl in self.ro_labels.items():
            bad = (k == "expiry" and expired) or (k == "status" and fresh.status != "ACTIVE")
            lbl.config(text=values[k], fg=RED if bad else "black")
        for k, e in self.edit.items():
            e.delete(0, tk.END)
            e.insert(0, getattr(fresh, k) or "")

        try:
            ov = self.circ_service.get_member_overview(fresh.user_id)
        except Exception as exc:
            messagebox.showerror("Could not load data", str(exc))
            return

        for tree in (self.tree_loans, self.tree_res, self.tree_fines, self.tree_hist):
            tree.delete(*tree.get_children())
        for l in ov["loans"]:
            self.tree_loans.insert("", tk.END, iid=str(l["loan_id"]), tags=("overdue",) if l["status"] == "OVERDUE" else (),
                                   values=(l["loan_id"], l["title"], l["barcode"], _d(l["borrow_date"]),
                                           _d(l["due_date"]), f"{l['renewal_count']}/{ov['max_renewals']}",
                                           "Overdue" if l["status"] == "OVERDUE" else "On loan"))
        for r in ov["reservations"]:
            self.tree_res.insert("", tk.END, iid=str(r["reservation_id"]),
                                 tags=("ready",) if r["status"] == "READY_FOR_PICKUP" else (),
                                 values=(r["reservation_id"], r["title"], _d(r["reservation_date"], True),
                                         r["queue_position"] or "", _d(r["hold_until"], True),
                                         RES_LABEL.get(r["status"], r["status"])))
        for f in ov["fines"]:
            self.tree_fines.insert("", tk.END, tags=("unpaid",) if f["status"] == "UNPAID" else (),
                                   values=(f["fine_id"], f["title"], FINE_LABEL.get(f["fine_type"], f["fine_type"]),
                                           f["overdue_days"] or "", f"{float(f['amount']):,.0f} VND",
                                           "Unpaid" if f["status"] == "UNPAID" else "Paid"))
        for h in ov["history"]:
            self.tree_hist.insert("", tk.END, values=(h["loan_id"], h["title"], _d(h["borrow_date"]),
                                                      _d(h["due_date"]), _d(h["return_date"]),
                                                      h["return_condition"] or ""))

        unpaid = ov["unpaid_total"]
        self._unpaid_total = unpaid
        if self.fine_service:
            self.btn_pay_online.config(state="normal" if unpaid else "disabled")
        self.lbl_fine_total.config(
            text=f"Unpaid fines: {unpaid:,.0f} VND" + (" — borrowing is blocked until they are paid." if unpaid else ""),
            fg=RED if unpaid else GREEN)

        unread = self._load_notifications(fresh.user_id)
        ready = sum(1 for r in ov["reservations"] if r["status"] == "READY_FOR_PICKUP")
        overdue = sum(1 for l in ov["loans"] if l["status"] == "OVERDUE")
        parts = [f"{len(ov['loans'])}/{ov['max_books']} books on loan"]
        if overdue:
            parts.append(f"{overdue} overdue")
        if ready:
            parts.append(f"{ready} reserved book(s) ready — collect within 48 hours")
        if unpaid:
            parts.append(f"unpaid fines {unpaid:,.0f} VND")
        if unread:
            parts.append(f"{unread} unread notification(s)")
        self.lbl_summary.config(text=" · ".join(parts), fg=RED if (overdue or unpaid) else MUTED)
        self.lbl_loan_hint.config(text="Renewal is blocked when the loan is overdue, out of renewals, "
                                       "fines are unpaid or someone is waiting.")

    def _load_notifications(self, user_id: int) -> int:
        if not self.notification_service:
            return 0
        self.tree_notif.delete(*self.tree_notif.get_children())
        self._notif_rows = {}
        try:
            rows = self.notification_service.list_for_user(user_id)
        except Exception as exc:
            print("Failed to load notifications:", exc)
            return 0
        unread = 0
        for n in rows:
            iid = str(n["notification_id"])
            self._notif_rows[iid] = n
            unread += not n["is_read"]
            self.tree_notif.insert("", tk.END, iid=iid, tags=() if n["is_read"] else ("unread",),
                                   values=(_d(n["sent_at"], True), NOTIF_LABEL.get(n["notification_type"],
                                                                                   n["notification_type"]), n["title"]))
        self.lbl_notif.config(text=f"{unread} unread · double-click to read")
        self.nb.tab(self.tab_n, text=f"Notifications ({unread})" if unread else "Notifications")
        return unread

    def _show_notification(self, _e=None):
        sel = self.tree_notif.selection()
        if sel:
            n = self._notif_rows[sel[0]]
            messagebox.showinfo(n["title"], n["message"])

    def _mark_read(self):
        try:
            self.notification_service.mark_all_read(self._user().user_id)
        except Exception as exc:
            messagebox.showerror("Notifications", str(exc))
        self.refresh()

    # ------------------------------------------------------------------
    def _save_profile(self):
        user = self._user()
        try:
            updated = self.auth_service.update_profile(
                user.user_id, self.edit["full_name"].get(), self.edit["phone"].get(), self.edit["address"].get())
            messagebox.showinfo("Saved", "Your details have been updated.")
            if self.on_profile_changed:
                self.on_profile_changed(updated)
            self.refresh()
        except Exception as exc:
            messagebox.showerror("Update failed", str(exc))

    def _change_password(self):
        user = self._user()
        try:
            self.auth_service.change_password(user.user_id, self.pwd["current"].get(), self.pwd["new"].get(),
                                              self.pwd["confirm"].get())
            for e in self.pwd.values():
                e.delete(0, tk.END)
            messagebox.showinfo("Password changed", "Your password has been changed.")
        except Exception as exc:
            messagebox.showerror("Password change failed", str(exc))

    def _renew(self):
        sel = self.tree_loans.selection()
        if not sel:
            messagebox.showwarning("Renew", "Select a book on loan first.")
            return
        try:
            res = self.circ_service.renew_loan(int(sel[0]), requester_member_id=self._user().user_id)
            messagebox.showinfo("Renewed",
                                f"New due date: {_d(res['new_due_date'])} (renewal {res['renewal_count']}/{res['max_renewals']})")
            self.refresh()
        except Exception as exc:
            messagebox.showerror("Cannot renew", str(exc))

    def _pay_online(self):
        user = self._user()
        try:
            fines = self.fine_service.get_unpaid_fines(user.user_id)
        except Exception as exc:
            messagebox.showerror("Error", str(exc))
            return
        if not fines:
            messagebox.showinfo("Payment", "You have no unpaid fines.")
            return
        total = sum(float(f["amount"]) for f in fines)
        detail = "\n".join(f"• {f['title']}: {float(f['amount']):,.0f} VND" for f in fines)
        if not messagebox.askyesno("Pay online", f"Pay {len(fines)} fine(s):\n{detail}\n\nTotal: {total:,.0f} VND\n\nContinue?"):
            return
        try:
            result = self.fine_service.pay_fines(user, user.user_id, [f["fine_id"] for f in fines], "ONLINE")
        except Exception as exc:
            messagebox.showerror("Payment failed", str(exc))
            self.refresh()
            return
        from src.views.fine_desk_view import show_receipt
        member = {"full_name": user.full_name, "card_number": user.card_number}
        show_receipt(self, self.fine_service.format_receipt(result, member), result["receipt_code"])
        self.refresh()

    def _cancel_reservation(self):
        sel = self.tree_res.selection()
        if not sel:
            messagebox.showwarning("Cancel reservation", "Select a reservation first.")
            return
        if not messagebox.askyesno("Cancel reservation", "Do you really want to cancel this reservation?"):
            return
        try:
            self.circ_service.cancel_reservation(int(sel[0]), requester_member_id=self._user().user_id)
            self.refresh()
        except Exception as exc:
            messagebox.showerror("Cannot cancel", str(exc))
