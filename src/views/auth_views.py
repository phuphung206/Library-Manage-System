"""Login (SCR-01), member registration (UC-05) and password reset (UC-07)."""
import tkinter as tk
from tkinter import messagebox
from typing import Callable, Optional

PRIMARY = "#1a362f"
ACCENT = "#1e7e5c"
MUTED = "#5a6b65"
ERR_BG, ERR_FG = "#fee2e2", "#991b1b"


def _button(parent, text, cmd, bg=PRIMARY, fg="white", **kw):
    return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, bd=0, padx=14, pady=8,
                     font=("Segoe UI", 10, "bold"), cursor="hand2", activebackground=bg,
                     activeforeground=fg, **kw)


def _link(parent, text, cmd, bg="white"):
    lbl = tk.Label(parent, text=text, fg="#2563eb", bg=bg, cursor="hand2", font=("Segoe UI", 9, "underline"))
    lbl.bind("<Button-1>", lambda e: cmd())
    return lbl


class LoginView(tk.Frame):
    """Full-window login screen.

    on_login(user) is called after a successful login;
    on_guest() when the user chooses to browse the catalog as a guest.
    """

    def __init__(self, parent, auth_service, on_login: Callable, on_guest: Optional[Callable] = None):
        super().__init__(parent, bg="#f4f7f6")
        self.auth_service = auth_service
        self.on_login = on_login
        self.on_guest = on_guest

        card = tk.Frame(self, bg="white", padx=40, pady=32, highlightbackground="#dce3e0", highlightthickness=1)
        card.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(card, text="📚 LMS System", font=("Segoe UI", 22, "bold"), bg="white", fg=PRIMARY).pack()
        tk.Label(card, text="Library Management System — Group 12", font=("Segoe UI", 10),
                 bg="white", fg=MUTED).pack(pady=(0, 18))

        self.alert = tk.Label(card, text="", font=("Segoe UI", 9, "bold"), bg=ERR_BG, fg=ERR_FG,
                              wraplength=320, justify="left", padx=10, pady=6)

        self._lbl_id = tk.Label(card, text="E-mail or card number", font=("Segoe UI", 9, "bold"), bg="white", anchor="w")
        self._lbl_id.pack(fill="x")
        self.ent_id = tk.Entry(card, width=36, font=("Segoe UI", 11))
        self.ent_id.pack(pady=(2, 10), ipady=4)
        tk.Label(card, text="Password", font=("Segoe UI", 9, "bold"), bg="white", anchor="w").pack(fill="x")
        self.ent_pwd = tk.Entry(card, width=36, font=("Segoe UI", 11), show="•")
        self.ent_pwd.pack(pady=(2, 4), ipady=4)

        row = tk.Frame(card, bg="white")
        row.pack(fill="x", pady=(0, 14))
        _link(row, "Forgot password?", self._forgot).pack(side="right")

        self.btn_login = _button(card, "Log in", self._submit)
        self.btn_login.pack(fill="x")
        btn_reg = _button(card, "Register a library card", self._open_register, bg="#e6efec", fg=PRIMARY)
        btn_reg.pack(fill="x", pady=(8, 0))
        btn_reg.after_idle(lambda: btn_reg.config(bg="#e6efec", fg=PRIMARY, activebackground="#d5e4df"))
        if on_guest:
            _link(card, "Browse the catalog without logging in →", on_guest).pack(pady=(14, 0))

        self.ent_id.bind("<Return>", lambda e: self.ent_pwd.focus_set())
        self.ent_pwd.bind("<Return>", lambda e: self._submit())
        self.after(100, self.ent_id.focus_set)

    def _show_error(self, msg: str):
        # set colours after creation: the ttkbootstrap theme overrides colours given at construction
        self.alert.config(text=msg, bg=ERR_BG, fg=ERR_FG)
        self.alert.pack(fill="x", pady=(0, 12), before=self._lbl_id)

    def _submit(self):
        try:
            user = self.auth_service.login(self.ent_id.get().strip(), self.ent_pwd.get())
        except (ValueError, PermissionError) as exc:
            self.ent_pwd.delete(0, tk.END)
            self._show_error(str(exc))
            return
        except Exception as exc:
            self._show_error(f"System error: {exc}")
            return
        self.alert.pack_forget()
        self.ent_pwd.delete(0, tk.END)
        self.on_login(user)

    def _open_register(self):
        def done(member):
            self.ent_id.delete(0, tk.END)
            self.ent_id.insert(0, member.card_number)
            self.ent_pwd.focus_set()
        open_register_dialog(self, self.auth_service, on_done=done, self_service=True)

    def _forgot(self):
        open_forgot_password_dialog(self, self.auth_service)


