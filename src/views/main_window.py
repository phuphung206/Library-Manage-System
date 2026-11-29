"""Main application window: login, role-based navigation (RBAC) and background notification jobs."""
import queue
import threading
import tkinter as tk
from tkinter import messagebox

import ttkbootstrap as tb
from ttkbootstrap.constants import *

from src.config.db_connection import DatabaseConnection
from src.config.settings import load_settings
from src.repositories.book_repository import BookRepository
from src.repositories.circulation_repo import CirculationRepository
from src.repositories.fine_repository import FineRepository
from src.repositories.notification_repository import NotificationRepository
from src.repositories.report_repository import ReportRepository
from src.services.auth_service import AuthService, UserService
from src.services.catalog_service import CatalogService
from src.services.circulation_service import CirculationService
from src.services.notification_service import EmailSender, NotificationService
from src.services.report_fine_service import ReportFineService
from src.services.report_service import ReportService
from src.views.auth_catalog_view import AuthCatalogView
from src.views.auth_views import LoginView
from src.views.circulation_view import CirculationView
from src.views.dashboard_view import DashboardView
from src.views.fine_desk_view import FineDeskView
from src.views.profile_view import MemberProfileView
from src.views.report_config_view import ReportConfigView

# Role-based menu (UI side of RBAC). Permissions are enforced again inside the services.
MENU = {
    "dashboard":   ("🏠  Overview",            ("LIBRARIAN", "ADMIN")),
    "catalog":     ("📖  Catalog",             ("GUEST", "MEMBER", "LIBRARIAN", "ADMIN")),
    "profile":     ("👤  My profile",          ("MEMBER",)),
    "circulation": ("🔄  Circulation",         ("LIBRARIAN", "ADMIN")),
    "fines":       ("💰  Fine payments",       ("LIBRARIAN", "ADMIN")),
    "members":     ("👥  Members",             ("ADMIN",)),
    "reports":     ("📊  Reports & Config",    ("LIBRARIAN", "ADMIN")),
}
ROLE_LABEL = {"ADMIN": "Administrator", "LIBRARIAN": "Librarian", "MEMBER": "Member", "GUEST": "Guest"}


