"""Fine payment desk (SCR-04, UC-13) and the shared receipt dialog."""
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Optional

PRIMARY = "#1a362f"
MUTED = "#5a6b65"
RED = "#dc2626"
FINE_LABEL = {"OVERDUE": "Overdue", "DAMAGED": "Damaged", "LOST": "Lost"}


def show_receipt(parent, receipt_text: str, receipt_code: str):
    """Show a receipt and allow saving it as a .txt file for printing."""
    win = tk.Toplevel(parent)
    win.title(f"Receipt {receipt_code}")
    win.configure(bg="white", padx=16, pady=12)
    win.transient(parent.winfo_toplevel())
    txt = tk.Text(win, width=58, wrap="word", height=min(30, receipt_text.count("\n") + 2), font=("Consolas", 10), bd=0)
    txt.insert("1.0", receipt_text)
    txt.config(state="disabled")
    txt.pack()

    def save():
        path = filedialog.asksaveasfilename(parent=win, defaultextension=".txt", initialfile=f"{receipt_code}.txt",
                                            filetypes=[("Text", "*.txt")])
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(receipt_text)
            messagebox.showinfo("Saved", f"Receipt saved to {path}", parent=win)

    bar = tk.Frame(win, bg="white")
    bar.pack(fill="x", pady=(10, 0))
    tk.Button(bar, text="💾 Save receipt", command=save, bg=PRIMARY, fg="white", bd=0, padx=12, pady=5,
              font=("Segoe UI", 9, "bold")).pack(side="left")
    tk.Button(bar, text="Close", command=win.destroy, bg="#6b7280", fg="white", bd=0, padx=12, pady=5,
              font=("Segoe UI", 9, "bold")).pack(side="right")
    return win