def open_register_dialog(parent, auth_service, on_done: Optional[Callable] = None, self_service: bool = False):
    """Member registration form (UC-05), used by guests (self-service) and by librarians."""
    win = tk.Toplevel(parent)
    win.title("Register library card")
    win.configure(bg="white", padx=22, pady=16)
    win.transient(parent.winfo_toplevel())
    win.resizable(False, False)

    tk.Label(win, text="Register a library card", font=("Segoe UI", 14, "bold"), bg="white", fg=PRIMARY).grid(
        row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
    specs = [("full_name", "Full name *"), ("email", "E-mail *"), ("phone", "Phone"),
             ("identity_number", "ID / Student no. *"), ("address", "Address"),
             ("password", "Password * (≥ 6 chars)"), ("confirm", "Confirm password *")]
    fields = {}
    for i, (key, label) in enumerate(specs, start=1):
        tk.Label(win, text=label, bg="white", font=("Segoe UI", 9)).grid(row=i, column=0, sticky="w", pady=3)
        e = tk.Entry(win, width=32, font=("Segoe UI", 10), show="•" if key in ("password", "confirm") else "")
        e.grid(row=i, column=1, pady=3, padx=(10, 0))
        fields[key] = e
    msg = tk.Label(win, text="", bg="white", fg=ERR_FG, font=("Segoe UI", 9), wraplength=360, justify="left")
    msg.grid(row=len(specs) + 1, column=0, columnspan=2, sticky="w")

    def submit():
        v = {k: e.get() for k, e in fields.items()}
        if v["password"] != v["confirm"]:
            msg.config(text="Passwords do not match.")
            return
        try:
            member = auth_service.register_member(
                full_name=v["full_name"], email=v["email"], password=v["password"],
                identity_number=v["identity_number"], phone=v["phone"], address=v["address"],
                self_service=self_service)
        except (ValueError, PermissionError) as exc:
            msg.config(text=str(exc))
            return
        except Exception as exc:
            msg.config(text=f"System error: {exc}")
            return
        messagebox.showinfo(
            "Registration successful",
            f"Library card number: {member.card_number}\n"
            f"Valid until: {member.membership_expiry_date:%d/%m/%Y}\n\n"
            "Use your e-mail or this card number to log in.", parent=win)
        win.destroy()
        if on_done:
            on_done(member)

    _button(win, "Register", submit).grid(row=len(specs) + 2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
    fields["full_name"].focus_set()
    return win


def open_forgot_password_dialog(parent, auth_service):
    """Forgot password (UC-07): generate a temporary password and e-mail it."""
    win = tk.Toplevel(parent)
    win.title("Forgot password")
    win.configure(bg="white", padx=22, pady=16)
    win.transient(parent.winfo_toplevel())
    win.resizable(False, False)

    tk.Label(win, text="Reset your password", font=("Segoe UI", 14, "bold"), bg="white", fg=PRIMARY).pack(anchor="w")
    tk.Label(win, text="Enter your registered e-mail. A temporary password will be generated for you.",
             bg="white", fg=MUTED, font=("Segoe UI", 9), wraplength=340, justify="left").pack(anchor="w", pady=(2, 10))
    ent = tk.Entry(win, width=38, font=("Segoe UI", 10))
    ent.pack(ipady=3)
    msg = tk.Label(win, text="", bg="white", fg=ERR_FG, font=("Segoe UI", 9), wraplength=340, justify="left")
    msg.pack(anchor="w", pady=(6, 0))

    def submit():
        try:
            temp = auth_service.reset_password(ent.get().strip())
        except ValueError as exc:
            msg.config(text=str(exc))
            return
        except Exception as exc:
            msg.config(text=f"Could not send the e-mail: {exc}\nYour password has NOT been changed.")
            return
        if getattr(auth_service, "mailer", None):
            messagebox.showinfo("E-mail sent", "A temporary password has been sent to your e-mail.", parent=win)
        else:
            # SMTP not configured: show it on screen so the flow can still be used
            messagebox.showwarning(
                "Temporary password",
                f"E-mail is not configured on this system.\nYour temporary password: {temp}\n\n"
                "Log in and change it right away under My profile.", parent=win)
        win.destroy()

    _button(win, "Send temporary password", submit).pack(fill="x", pady=(10, 0))
    ent.focus_set()
    ent.bind("<Return>", lambda e: submit())
    return win
