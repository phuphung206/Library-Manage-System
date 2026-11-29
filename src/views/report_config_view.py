"""Reports & System Configuration (SCR-07, UC-14, FR-15, FR-16)."""
import tkinter as tk
from datetime import date, datetime, timedelta
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Optional

PRIMARY = "#1a362f"
MUTED = "#5a6b65"


def _parse_date(text: str) -> date:
    try:
        return datetime.strptime(text.strip(), "%d/%m/%Y").date()
    except ValueError:
        raise ValueError(f"Invalid date '{text}'. Use dd/mm/yyyy.")


class ReportConfigView(tk.Frame):
    def __init__(self, parent, report_fine_service, admin_id=None, can_edit_config: bool = True,
                 current_user_provider: Optional[Callable] = None, report_service=None,
                 notification_runner: Optional[Callable[[], dict]] = None, bg_color: str = "#f4f7f6"):
        super().__init__(parent, bg=bg_color)
        self.bg = bg_color
        self.service = report_fine_service          # configuration (system_configs)
        self.report_service = report_service        # analytics & export
        self.admin_id = admin_id
        self.can_edit_config = can_edit_config     # only ADMIN may edit system_configs (FR-16)
        self._user = current_user_provider
        self._notification_runner = notification_runner
        self._report = None
        self._canvas = None
        self._figure = None
        self.setup_ui()
        self.load_configs()
        if self.report_service:
            self.generate_report()

    # ------------------------------------------------------------------
    def _btn(self, parent, text, cmd, color=PRIMARY, **kw):
        return tk.Button(parent, text=text, command=cmd, bg=color, fg="white", bd=0, padx=12, pady=5,
                         font=("Segoe UI", 9, "bold"), cursor="hand2", **kw)

    def _tree(self, parent, cols, height=6):
        tree = ttk.Treeview(parent, columns=[c[0] for c in cols], show="headings", height=height)
        for key, text, width in cols:
            tree.heading(key, text=text)
            tree.column(key, width=width, anchor="w" if key in ("title", "name", "desc") else "center",
                        stretch=key in ("title", "name", "desc"))
        return tree

    def setup_ui(self):
        tk.Label(self, text="Reports & Configuration", font=("Segoe UI", 18, "bold"), bg=self.bg, fg=PRIMARY).pack(
            anchor="w", padx=24, pady=(18, 4))
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=24, pady=(0, 18))
        self.tab_reports = tk.Frame(self.notebook, bg="white", padx=12, pady=10)
        self.tab_config = tk.Frame(self.notebook, bg="white", padx=12, pady=10)
        self.tab_jobs = tk.Frame(self.notebook, bg="white", padx=12, pady=10)
        self.notebook.add(self.tab_reports, text="Reports (FR-15)")
        self.notebook.add(self.tab_config, text="System configuration (FR-16)")
        if self._notification_runner:
            self.notebook.add(self.tab_jobs, text="Notifications (FR-14)")
        self._build_reports_tab()
        self._build_config_tab()
        self._build_jobs_tab()

    # ==================================================================
    # Reports tab
    # ==================================================================
    def _build_reports_tab(self):
        tab = self.tab_reports
        bar = tk.Frame(tab, bg="white")
        bar.pack(fill="x")
        today = date.today()
        tk.Label(bar, text="From:", bg="white", font=("Segoe UI", 9, "bold")).pack(side="left")
        self.ent_from = tk.Entry(bar, width=11)
        self.ent_from.insert(0, (today - timedelta(days=29)).strftime("%d/%m/%Y"))
        self.ent_from.pack(side="left", padx=4)
        tk.Label(bar, text="To:", bg="white", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(8, 0))
        self.ent_to = tk.Entry(bar, width=11)
        self.ent_to.insert(0, today.strftime("%d/%m/%Y"))
        self.ent_to.pack(side="left", padx=4)
        tk.Label(bar, text="Group by:", bg="white", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(8, 0))
        self.cmb_gran = ttk.Combobox(bar, state="readonly", width=7, values=["day", "month"])
        self.cmb_gran.current(0)
        self.cmb_gran.pack(side="left", padx=4)
        for label, days in (("7 days", 6), ("30 days", 29), ("This year", None)):
            self._btn(bar, label, lambda d=days: self._quick_range(d), "#6b7280").pack(side="left", padx=2)
        self._btn(bar, "Generate", self.generate_report).pack(side="left", padx=(8, 0))
        self._btn(bar, "Export PDF", lambda: self.export("pdf"), "#dc2626").pack(side="right", padx=2)
        self._btn(bar, "Export Excel", lambda: self.export("xlsx"), "#1e7e5c").pack(side="right", padx=2)

        self.kpi_frame = tk.Frame(tab, bg="white")
        self.kpi_frame.pack(fill="x", pady=(10, 4))
        self.kpi_labels = {}
        for i, (key, label) in enumerate((("borrowed", "Borrowed"), ("returned", "Returned"),
                                          ("active_readers", "Active readers"), ("new_members", "New members"),
                                          ("fines_collected", "Fines collected"), ("fines_outstanding", "Outstanding fines"),
                                          ("overdue_now", "Overdue now"))):
            card = tk.Frame(self.kpi_frame, bg="#f4f7f6", padx=10, pady=6)
            card.grid(row=0, column=i, sticky="ew", padx=3)
            self.kpi_frame.columnconfigure(i, weight=1)
            tk.Label(card, text=label, bg="#f4f7f6", fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w")
            val = tk.Label(card, text="–", bg="#f4f7f6", fg=PRIMARY, font=("Segoe UI", 14, "bold"))
            val.pack(anchor="w")
            self.kpi_labels[key] = val

        self.chart_frame = tk.Frame(tab, bg="white", height=260)
        self.chart_frame.pack(fill="x", pady=4)
        self.chart_frame.pack_propagate(False)

        lists = tk.Frame(tab, bg="white")
        lists.pack(fill="both", expand=True, pady=(6, 0))
        lists.columnconfigure(0, weight=1)
        lists.columnconfigure(1, weight=1)
        lists.rowconfigure(1, weight=1)
        tk.Label(lists, text="Top borrowed books", bg="white", fg=PRIMARY, font=("Segoe UI", 10, "bold")).grid(
            row=0, column=0, sticky="w")
        tk.Label(lists, text="Overdue loans", bg="white", fg=PRIMARY, font=("Segoe UI", 10, "bold")).grid(
            row=0, column=1, sticky="w", padx=(10, 0))
        self.tree_top = self._tree(lists, [("rank", "#", 35), ("title", "Title", 240), ("count", "Times", 60)])
        self.tree_top.grid(row=1, column=0, sticky="nsew")
        self.tree_overdue = self._tree(lists, [("card", "Card", 115), ("name", "Reader", 140),
                                               ("title", "Title", 160), ("due", "Due", 85), ("days", "Days", 50)])
        self.tree_overdue.grid(row=1, column=1, sticky="nsew", padx=(10, 0))

    def _quick_range(self, days):
        today = date.today()
        start = today.replace(month=1, day=1) if days is None else today - timedelta(days=days)
        self.ent_from.delete(0, tk.END)
        self.ent_from.insert(0, start.strftime("%d/%m/%Y"))
        self.ent_to.delete(0, tk.END)
        self.ent_to.insert(0, today.strftime("%d/%m/%Y"))
        if days is None:
            self.cmb_gran.set("month")
        self.generate_report()

    def generate_report(self):
        if not self.report_service:
            return
        try:
            report = self.report_service.build_report(
                _parse_date(self.ent_from.get()), _parse_date(self.ent_to.get()), self.cmb_gran.get())
        except ValueError as exc:
            messagebox.showerror("Report", str(exc))
            return
        except Exception as exc:
            messagebox.showerror("Report", f"Could not build the report: {exc}")
            return
        self._report = report
        s = report["summary"]
        for key, lbl in self.kpi_labels.items():
            v = s.get(key, 0)
            lbl.config(text=f"{float(v):,.0f} VND" if key.startswith("fines") else f"{v:,}")

        self._draw_chart()
        for tree in (self.tree_top, self.tree_overdue):
            tree.delete(*tree.get_children())
        for i, b in enumerate(report["top_books"], 1):
            self.tree_top.insert("", tk.END, values=(i, b["title"], b["borrow_count"]))
        today = date.today()
        for o in report["overdue"]:
            due = o["due_date"].date() if isinstance(o["due_date"], datetime) else o["due_date"]
            self.tree_overdue.insert("", tk.END, values=(o["card_number"], o["full_name"], o["title"],
                                                         due.strftime("%d/%m/%Y"), (today - due).days))

    def _draw_chart(self):
        try:
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure
        except ImportError:
            return
        if self._figure is None:
            self._figure = Figure(figsize=(8, 2.6), dpi=100)
            self._canvas = FigureCanvasTkAgg(self._figure, master=self.chart_frame)
            self._canvas.get_tk_widget().pack(fill="both", expand=True)
        self.report_service.make_chart(self._report, self._figure)
        self._canvas.draw()

    def export(self, kind: str):
        if not self._report:
            messagebox.showwarning("Export", "Generate a report first.")
            return
        r = self._report
        default = f"LMS_Report_{r['date_from']:%Y%m%d}-{r['date_to']:%Y%m%d}.{kind}"
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=f".{kind}", initialfile=default,
            filetypes=[("Excel workbook", "*.xlsx")] if kind == "xlsx" else [("PDF document", "*.pdf")])
        if not path:
            return
        try:
            if kind == "xlsx":
                self.report_service.export_excel(r, path)
            else:
                self.report_service.export_pdf(r, path)
            messagebox.showinfo("Export", f"Report saved to:\n{path}")
        except PermissionError:
            messagebox.showerror("Export", "The file is open in another program. Close it and try again.")
        except Exception as exc:
            messagebox.showerror("Export", f"Export failed: {exc}")

    # ==================================================================
    # Configuration tab
    # ==================================================================
    def _build_config_tab(self):
        tab = self.tab_config
        tk.Label(tab, text="Business rules are read from the system_configs table and apply immediately.",
                 bg="white", fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(0, 6))
        self.tree = self._tree(tab, [("Key", "Key", 220), ("Value", "Value", 100), ("desc", "Description", 520)],
                               height=9)
        self.tree.pack(fill="x")
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

        edit = tk.Frame(tab, bg="white")
        edit.pack(fill="x", pady=10)
        tk.Label(edit, text="New value:", bg="white").pack(side="left")
        self.val_entry = tk.Entry(edit, width=16)
        self.val_entry.pack(side="left", padx=6)
        self.val_entry.bind("<Return>", lambda e: self.update_config())
        btn = self._btn(edit, "Update", self.update_config)
        btn.pack(side="left")
        if not self.can_edit_config:
            self.val_entry.config(state="disabled")
            btn.config(state="disabled")
            tk.Label(edit, text="(Only administrators can change the configuration)", bg="white",
                     fg="#6b7280").pack(side="left", padx=8)

    def load_configs(self):
        self.tree.delete(*self.tree.get_children())
        try:
            configs = self.service.fine_repo.get_all_configs()
        except Exception as exc:
            messagebox.showerror("Configuration", f"Could not load configuration: {exc}")
            return
        for row in configs:
            self.tree.insert("", tk.END, values=(row[0], row[1], row[2] or ""))

    def on_select(self, _event=None):
        selected = self.tree.selection()
        if selected and self.can_edit_config:
            self.val_entry.delete(0, tk.END)
            self.val_entry.insert(0, self.tree.item(selected[0])["values"][1])

    def update_config(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("Configuration", "Select a parameter to update.")
            return
        key = self.tree.item(selected[0])["values"][0]
        actor = self._user() if self._user else None
        try:
            saved = self.service.update_config(actor, key, self.val_entry.get())
            messagebox.showinfo("Configuration", f"{key} = {saved}. The new value applies immediately.")
            self.load_configs()
        except (ValueError, PermissionError) as exc:
            messagebox.showerror("Invalid value", str(exc))
        except Exception as exc:
            messagebox.showerror("Configuration", str(exc))

    # ==================================================================
    # Notification jobs tab
    # ==================================================================
    def _build_jobs_tab(self):
        if not self._notification_runner:
            return
        tab = self.tab_jobs
        tk.Label(tab, text="Automated notifications", bg="white", fg=PRIMARY, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        tk.Label(tab, text=("The app runs these jobs automatically while it is open. For daily runs when the app is "
                            "closed, schedule:  python -m src.jobs.run_notifications"),
                 bg="white", fg=MUTED, font=("Segoe UI", 9), wraplength=800, justify="left").pack(anchor="w", pady=(2, 8))
        self._btn(tab, "Run notification jobs now", self._run_jobs).pack(anchor="w")
        self.lbl_jobs = tk.Label(tab, text="", bg="white", font=("Consolas", 10), justify="left")
        self.lbl_jobs.pack(anchor="w", pady=10)

    def _run_jobs(self):
        try:
            s = self._notification_runner()
        except Exception as exc:
            messagebox.showerror("Notifications", str(exc))
            return
        lines = [f"Holds expired (48h)   : {s['holds_expired']}",
                 f"Due reminders created : {s['due_reminders']}",
                 f"Overdue alerts created: {s['overdue_alerts']}"]
        if s.get("email_enabled"):
            lines.append(f"E-mails queued        : {s.get('emails_queued', 0)} (sending in background)")
        else:
            lines.append("E-mail disabled — add an [smtp] section to config.ini to send e-mails.")
        self.lbl_jobs.config(text="\n".join(lines))