class FineDeskView(tk.Frame):
    def __init__(self, parent, fine_service, current_user_provider: Callable, bg_color="#f4f7f6"):
        super().__init__(parent, bg=bg_color)
        self.bg = bg_color
        self.service = fine_service
        self._user = current_user_provider
        self._member: Optional[dict] = None
        self._fines = {}
        self._build()
        self.refresh_payments()

    def _btn(self, parent, text, cmd, color=PRIMARY):
        return tk.Button(parent, text=text, command=cmd, bg=color, fg="white", bd=0, padx=14, pady=6,
                         font=("Segoe UI", 10, "bold"), cursor="hand2")

    def _build(self):
        head = tk.Frame(self, bg=self.bg)
        head.pack(fill="x", padx=24, pady=(18, 6))
        tk.Label(head, text="Fine payment desk", font=("Segoe UI", 18, "bold"), bg=self.bg, fg=PRIMARY).pack(anchor="w")
        tk.Label(head, text="UC-13 · Collect cash, print a receipt and unblock borrowing", font=("Segoe UI", 10),
                 bg=self.bg, fg=MUTED).pack(anchor="w")

        card = tk.Frame(self, bg="white", highlightbackground="#dce3e0", highlightthickness=1, padx=14, pady=10)
        card.pack(fill="x", padx=24, pady=8)
        tk.Label(card, text="Member card no. / e-mail:", bg="white", font=("Segoe UI", 10)).pack(side="left")
        self.ent_card = tk.Entry(card, width=24, font=("Segoe UI", 10))
        self.ent_card.pack(side="left", padx=8)
        self.ent_card.bind("<Return>", lambda e: self.lookup())
        self._btn(card, "Look up", self.lookup).pack(side="left")
        self.lbl_member = tk.Label(card, text="", bg="white", font=("Segoe UI", 10, "bold"), fg=MUTED)
        self.lbl_member.pack(side="left", padx=14)

        fines = tk.Frame(self, bg="white", highlightbackground="#dce3e0", highlightthickness=1, padx=14, pady=10)
        fines.pack(fill="both", expand=True, padx=24, pady=(0, 8))
        tk.Label(fines, text="Unpaid fines (hold Ctrl/Shift to select several)", bg="white",
                 font=("Segoe UI", 11, "bold"), fg=PRIMARY).pack(anchor="w", pady=(0, 6))
        cols = [("id", "ID", 60), ("title", "Title", 260), ("barcode", "Barcode", 90), ("type", "Reason", 100),
                ("days", "Days late", 90), ("date", "Created", 100), ("amount", "Amount", 110)]
        self.tree = ttk.Treeview(fines, columns=[c[0] for c in cols], show="headings", height=7, selectmode="extended")
        for k, t, w in cols:
            self.tree.heading(k, text=t)
            self.tree.column(k, width=w, anchor="w" if k == "title" else "center", stretch=k == "title")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._update_total())
        bar = tk.Frame(fines, bg="white")
        bar.pack(fill="x", pady=(8, 0))
        self._btn(bar, "Select all", self._select_all, "#6b7280").pack(side="left")
        self.lbl_total = tk.Label(bar, text="", bg="white", font=("Segoe UI", 11, "bold"), fg=RED)
        self.lbl_total.pack(side="left", padx=14)
        self._btn(bar, "💵 Collect cash & print receipt", self.collect_cash).pack(side="right")

        hist = tk.Frame(self, bg="white", highlightbackground="#dce3e0", highlightthickness=1, padx=14, pady=10)
        hist.pack(fill="both", expand=True, padx=24, pady=(0, 18))
        tk.Label(hist, text="Recent payments", bg="white", font=("Segoe UI", 11, "bold"), fg=PRIMARY).pack(anchor="w", pady=(0, 6))
        cols = [("code", "Receipt", 170), ("date", "Time", 130), ("member", "Member", 180),
                ("method", "Method", 80), ("type", "Reason", 90), ("amount", "Amount", 100), ("by", "Librarian", 150)]
        self.tree_pay = ttk.Treeview(hist, columns=[c[0] for c in cols], show="headings", height=6)
        for k, t, w in cols:
            self.tree_pay.heading(k, text=t)
            self.tree_pay.column(k, width=w, anchor="w" if k in ("member", "by") else "center")
        self.tree_pay.pack(fill="both", expand=True)

    # ------------------------------------------------------------------
    def lookup(self):
        try:
            member = self.service.find_member(self.ent_card.get())
        except Exception as exc:
            self._member = None
            self.lbl_member.config(text="", fg=MUTED)
            self.tree.delete(*self.tree.get_children())
            self.lbl_total.config(text="")
            messagebox.showerror("Member lookup", str(exc))
            return
        self._member = member
        self.load_fines()

    def load_fines(self):
        self.tree.delete(*self.tree.get_children())
        self._fines = {}
        if not self._member:
            return
        fines = self.service.get_unpaid_fines(self._member["user_id"])
        total = 0.0
        for f in fines:
            self._fines[str(f["fine_id"])] = f
            total += float(f["amount"])
            created = f["created_at"].strftime("%d/%m/%Y") if hasattr(f["created_at"], "strftime") else ""
            self.tree.insert("", tk.END, iid=str(f["fine_id"]), values=(
                f["fine_id"], f["title"], f["barcode"], FINE_LABEL.get(f["fine_type"], f["fine_type"]),
                f["overdue_days"] or "", created, f"{float(f['amount']):,.0f} VND"))
        m = self._member
        if fines:
            self.lbl_member.config(text=f"{m['full_name']} · {m['card_number']} · Owes {total:,.0f} VND "
                                        "(borrowing blocked)", fg=RED)
            self._select_all()
        else:
            self.lbl_member.config(text=f"{m['full_name']} · {m['card_number']} · No unpaid fines", fg="#166534")
            self.lbl_total.config(text="")

    def _select_all(self):
        self.tree.selection_set(self.tree.get_children())
        self._update_total()

    def _update_total(self):
        sel = self.tree.selection()
        total = sum(float(self._fines[i]["amount"]) for i in sel)
        self.lbl_total.config(text=f"{len(sel)} selected · Total: {total:,.0f} VND" if sel else "")

    def collect_cash(self):
        sel = list(self.tree.selection())
        if not self._member or not sel:
            messagebox.showwarning("Fine payment", "Look up a member and select the fines to collect.")
            return
        total = sum(float(self._fines[i]["amount"]) for i in sel)
        if not messagebox.askyesno("Confirm payment",
                                   f"Collect {total:,.0f} VND in cash from {self._member['full_name']} for {len(sel)} fine(s)?"):
            return
        try:
            result = self.service.pay_fines(self._user(), self._member["user_id"], [int(i) for i in sel], "CASH")
        except Exception as exc:
            messagebox.showerror("Payment failed", str(exc))
            self.load_fines()
            return
        show_receipt(self, self.service.format_receipt(result, self._member), result["receipt_code"])
        self.load_fines()
        self.refresh_payments()

    def refresh_payments(self):
        self.tree_pay.delete(*self.tree_pay.get_children())
        try:
            rows = self.service.list_recent_payments(30)
        except Exception as exc:
            print("Failed to load payments:", exc)
            return
        for p in rows:
            d = p["payment_date"].strftime("%d/%m/%Y %H:%M") if hasattr(p["payment_date"], "strftime") else str(p["payment_date"])
            self.tree_pay.insert("", tk.END, values=(
                p["receipt_code"], d, f"{p['full_name']} ({p['card_number']})",
                "Cash" if p["payment_method"] == "CASH" else "Online",
                FINE_LABEL.get(p["fine_type"], p["fine_type"]), f"{float(p['amount_paid']):,.0f} VND",
                p["librarian_name"] or "—"))

    def refresh(self):
        if self._member:
            self.load_fines()
        self.refresh_payments()