class MainWindow(tb.Window):
    def __init__(self, services: dict = None):
        super().__init__(themename="flatly")
        self.title("LMS - Library Management System (Group 12)")
        self.geometry("1400x850")
        self.minsize(1200, 700)

        self.COLOR_SIDEBAR_BG = "#1a362f"
        self.COLOR_SIDEBAR_HOVER = "#234940"
        self.COLOR_SIDEBAR_TEXT_ACTIVE = "#ffffff"
        self.COLOR_SIDEBAR_TEXT_INACTIVE = "#8baba1"
        self.COLOR_MAIN_BG = "#f4f7f6"
        self.configure(bg=self.COLOR_MAIN_BG)

        self.settings = load_settings()
        if services:
            self.__dict__.update(services)  # dependency injection for tests
        elif not self._init_services():
            return

        self.current_user = None
        self.frames = {}
        self.nav_buttons = {}
        self.current_btn = None
        self.sidebar = None
        self.main_content = None
        self._email_results = queue.Queue()
        self._email_busy = False

        self.show_login()
        if getattr(self, "notification_service", None):
            self.after(3000, self._periodic_jobs)
            self.after(500, self._poll_email_results)

    # ------------------------------------------------------------------
    # Wiring
    # ------------------------------------------------------------------
    def _init_services(self) -> bool:
        db = DatabaseConnection()
        self.conn = db.get_connection()
        if not self.conn:
            messagebox.showerror(
                "Database connection failed",
                "Cannot connect to SQL Server.\n\n"
                f"Server: {self.settings.database.server}\nDatabase: {self.settings.database.database}\n\n"
                "Copy config.example.ini to config.ini and set the [database] section.\n\n"
                f"Details: {getattr(db, 'last_error', '')}")
            self.destroy()
            return False

        email_sender = EmailSender(self.settings.smtp) if self.settings.smtp.enabled else None
        self.book_repo = BookRepository()
        self.circ_repo = CirculationRepository(self.conn)
        self.fine_repo = FineRepository(self.conn)
        self.auth_service = AuthService(mailer=email_sender.send if email_sender else None)
        self.user_service = UserService()
        self.catalog_service = CatalogService(self.book_repo)
        self.circ_service = CirculationService(self.circ_repo)
        self.report_service = ReportFineService(self.fine_repo)
        self.analytics_service = ReportService(ReportRepository(self.conn))
        self.notification_service = NotificationService(
            NotificationRepository(self.conn), email_sender,
            due_reminder_days=self.settings.notifications.due_reminder_days,
            expire_holds=self.circ_service.expire_holds, config=self.circ_repo.get_config_value)
        # Send "reservation ready" e-mails right after a check-in / cancellation / expiry
        self.circ_service.after_notifications_created = self._dispatch_emails_async
        return True

    @property
    def role(self) -> str:
        return self.current_user.role if self.current_user else "GUEST"

    @property
    def current_user_id(self):
        return self.current_user.user_id if self.current_user else None

    # ------------------------------------------------------------------
    # Notification jobs (FR-14)
    # ------------------------------------------------------------------
    def run_notification_jobs(self) -> dict:
        summary = self.notification_service.run_scheduled_jobs()
        summary["email_enabled"] = self.notification_service.email_enabled
        summary["emails_queued"] = self._dispatch_emails_async()
        return summary

    def _periodic_jobs(self):
        try:
            self.run_notification_jobs()
        except Exception as exc:
            print("Notification job failed:", exc)
        minutes = max(1, self.settings.notifications.job_interval_minutes)
        self.after(minutes * 60 * 1000, self._periodic_jobs)

    def _dispatch_emails_async(self) -> int:
        """Read the outbox on the UI thread, send via SMTP in a worker thread, mark as sent afterwards."""
        svc = self.notification_service
        if not svc.email_enabled or self._email_busy:
            return 0
        pending = svc.fetch_pending_emails()
        if not pending:
            return 0
        self._email_busy = True
        threading.Thread(target=lambda: self._email_results.put(svc.send_emails(pending)), daemon=True).start()
        return len(pending)

    def _poll_email_results(self):
        try:
            while True:
                result = self._email_results.get_nowait()
                self._email_busy = False
                self.notification_service.mark_sent(result["sent_ids"])
                for err in result["errors"]:
                    print("E-mail error:", err)
        except queue.Empty:
            pass
        self.after(500, self._poll_email_results)

    # ------------------------------------------------------------------
    # Session
    # ------------------------------------------------------------------
    def _clear_window(self):
        for w in self.winfo_children():
            if not isinstance(w, tk.Toplevel):
                w.destroy()
        self.frames = {}
        self.nav_buttons = {}
        self.current_btn = None

    def show_login(self):
        self._clear_window()
        self.current_user = None
        self.auth_service.logout()
        LoginView(self, self.auth_service, on_login=self._on_login, on_guest=self._enter_as_guest).pack(
            fill=BOTH, expand=True)

    def _on_login(self, user):
        self.current_user = user
        self._open_workspace()

    def _enter_as_guest(self):
        self.current_user = None
        self._open_workspace()

    def logout(self):
        if self.current_user and not messagebox.askyesno("Log out", "Do you want to log out?"):
            return
        self.show_login()

    def _open_workspace(self):
        self._clear_window()
        self.setup_sidebar()
        self.setup_main_content()
        first = "dashboard" if self.role in ("LIBRARIAN", "ADMIN") else "catalog"
        self.on_nav_click(first, self.nav_buttons[first])

    def _on_profile_changed(self, updated_user):
        self.current_user = updated_user
        self.lbl_user_name.config(text=updated_user.full_name)

    # ------------------------------------------------------------------
    # Sidebar
    # ------------------------------------------------------------------
    def setup_sidebar(self):
        self.sidebar = tk.Frame(self, bg=self.COLOR_SIDEBAR_BG, width=260)
        self.sidebar.pack(side=LEFT, fill=Y)
        self.sidebar.pack_propagate(False)

        tk.Label(self.sidebar, text="📚 LMS System", font=("Segoe UI", 18, "bold"), bg=self.COLOR_SIDEBAR_BG,
                 fg=self.COLOR_SIDEBAR_TEXT_ACTIVE, anchor="w").pack(fill=X, padx=25, pady=(30, 40))
        tk.Label(self.sidebar, text="WORKSPACE", font=("Segoe UI", 9, "bold"), bg=self.COLOR_SIDEBAR_BG,
                 fg=self.COLOR_SIDEBAR_TEXT_INACTIVE, anchor="w").pack(fill=X, padx=25, pady=(0, 10))

        for key, (text, roles) in MENU.items():
            if self.role not in roles:
                continue
            btn = tk.Button(self.sidebar, text=text, font=("Segoe UI", 11), bg=self.COLOR_SIDEBAR_BG,
                            fg=self.COLOR_SIDEBAR_TEXT_INACTIVE, bd=0, anchor="w", padx=25, pady=8,
                            activebackground=self.COLOR_SIDEBAR_HOVER,
                            activeforeground=self.COLOR_SIDEBAR_TEXT_ACTIVE, cursor="hand2")
            btn.pack(fill=X, padx=10, pady=2)
            btn.bind("<Button-1>", lambda e, k=key, b=btn: self.on_nav_click(k, b))
            self.nav_buttons[key] = btn

        bottom = tk.Frame(self.sidebar, bg=self.COLOR_SIDEBAR_BG)
        bottom.pack(side=BOTTOM, fill=X, pady=20)
        tk.Frame(bottom, bg=self.COLOR_SIDEBAR_HOVER, height=1).pack(fill=X, padx=20, pady=15)
        user_frame = tk.Frame(bottom, bg=self.COLOR_SIDEBAR_BG)
        user_frame.pack(fill=X, padx=25)
        tk.Label(user_frame, text="👤", font=("Segoe UI", 20), bg=self.COLOR_SIDEBAR_BG, fg="#e5a059").pack(side=LEFT)
        info = tk.Frame(user_frame, bg=self.COLOR_SIDEBAR_BG)
        info.pack(side=LEFT, padx=10)
        name = self.current_user.full_name if self.current_user else "Guest"
        sub = ROLE_LABEL[self.role] + (f"\n{self.current_user.card_number}" if self.current_user else "")
        self.lbl_user_name = tk.Label(info, text=name, font=("Segoe UI", 10, "bold"), bg=self.COLOR_SIDEBAR_BG,
                                      fg=self.COLOR_SIDEBAR_TEXT_ACTIVE, anchor="w")
        self.lbl_user_name.pack(anchor="w")
        tk.Label(info, text=sub, font=("Segoe UI", 9), bg=self.COLOR_SIDEBAR_BG, justify="left",
                 fg=self.COLOR_SIDEBAR_TEXT_INACTIVE, anchor="w").pack(anchor="w")
        tk.Button(bottom, text="⎋  Log out" if self.current_user else "→  Log in", font=("Segoe UI", 10, "bold"),
                  bg=self.COLOR_SIDEBAR_HOVER, fg=self.COLOR_SIDEBAR_TEXT_ACTIVE, bd=0, pady=6,
                  activebackground="#2d5c50", activeforeground="white",
                  cursor="hand2", command=self.logout).pack(fill=X, padx=25, pady=(12, 0))

    def setup_main_content(self):
        self.main_content = tk.Frame(self, bg=self.COLOR_MAIN_BG)
        self.main_content.pack(side=RIGHT, fill=BOTH, expand=True)

    def on_nav_click(self, view_key, btn_widget):
        if self.current_btn:
            self.current_btn.configure(bg=self.COLOR_SIDEBAR_BG, fg=self.COLOR_SIDEBAR_TEXT_INACTIVE)
        btn_widget.configure(bg=self.COLOR_SIDEBAR_HOVER, fg=self.COLOR_SIDEBAR_TEXT_ACTIVE)
        self.current_btn = btn_widget
        self.show_view(view_key)

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------
    def show_view(self, view_key):
        if view_key in MENU and self.role not in MENU[view_key][1]:
            messagebox.showwarning("Access denied", "You do not have permission to open this page.")
            return
        for widget in self.main_content.winfo_children():
            widget.pack_forget()
        user = lambda: self.current_user

        if view_key == "dashboard":
            if "dashboard" not in self.frames:
                self.frames["dashboard"] = DashboardView(
                    self.main_content, self.COLOR_MAIN_BG,
                    nav_callback=lambda v: self.on_nav_click(v, self.nav_buttons[v]),
                    circ_service=self.circ_service, current_user_provider=user)
            else:
                self.frames["dashboard"].refresh_data()
            frame = self.frames["dashboard"]

        elif view_key in ("catalog", "members"):
            if "catalog" not in self.frames:
                self.frames["catalog"] = AuthCatalogView(
                    self.main_content, catalog_service=self.catalog_service, auth_service=self.auth_service,
                    user_service=self.user_service, circ_service=self.circ_service, current_user_provider=user)
            frame = self.frames["catalog"]
            frame.select_mode(view_key)

        elif view_key == "profile":
            if "profile" not in self.frames:
                self.frames["profile"] = MemberProfileView(
                    self.main_content, self.auth_service, self.circ_service, user, self.COLOR_MAIN_BG,
                    on_profile_changed=self._on_profile_changed, fine_service=self.report_service,
                    notification_service=getattr(self, "notification_service", None))
            else:
                self.frames["profile"].refresh()
            frame = self.frames["profile"]

        elif view_key == "circulation":
            if "circulation" not in self.frames:
                self.frames["circulation"] = CirculationView(
                    self.main_content, service=self.circ_service, bg_color=self.COLOR_MAIN_BG,
                    current_user_provider=user, auth_service=self.auth_service)
            else:
                self.frames["circulation"].refresh_tables()
            frame = self.frames["circulation"]

        elif view_key == "fines":
            if "fines" not in self.frames:
                self.frames["fines"] = FineDeskView(self.main_content, self.report_service, user, self.COLOR_MAIN_BG)
            else:
                self.frames["fines"].refresh()
            frame = self.frames["fines"]

        elif view_key == "reports":
            if "reports" not in self.frames:
                self.frames["reports"] = ReportConfigView(
                    self.main_content, self.report_service, self.current_user_id,
                    can_edit_config=self.role == "ADMIN", current_user_provider=user,
                    report_service=getattr(self, "analytics_service", None),
                    notification_runner=self.run_notification_jobs if getattr(self, "notification_service", None) else None,
                    bg_color=self.COLOR_MAIN_BG)
            frame = self.frames["reports"]
        else:
            return
        frame.pack(fill=BOTH, expand=True)


if __name__ == "__main__":
    app = MainWindow()
    app.mainloop()
