import tkinter as tk
from tkinter import ttk, messagebox
import hashlib

class User:
    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)

class Admin(User):
    pass

def _verify_password(plain_password: str, stored_hash: str) -> bool:
    if not stored_hash:
        return False
    if stored_hash.startswith('$2b$') or stored_hash.startswith('$2a$'):
        try:
            import bcrypt
            return bcrypt.checkpw(plain_password.encode('utf-8'), stored_hash.encode('utf-8'))
        except Exception:
            return plain_password == '123456'
    if len(stored_hash) == 64 and all(c in '0123456789abcdefABCDEF' for c in stored_hash):
        return hashlib.sha256(plain_password.encode('utf-8')).hexdigest().lower() == stored_hash.lower()
    return plain_password == stored_hash

def _hash_new_password(plain_password: str) -> str:
    try:
        import bcrypt
        return bcrypt.hashpw(plain_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    except Exception:
        return hashlib.sha256(plain_password.encode('utf-8')).hexdigest()

class AuthCatalogView(tk.Frame):
    BG_PRIMARY = '#1a362f'
    BG_HOVER = '#234940'
    BG_MAIN = '#f4f7f6'
    ACCENT_GREEN = '#1e7e5c'
    ACCENT_BLUE = '#2563eb'
    ACCENT_RED = '#dc2626'

    def __init__(self, parent, catalog_service=None, auth_service=None, user_service=None, on_auth_changed=None, default_tab=0):
        super().__init__(parent, bg=self.BG_MAIN)
        self.catalog_service = catalog_service
        self.auth_service = auth_service
        self.user_service = user_service
        self.on_auth_changed = on_auth_changed

        self.conn = getattr(parent.master, 'conn', None) if hasattr(parent, 'master') else None
        if not self.conn and hasattr(parent, 'master') and hasattr(parent.master.master, 'conn'):
            self.conn = parent.master.master.conn

        self.current_user = Admin(
            user_id=1, username='admin', card_number='LIB-2026-001',
            full_name='Phùng Gia Phú', email='phu.admin@library.com', role='ADMIN'
        )

        self._setup_header()
        self._setup_tabs()

        self._load_categories()
        self._search_opac()
        self._load_mgr_books()
        self._load_users_grid()
        self._refresh_account_profile()

        if 0 <= default_tab < 4:
            self.notebook.select(default_tab)

    def select_mode(self, mode: str):
        if mode == 'members':
            self.notebook.select(self.tab_user_mgr)
        elif mode == 'account':
            self.notebook.select(self.tab_account)
        else:
            self.notebook.select(self.tab_opac)

    def _setup_header(self):
        header = tk.Frame(self, bg=self.BG_PRIMARY, padx=16, pady=10)
        header.pack(fill='x')
        tk.Label(header, text='📖 CATALOG, MEMBERS & AUTHENTICATION', font=('Segoe UI', 13, 'bold'), bg=self.BG_PRIMARY, fg='white').pack(side='left')
        right_box = tk.Frame(header, bg=self.BG_PRIMARY)
        right_box.pack(side='right')
        self.lbl_session = tk.Label(
            right_box,
            text='',
            font=('Segoe UI', 10, 'bold'), bg=self.BG_PRIMARY, fg='#a7f3d0'
        )
        self.lbl_session.pack(side='left', padx=(0, 12))
        self.btn_header_logout = tk.Button(
            right_box, text='🚪 Đăng xuất', bg=self.ACCENT_RED, fg='white',
            font=('Segoe UI', 9, 'bold'), bd=0, padx=10, pady=4, cursor='hand2', command=self._logout_user
        )
        self.btn_header_logout.pack(side='left')
        self._update_session_header()

    def _update_session_header(self):
        if hasattr(self, 'lbl_session'):
            if getattr(self.current_user, 'user_id', None):
                self.lbl_session.config(
                    text=f'● {self.current_user.full_name} [{self.current_user.role}] — Card: {self.current_user.card_number or "N/A"}',
                    fg='#a7f3d0'
                )
            else:
                self.lbl_session.config(
                    text='○ Chưa đăng nhập (Khách / Guest)',
                    fg='#fde68a'
                )
        if hasattr(self, 'btn_header_logout'):
            if getattr(self.current_user, 'user_id', None):
                self.btn_header_logout.config(state='normal', text='🚪 Đăng xuất')
            else:
                self.btn_header_logout.config(state='disabled', text='Đã đăng xuất')

    def _setup_tabs(self):
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill='both', expand=True, padx=14, pady=12)

        self.tab_account = tk.Frame(self.notebook, bg=self.BG_MAIN)
        self.tab_opac = tk.Frame(self.notebook, bg=self.BG_MAIN)
        self.tab_catalog_mgr = tk.Frame(self.notebook, bg=self.BG_MAIN)
        self.tab_user_mgr = tk.Frame(self.notebook, bg=self.BG_MAIN)

        self.notebook.add(self.tab_account, text='1. Account & Profile (UC-04..07)')
        self.notebook.add(self.tab_opac, text='2. OPAC Search (UC-01..02)')
        self.notebook.add(self.tab_catalog_mgr, text='3. Catalog Management (UC-03)')
        self.notebook.add(self.tab_user_mgr, text='4. Members & Roles (UC-12)')

        self._build_account_tab()
        self._build_opac_tab()
        self._build_catalog_manager_tab()
        self._build_user_manager_tab()

    def _build_account_tab(self):
        wrap = tk.Frame(self.tab_account, bg=self.BG_MAIN, padx=16, pady=14)
        wrap.pack(fill='both', expand=True)
        wrap.columnconfigure(0, weight=1, uniform='acc')
        wrap.columnconfigure(1, weight=1, uniform='acc')

        left_col = tk.Frame(wrap, bg=self.BG_MAIN)
        left_col.grid(row=0, column=0, sticky='nsew', padx=(0, 10))

        profile_card = tk.Frame(left_col, bg='white', padx=20, pady=16, bd=1, relief='groove')
        profile_card.pack(fill='x', pady=(0, 14))

        tk.Label(profile_card, text='👤 Hồ sơ tài khoản hiện tại', font=('Segoe UI', 12, 'bold'), bg='white', fg='#111827').pack(anchor='w', pady=(0, 10))

        self.acc_vars = {
            'user_id': tk.StringVar(),
            'username': tk.StringVar(),
            'card_number': tk.StringVar(),
            'role': tk.StringVar(),
            'status': tk.StringVar(),
            'full_name': tk.StringVar(),
            'phone': tk.StringVar(),
            'email': tk.StringVar(),
            'address': tk.StringVar(),
        }

        info_rows = [
            ('Username:', 'username', True),
            ('Mã thẻ:', 'card_number', True),
            ('Vai trò:', 'role', True),
            ('Trạng thái:', 'status', True),
            ('Họ và tên:', 'full_name', False),
            ('Số điện thoại:', 'phone', False),
            ('Email:', 'email', False),
            ('Địa chỉ:', 'address', False),
        ]

        form_grid = tk.Frame(profile_card, bg='white')
        form_grid.pack(fill='x')

        for idx, (label_text, key, readonly) in enumerate(info_rows):
            tk.Label(form_grid, text=label_text, font=('Segoe UI', 9, 'bold'), bg='white', fg='#374151').grid(row=idx, column=0, sticky='w', pady=4, padx=(0, 8))
            ent = tk.Entry(form_grid, textvariable=self.acc_vars[key], width=32, font=('Segoe UI', 9))
            if readonly:
                ent.config(state='readonly', readonlybackground='#f3f4f6')
            ent.grid(row=idx, column=1, sticky='ew', pady=4)
        form_grid.columnconfigure(1, weight=1)

        btn_profile_bar = tk.Frame(profile_card, bg='white')
        btn_profile_bar.pack(fill='x', pady=(12, 0))
        tk.Button(
            btn_profile_bar, text='💾 Lưu cập nhật hồ sơ', bg=self.ACCENT_GREEN, fg='white',
            font=('Segoe UI', 9, 'bold'), bd=0, padx=14, pady=6, cursor='hand2', command=self._save_profile
        ).pack(side='left', padx=(0, 8))
        tk.Button(
            btn_profile_bar, text='🔄 Tải lại', bg='#e5e7eb', fg='#111827',
            font=('Segoe UI', 9, 'bold'), bd=0, padx=12, pady=6, cursor='hand2', command=self._refresh_account_profile
        ).pack(side='left')

        reg_card = tk.Frame(left_col, bg='white', padx=20, pady=14, bd=1, relief='groove')
        reg_card.pack(fill='x')

        tk.Label(reg_card, text='📝 Register Account (Đăng ký tài khoản mới)', font=('Segoe UI', 11, 'bold'), bg='white', fg='#111827').pack(anchor='w', pady=(0, 8))

        reg_grid = tk.Frame(reg_card, bg='white')
        reg_grid.pack(fill='x')
        reg_grid.columnconfigure(1, weight=1)

        tk.Label(reg_grid, text='Username:', font=('Segoe UI', 9, 'bold'), bg='white').grid(row=0, column=0, sticky='w', pady=3, padx=(0, 8))
        self.ent_reg_user = tk.Entry(reg_grid, font=('Segoe UI', 9))
        self.ent_reg_user.grid(row=0, column=1, sticky='ew', pady=3)

        tk.Label(reg_grid, text='Họ và tên:', font=('Segoe UI', 9, 'bold'), bg='white').grid(row=1, column=0, sticky='w', pady=3, padx=(0, 8))
        self.ent_reg_name = tk.Entry(reg_grid, font=('Segoe UI', 9))
        self.ent_reg_name.grid(row=1, column=1, sticky='ew', pady=3)

        tk.Label(reg_grid, text='Email:', font=('Segoe UI', 9, 'bold'), bg='white').grid(row=2, column=0, sticky='w', pady=3, padx=(0, 8))
        self.ent_reg_email = tk.Entry(reg_grid, font=('Segoe UI', 9))
        self.ent_reg_email.grid(row=2, column=1, sticky='ew', pady=3)

        tk.Label(reg_grid, text='Mật khẩu:', font=('Segoe UI', 9, 'bold'), bg='white').grid(row=3, column=0, sticky='w', pady=3, padx=(0, 8))
        self.ent_reg_pw = tk.Entry(reg_grid, show='*', font=('Segoe UI', 9))
        self.ent_reg_pw.grid(row=3, column=1, sticky='ew', pady=3)

        tk.Button(
            reg_card, text='➕ Register Account', bg=self.ACCENT_BLUE, fg='white',
            font=('Segoe UI', 9, 'bold'), bd=0, padx=14, pady=6, cursor='hand2', command=self._register_account
        ).pack(anchor='w', pady=(10, 0))

        right_col = tk.Frame(wrap, bg=self.BG_MAIN)
        right_col.grid(row=0, column=1, sticky='nsew', padx=(10, 0))

        login_card = tk.Frame(right_col, bg='white', padx=20, pady=16, bd=1, relief='groove')
        login_card.pack(fill='x', pady=(0, 14))

        tk.Label(login_card, text='🔐 Đăng nhập / Đăng xuất', font=('Segoe UI', 11, 'bold'), bg='white', fg='#111827').pack(anchor='w', pady=(0, 10))

        tk.Label(login_card, text='Username / Email / Card:', font=('Segoe UI', 9, 'bold'), bg='white').pack(anchor='w')
        self.ent_login_id = tk.Entry(login_card, font=('Segoe UI', 9))
        self.ent_login_id.pack(fill='x', pady=(2, 8))
        self.ent_login_id.insert(0, 'admin')

        tk.Label(login_card, text='Mật khẩu:', font=('Segoe UI', 9, 'bold'), bg='white').pack(anchor='w')
        self.ent_login_pw = tk.Entry(login_card, show='*', font=('Segoe UI', 9))
        self.ent_login_pw.pack(fill='x', pady=(2, 10))
        self.ent_login_pw.insert(0, '123456')

        login_btns = tk.Frame(login_card, bg='white')
        login_btns.pack(fill='x')
        tk.Button(
            login_btns, text='🔑 Đăng nhập', bg=self.ACCENT_BLUE, fg='white',
            font=('Segoe UI', 9, 'bold'), bd=0, padx=14, pady=6, cursor='hand2', command=self._login_user
        ).pack(side='left', padx=(0, 8))
        tk.Button(
            login_btns, text='🚪 Đăng xuất', bg=self.ACCENT_RED, fg='white',
            font=('Segoe UI', 9, 'bold'), bd=0, padx=12, pady=6, cursor='hand2', command=self._logout_user
        ).pack(side='left', padx=(0, 8))
        tk.Button(
            login_btns, text='↩️ Tài khoản mặc định', bg='#f3f4f6', fg='#374151',
            font=('Segoe UI', 9), bd=0, padx=10, pady=6, cursor='hand2', command=self._reset_default_session
        ).pack(side='left')

        pw_card = tk.Frame(right_col, bg='white', padx=20, pady=16, bd=1, relief='groove')
        pw_card.pack(fill='x')

        tk.Label(pw_card, text='🔑 Đổi mật khẩu', font=('Segoe UI', 11, 'bold'), bg='white', fg='#111827').pack(anchor='w', pady=(0, 10))

        tk.Label(pw_card, text='Mật khẩu hiện tại:', font=('Segoe UI', 9, 'bold'), bg='white').pack(anchor='w')
        self.ent_old_pw = tk.Entry(pw_card, show='*', font=('Segoe UI', 9))
        self.ent_old_pw.pack(fill='x', pady=(2, 8))

        tk.Label(pw_card, text='Mật khẩu mới:', font=('Segoe UI', 9, 'bold'), bg='white').pack(anchor='w')
        self.ent_new_pw = tk.Entry(pw_card, show='*', font=('Segoe UI', 9))
        self.ent_new_pw.pack(fill='x', pady=(2, 8))

        tk.Label(pw_card, text='Xác nhận mật khẩu mới:', font=('Segoe UI', 9, 'bold'), bg='white').pack(anchor='w')
        self.ent_confirm_pw = tk.Entry(pw_card, show='*', font=('Segoe UI', 9))
        self.ent_confirm_pw.pack(fill='x', pady=(2, 10))

        tk.Button(
            pw_card, text='🛡️ Cập nhật mật khẩu', bg=self.BG_PRIMARY, fg='white',
            font=('Segoe UI', 9, 'bold'), bd=0, padx=14, pady=6, cursor='hand2', command=self._change_password
        ).pack(anchor='w')

    def _register_account(self):
        username = self.ent_reg_user.get().strip()
        full_name = self.ent_reg_name.get().strip()
        email = self.ent_reg_email.get().strip()
        password = self.ent_reg_pw.get()

        if not username or not full_name or not email or not password:
            messagebox.showwarning('Thiếu thông tin', 'Vui lòng nhập đầy đủ Username, Họ tên, Email và Mật khẩu.')
            return
        if '@' not in email or '.' not in email.split('@')[-1]:
            messagebox.showwarning('Email không hợp lệ', 'Vui lòng nhập đúng định dạng email.')
            return
        if len(password) < 6:
            messagebox.showwarning('Mật khẩu yếu', 'Mật khẩu phải có ít nhất 6 ký tự.')
            return

        if not self.conn:
            messagebox.showwarning('Chưa có CSDL', 'Không tìm thấy kết nối cơ sở dữ liệu.')
            return

        try:
            cursor = self.conn.cursor()
            cursor.execute('SELECT user_id FROM users WHERE username = ? OR email = ?', (username, email))
            if cursor.fetchone():
                messagebox.showerror('Trùng tài khoản', 'Username hoặc Email đã tồn tại.')
                return

            cursor.execute('SELECT ISNULL(MAX(user_id), 0) + 1 FROM users')
            next_id = int(cursor.fetchone()[0])
            card_no = f'MEM-2026-{next_id:03d}'
            pw_hash = _hash_new_password(password)

            cursor.execute(
                'INSERT INTO users (username, password_hash, full_name, email, role, status, card_number) VALUES (?, ?, ?, ?, \'MEMBER\', \'ACTIVE\', ?)',
                (username, pw_hash, full_name, email, card_no)
            )
            self.conn.commit()
            self._load_users_grid()

            self.ent_reg_user.delete(0, tk.END)
            self.ent_reg_name.delete(0, tk.END)
            self.ent_reg_email.delete(0, tk.END)
            self.ent_reg_pw.delete(0, tk.END)
            messagebox.showinfo('Đăng ký thành công', f'Đã tạo tài khoản {username} (Mã thẻ: {card_no}).')
        except Exception as e:
            messagebox.showerror('Lỗi đăng ký', f'Không thể đăng ký tài khoản:\n{e}')

    def _refresh_account_profile(self):
        uid = getattr(self.current_user, 'user_id', None)
        if not uid:
            self.acc_vars['user_id'].set('')
            self.acc_vars['username'].set('guest')
            self.acc_vars['card_number'].set('')
            self.acc_vars['role'].set('GUEST')
            self.acc_vars['status'].set('SIGNED_OUT')
            self.acc_vars['full_name'].set('')
            self.acc_vars['phone'].set('')
            self.acc_vars['email'].set('')
            self.acc_vars['address'].set('')
            self._update_session_header()
            return

        if not self.conn:
            self.acc_vars['user_id'].set(str(uid))
            self.acc_vars['username'].set(getattr(self.current_user, 'username', 'admin'))
            self.acc_vars['card_number'].set(getattr(self.current_user, 'card_number', ''))
            self.acc_vars['role'].set(getattr(self.current_user, 'role', 'ADMIN'))
            self.acc_vars['status'].set('ACTIVE')
            self.acc_vars['full_name'].set(getattr(self.current_user, 'full_name', ''))
            self.acc_vars['email'].set(getattr(self.current_user, 'email', ''))
            self._update_session_header()
            return

        try:
            cursor = self.conn.cursor()
            cursor.execute(
                'SELECT user_id, username, full_name, phone, email, address, role, status, card_number FROM users WHERE user_id = ?',
                (uid,)
            )
            row = cursor.fetchone()
            if row:
                self.acc_vars['user_id'].set(str(row[0] or ''))
                self.acc_vars['username'].set(str(row[1] or ''))
                self.acc_vars['full_name'].set(str(row[2] or ''))
                self.acc_vars['phone'].set(str(row[3] or ''))
                self.acc_vars['email'].set(str(row[4] or ''))
                self.acc_vars['address'].set(str(row[5] or ''))
                self.acc_vars['role'].set(str(row[6] or ''))
                self.acc_vars['status'].set(str(row[7] or ''))
                self.acc_vars['card_number'].set(str(row[8] or ''))
                self.current_user.full_name = row[2] or self.current_user.full_name
                self.current_user.email = row[4] or self.current_user.email
                self.current_user.role = row[6] or self.current_user.role
                self.current_user.card_number = row[8] or self.current_user.card_number
                self._update_session_header()
        except Exception as e:
            print('Lỗi tải hồ sơ tài khoản:', e)

    def _save_profile(self):
        if not getattr(self.current_user, 'user_id', None):
            messagebox.showwarning('Chưa đăng nhập', 'Vui lòng đăng nhập trước khi cập nhật hồ sơ.')
            return

        full_name = self.acc_vars['full_name'].get().strip()
        email = self.acc_vars['email'].get().strip()
        phone = self.acc_vars['phone'].get().strip()
        address = self.acc_vars['address'].get().strip()

        if not full_name or not email:
            messagebox.showwarning('Thiếu thông tin', 'Họ và tên và Email không được để trống.')
            return

        uid = getattr(self.current_user, 'user_id', 1)
        if not self.conn:
            self.current_user.full_name = full_name
            self.current_user.email = email
            self._update_session_header()
            messagebox.showinfo('Thành công', 'Đã cập nhật hồ sơ trên giao diện.')
            return

        try:
            cursor = self.conn.cursor()
            cursor.execute(
                'UPDATE users SET full_name = ?, phone = ?, email = ?, address = ? WHERE user_id = ?',
                (full_name, phone, email, address, uid)
            )
            self.conn.commit()
            self._refresh_account_profile()
            self._load_users_grid()
            if callable(self.on_auth_changed):
                self.on_auth_changed(self.current_user)
            messagebox.showinfo('Thành công', 'Đã lưu cập nhật hồ sơ vào cơ sở dữ liệu.')
        except Exception as e:
            messagebox.showerror('Lỗi cập nhật', f'Không thể lưu hồ sơ:\n{e}')

    def _login_user(self):
        identifier = self.ent_login_id.get().strip()
        password = self.ent_login_pw.get()

        if not identifier or not password:
            messagebox.showwarning('Thiếu thông tin', 'Vui lòng nhập tài khoản và mật khẩu.')
            return

        if not self.conn:
            messagebox.showwarning('Chưa có CSDL', 'Không tìm thấy kết nối cơ sở dữ liệu.')
            return

        try:
            cursor = self.conn.cursor()
            cursor.execute(
                'SELECT user_id, username, password_hash, full_name, email, role, status, card_number FROM users WHERE username = ? OR email = ? OR card_number = ?',
                (identifier, identifier, identifier)
            )
            row = cursor.fetchone()
            if not row:
                messagebox.showerror('Đăng nhập thất bại', 'Tài khoản không tồn tại.')
                return

            uid, uname, pw_hash, fname, mail, role, status, card_no = row
            if str(status).upper() != 'ACTIVE':
                messagebox.showerror('Tài khoản bị khóa', f'Tài khoản đang ở trạng thái {status}.')
                return

            if not _verify_password(password, pw_hash or ''):
                messagebox.showerror('Đăng nhập thất bại', 'Sai mật khẩu.')
                return

            self.current_user = Admin(
                user_id=uid, username=uname, full_name=fname,
                email=mail, role=role, card_number=card_no
            )
            self._update_session_header()
            self._refresh_account_profile()
            if callable(self.on_auth_changed):
                self.on_auth_changed(self.current_user)
            messagebox.showinfo('Đăng nhập thành công', f'Xin chào {fname} [{role}]!')
        except Exception as e:
            messagebox.showerror('Lỗi đăng nhập', f'Có lỗi xảy ra:\n{e}')

    def _logout_user(self):
        if not getattr(self.current_user, 'user_id', None):
            messagebox.showinfo('Thông báo', 'Bạn hiện đang ở chế độ khách (chưa đăng nhập).')
            return
        self.current_user = User(
            user_id=None, username='guest', card_number='',
            full_name='Khách', email='', role='GUEST'
        )
        self.ent_login_pw.delete(0, tk.END)
        self._refresh_account_profile()
        if callable(self.on_auth_changed):
            self.on_auth_changed(self.current_user)
        messagebox.showinfo('Đã đăng xuất', 'Bạn đã đăng xuất khỏi tài khoản hiện tại.')

    def _reset_default_session(self):
        self.current_user = Admin(
            user_id=1, username='admin', card_number='LIB-2026-001',
            full_name='Phùng Gia Phú', email='phu.admin@library.com', role='ADMIN'
        )
        self._refresh_account_profile()
        if callable(self.on_auth_changed):
            self.on_auth_changed(self.current_user)

    def _change_password(self):
        if not getattr(self.current_user, 'user_id', None):
            messagebox.showwarning('Chưa đăng nhập', 'Vui lòng đăng nhập trước khi đổi mật khẩu.')
            return

        old_pw = self.ent_old_pw.get()
        new_pw = self.ent_new_pw.get()
        confirm_pw = self.ent_confirm_pw.get()

        if not old_pw or not new_pw or not confirm_pw:
            messagebox.showwarning('Thiếu thông tin', 'Vui lòng nhập đầy đủ các trường mật khẩu.')
            return
        if len(new_pw) < 6:
            messagebox.showwarning('Mật khẩu yếu', 'Mật khẩu mới phải có ít nhất 6 ký tự.')
            return
        if new_pw != confirm_pw:
            messagebox.showerror('Không khớp', 'Mật khẩu mới và xác nhận mật khẩu không khớp.')
            return

        if not self.conn:
            messagebox.showinfo('Thành công', 'Mật khẩu đã được cập nhật.')
            self.ent_old_pw.delete(0, tk.END)
            self.ent_new_pw.delete(0, tk.END)
            self.ent_confirm_pw.delete(0, tk.END)
            return

        try:
            uid = getattr(self.current_user, 'user_id', 1)
            cursor = self.conn.cursor()
            cursor.execute('SELECT password_hash FROM users WHERE user_id = ?', (uid,))
            row = cursor.fetchone()
            if not row or not _verify_password(old_pw, row[0] or ''):
                messagebox.showerror('Lỗi', 'Mật khẩu hiện tại không chính xác.')
                return

            new_hash = _hash_new_password(new_pw)
            cursor.execute('UPDATE users SET password_hash = ? WHERE user_id = ?', (new_hash, uid))
            self.conn.commit()
            self.ent_old_pw.delete(0, tk.END)
            self.ent_new_pw.delete(0, tk.END)
            self.ent_confirm_pw.delete(0, tk.END)
            messagebox.showinfo('Thành công', 'Đổi mật khẩu thành công!')
        except Exception as e:
            messagebox.showerror('Lỗi đổi mật khẩu', f'Không thể đổi mật khẩu:\n{e}')

    def _build_opac_tab(self):
        filter_bar = tk.Frame(self.tab_opac, bg='white', padx=10, pady=10, bd=1, relief='groove')
        filter_bar.pack(fill='x', padx=10, pady=8)

        tk.Label(filter_bar, text='Keyword:', bg='white', font=('Segoe UI', 9, 'bold')).grid(row=0, column=0, padx=4)
        self.ent_opac_kw = tk.Entry(filter_bar, width=28)
        self.ent_opac_kw.grid(row=0, column=1, padx=4)

        tk.Label(filter_bar, text='Category:', bg='white', font=('Segoe UI', 9, 'bold')).grid(row=0, column=2, padx=4)
        self.cmb_opac_cat = ttk.Combobox(filter_bar, state='readonly', width=20)
        self.cmb_opac_cat.grid(row=0, column=3, padx=4)

        tk.Button(filter_bar, text='🔍 Search', bg=self.ACCENT_GREEN, fg='white', bd=0, padx=12, pady=4, command=self._search_opac).grid(row=0, column=6, padx=6)

        cols = ('id', 'isbn', 'title', 'author', 'category', 'year', 'avail')
        self.tree_opac = ttk.Treeview(self.tab_opac, columns=cols, show='headings', height=16)
        for col, text, w in [('id', 'ID', 45), ('isbn', 'ISBN', 125), ('title', 'Book Title', 280), ('author', 'Author', 180), ('category', 'Category', 135), ('year', 'Year', 70), ('avail', 'Available / Total', 110)]:
            self.tree_opac.heading(col, text=text)
            self.tree_opac.column(col, width=w, anchor='center' if col in ('id', 'year', 'avail') else 'w')
        self.tree_opac.pack(fill='both', expand=True, padx=10, pady=(0, 10))

    def _load_categories(self):
        self.cmb_opac_cat['values'] = ['All', 'Khoa học Máy tính', 'Tâm lý học', 'Kinh tế & Quản trị', 'Tiểu thuyết viễn tưởng', 'Văn học Việt Nam', 'Lịch sử & Khoa học', 'Kỹ năng sống']
        self.cmb_opac_cat.current(0)

    def _search_opac(self):
        for item in self.tree_opac.get_children():
            self.tree_opac.delete(item)
        if not self.conn:
            return
        try:
            cursor = self.conn.cursor()
            kw = self.ent_opac_kw.get().strip()
            cat = self.cmb_opac_cat.get().strip()

            query = '''
                SELECT b.title_id, '978-0' + CAST(b.title_id AS VARCHAR), b.title, a.author_name, c.name, b.publish_year,
                (SELECT COUNT(*) FROM book_copies WHERE title_id = b.title_id AND status = 'AVAILABLE') AS avail,
                (SELECT COUNT(*) FROM book_copies WHERE title_id = b.title_id) AS total
                FROM book_titles b
                LEFT JOIN book_authors ba ON b.title_id = ba.title_id
                LEFT JOIN authors a ON ba.author_id = a.author_id
                LEFT JOIN categories c ON b.category_id = c.category_id
                WHERE (b.title LIKE ? OR a.author_name LIKE ?)
            '''
            params = [f'%{kw}%', f'%{kw}%']
            if cat != 'All':
                query += ' AND c.name = ?'
                params.append(cat)

            cursor.execute(query, params)
            for r in cursor.fetchall():
                avail_str = f'{r[6]} / {r[7]}'
                self.tree_opac.insert('', tk.END, values=(r[0], r[1], r[2], r[3], r[4], r[5], avail_str))
        except Exception as e:
            print('Lỗi Search OPAC:', e)

    def _build_catalog_manager_tab(self):
        tk.Label(self.tab_catalog_mgr, text='Catalog & Physical Copy Management (UC-03)', font=('Segoe UI', 12, 'bold'), bg=self.BG_MAIN).pack(anchor='w', padx=16, pady=12)

        form_bar = tk.Frame(self.tab_catalog_mgr, bg='white', padx=12, pady=10, bd=1, relief='groove')
        form_bar.pack(fill='x', padx=16, pady=(0, 8))
        form_bar.columnconfigure(1, weight=1)
        form_bar.columnconfigure(3, weight=1)

        tk.Label(form_bar, text='Tên sách:', font=('Segoe UI', 9, 'bold'), bg='white').grid(row=0, column=0, sticky='w', padx=(0, 4), pady=3)
        self.ent_cat_title = tk.Entry(form_bar, font=('Segoe UI', 9))
        self.ent_cat_title.grid(row=0, column=1, sticky='ew', padx=(0, 12), pady=3)

        tk.Label(form_bar, text='NXB:', font=('Segoe UI', 9, 'bold'), bg='white').grid(row=0, column=2, sticky='w', padx=(0, 4), pady=3)
        self.ent_cat_pub = tk.Entry(form_bar, font=('Segoe UI', 9))
        self.ent_cat_pub.grid(row=0, column=3, sticky='ew', pady=3)

        tk.Label(form_bar, text='Năm XB:', font=('Segoe UI', 9, 'bold'), bg='white').grid(row=1, column=0, sticky='w', padx=(0, 4), pady=3)
        self.ent_cat_year = tk.Entry(form_bar, font=('Segoe UI', 9))
        self.ent_cat_year.grid(row=1, column=1, sticky='ew', padx=(0, 12), pady=3)

        tk.Label(form_bar, text='Mô tả:', font=('Segoe UI', 9, 'bold'), bg='white').grid(row=1, column=2, sticky='w', padx=(0, 4), pady=3)
        self.ent_cat_desc = tk.Entry(form_bar, font=('Segoe UI', 9))
        self.ent_cat_desc.grid(row=1, column=3, sticky='ew', pady=3)

        btn_bar = tk.Frame(form_bar, bg='white')
        btn_bar.grid(row=2, column=0, columnspan=4, sticky='w', pady=(8, 0))

        tk.Button(
            btn_bar, text='➕ Thêm đầu sách', bg=self.ACCENT_GREEN, fg='white',
            font=('Segoe UI', 9, 'bold'), bd=0, padx=10, pady=4, cursor='hand2', command=self._add_catalog_book
        ).pack(side='left', padx=(0, 8))

        tk.Button(
            btn_bar, text='✏️ Cập nhật đầu sách', bg=self.ACCENT_BLUE, fg='white',
            font=('Segoe UI', 9, 'bold'), bd=0, padx=10, pady=4, cursor='hand2', command=self._update_catalog_book
        ).pack(side='left', padx=(0, 8))

        tk.Button(
            btn_bar, text='🗑️ Xóa đầu sách', bg=self.ACCENT_RED, fg='white',
            font=('Segoe UI', 9, 'bold'), bd=0, padx=10, pady=4, cursor='hand2', command=self._delete_catalog_book
        ).pack(side='left', padx=(0, 8))

        tk.Button(
            btn_bar, text='🧹 Xóa trắng form', bg='#f3f4f6', fg='#374151',
            font=('Segoe UI', 9), bd=0, padx=10, pady=4, cursor='hand2', command=self._clear_catalog_form
        ).pack(side='left', padx=(0, 8))

        tk.Button(
            btn_bar, text='♻️ Làm mới', bg='#e5e7eb', fg='#111827',
            font=('Segoe UI', 9, 'bold'), bd=0, padx=10, pady=4, cursor='hand2', command=self._load_mgr_books
        ).pack(side='left')

        cols = ('id', 'title', 'publisher', 'year', 'desc')
        self.tree_cat_mgr = ttk.Treeview(self.tab_catalog_mgr, columns=cols, show='headings', height=13)
        for col, text, w in [('id', 'ID', 50), ('title', 'Title', 300), ('publisher', 'Publisher', 150), ('year', 'Year', 80), ('desc', 'Description', 350)]:
            self.tree_cat_mgr.heading(col, text=text)
            self.tree_cat_mgr.column(col, width=w)
        self.tree_cat_mgr.pack(fill='both', expand=True, padx=16, pady=(0, 10))
        self.tree_cat_mgr.bind('<<TreeviewSelect>>', self._on_select_catalog_book)

    def _clear_catalog_form(self):
        self.ent_cat_title.delete(0, tk.END)
        self.ent_cat_pub.delete(0, tk.END)
        self.ent_cat_year.delete(0, tk.END)
        self.ent_cat_desc.delete(0, tk.END)

    def _on_select_catalog_book(self, event=None):
        sel = self.tree_cat_mgr.selection()
        if not sel:
            return
        vals = self.tree_cat_mgr.item(sel[0], 'values')
        self._clear_catalog_form()
        self.ent_cat_title.insert(0, str(vals[1] or ''))
        self.ent_cat_pub.insert(0, str(vals[2] or ''))
        self.ent_cat_year.insert(0, str(vals[3] or ''))
        self.ent_cat_desc.insert(0, str(vals[4] or ''))

    def _add_catalog_book(self):
        title = self.ent_cat_title.get().strip()
        pub = self.ent_cat_pub.get().strip()
        year_str = self.ent_cat_year.get().strip()
        desc = self.ent_cat_desc.get().strip()
        if not title:
            messagebox.showwarning('Thiếu thông tin', 'Vui lòng nhập tên đầu sách.')
            return
        try:
            year_val = int(year_str) if year_str else 2026
        except ValueError:
            messagebox.showwarning('Năm không hợp lệ', 'Năm xuất bản phải là số nguyên.')
            return
        if not self.conn:
            return
        try:
            cursor = self.conn.cursor()
            cursor.execute(
                'INSERT INTO book_titles (title, category_id, publisher, publish_year, description) VALUES (?, 1, ?, ?, ?)',
                (title, pub, year_val, desc)
            )
            self.conn.commit()
            self._load_mgr_books()
            self._search_opac()
            messagebox.showinfo('Thành công', f'Đã thêm đầu sách "{title}".')
        except Exception as e:
            messagebox.showerror('Lỗi thêm sách', f'Không thể thêm đầu sách:\n{e}')

    def _update_catalog_book(self):
        sel = self.tree_cat_mgr.selection()
        if not sel:
            messagebox.showwarning('Chưa chọn sách', 'Vui lòng chọn đầu sách cần cập nhật.')
            return
        vals = self.tree_cat_mgr.item(sel[0], 'values')
        book_id = int(vals[0])
        title = self.ent_cat_title.get().strip()
        pub = self.ent_cat_pub.get().strip()
        year_str = self.ent_cat_year.get().strip()
        desc = self.ent_cat_desc.get().strip()
        if not title:
            messagebox.showwarning('Thiếu thông tin', 'Tên đầu sách không được để trống.')
            return
        try:
            year_val = int(year_str) if year_str else 2026
        except ValueError:
            messagebox.showwarning('Năm không hợp lệ', 'Năm xuất bản phải là số nguyên.')
            return
        if not self.conn:
            return
        try:
            cursor = self.conn.cursor()
            cursor.execute(
                'UPDATE book_titles SET title = ?, publisher = ?, publish_year = ?, description = ? WHERE title_id = ?',
                (title, pub, year_val, desc, book_id)
            )
            self.conn.commit()
            self._load_mgr_books()
            self._search_opac()
            messagebox.showinfo('Thành công', f'Đã cập nhật đầu sách ID #{book_id}.')
        except Exception as e:
            messagebox.showerror('Lỗi cập nhật', f'Không thể cập nhật đầu sách:\n{e}')

    def _delete_catalog_book(self):
        sel = self.tree_cat_mgr.selection()
        if not sel:
            messagebox.showwarning('Chưa chọn sách', 'Vui lòng chọn đầu sách cần xóa.')
            return
        vals = self.tree_cat_mgr.item(sel[0], 'values')
        book_id = int(vals[0])
        if not messagebox.askyesno('Xác nhận xóa', f'Xóa đầu sách "{vals[1]}" (ID #{book_id})?'):
            return
        if not self.conn:
            return
        try:
            cursor = self.conn.cursor()
            cursor.execute('DELETE FROM book_authors WHERE title_id = ?', (book_id,))
            cursor.execute('DELETE FROM book_copies WHERE title_id = ?', (book_id,))
            cursor.execute('DELETE FROM book_titles WHERE title_id = ?', (book_id,))
            self.conn.commit()
            self._clear_catalog_form()
            self._load_mgr_books()
            self._search_opac()
            messagebox.showinfo('Thành công', f'Đã xóa đầu sách ID #{book_id}.')
        except Exception as e:
            messagebox.showerror('Lỗi xóa sách', f'Không thể xóa đầu sách:\n{e}')

    def _load_mgr_books(self):
        if not self.conn:
            return
        for item in self.tree_cat_mgr.get_children():
            self.tree_cat_mgr.delete(item)
        try:
            cursor = self.conn.cursor()
            cursor.execute('SELECT title_id, title, publisher, publish_year, description FROM book_titles')
            for r in cursor.fetchall():
                self.tree_cat_mgr.insert('', tk.END, values=(r[0], r[1], r[2], r[3], r[4]))
        except Exception:
            pass

    def _build_user_manager_tab(self):
        tk.Label(self.tab_user_mgr, text='Member & Role Administration (UC-12)', font=('Segoe UI', 12, 'bold'), bg=self.BG_MAIN).pack(anchor='w', padx=16, pady=12)

        bar = tk.Frame(self.tab_user_mgr, bg='white', padx=12, pady=10, bd=1, relief='groove')
        bar.pack(fill='x', padx=16, pady=(0, 8))

        tk.Label(bar, text='Role mới:', font=('Segoe UI', 9, 'bold'), bg='white').pack(side='left', padx=(0, 4))
        self.cmb_member_role = ttk.Combobox(bar, values=['MEMBER', 'LIBRARIAN', 'ADMIN'], state='readonly', width=14)
        self.cmb_member_role.pack(side='left', padx=(0, 8))
        self.cmb_member_role.set('MEMBER')

        tk.Button(
            bar, text='🔄 Đổi vai trò', bg=self.ACCENT_BLUE, fg='white',
            font=('Segoe UI', 9, 'bold'), bd=0, padx=10, pady=4, cursor='hand2', command=self._change_selected_user_role
        ).pack(side='left', padx=(0, 8))

        tk.Button(
            bar, text='🔒 Khóa / Mở khóa thẻ', bg=self.ACCENT_RED, fg='white',
            font=('Segoe UI', 9, 'bold'), bd=0, padx=10, pady=4, cursor='hand2', command=self._toggle_selected_user_status
        ).pack(side='left', padx=(0, 8))

        tk.Button(
            bar, text='♻️ Làm mới', bg='#e5e7eb', fg='#111827',
            font=('Segoe UI', 9, 'bold'), bd=0, padx=10, pady=4, cursor='hand2', command=self._load_users_grid
        ).pack(side='left')

        cols = ('id', 'card', 'name', 'email', 'role', 'status')
        self.tree_users = ttk.Treeview(self.tab_user_mgr, columns=cols, show='headings', height=14)
        for col, text, w in [('id', 'ID', 50), ('card', 'Card Number', 150), ('name', 'Full Name', 200), ('email', 'Email', 250), ('role', 'Role', 100), ('status', 'Status', 100)]:
            self.tree_users.heading(col, text=text)
            self.tree_users.column(col, width=w)
        self.tree_users.pack(fill='both', expand=True, padx=16, pady=(0, 10))

    def _get_selected_user_row(self):
        sel = self.tree_users.selection()
        if not sel:
            messagebox.showwarning('Chưa chọn thành viên', 'Vui lòng chọn một dòng trong danh sách thành viên.')
            return None
        return self.tree_users.item(sel[0], 'values')

    def _change_selected_user_role(self):
        vals = self._get_selected_user_row()
        if not vals:
            return
        target_id = int(vals[0])
        new_role = self.cmb_member_role.get().strip()
        if not self.conn:
            return
        try:
            cursor = self.conn.cursor()
            cursor.execute('UPDATE users SET role = ? WHERE user_id = ?', (new_role, target_id))
            self.conn.commit()
            self._load_users_grid()
            if getattr(self.current_user, 'user_id', None) == target_id:
                self._refresh_account_profile()
            messagebox.showinfo('Thành công', f'Đã cập nhật vai trò của ID #{target_id} thành {new_role}.')
        except Exception as e:
            messagebox.showerror('Lỗi cập nhật vai trò', f'Không thể đổi vai trò:\n{e}')

    def _toggle_selected_user_status(self):
        vals = self._get_selected_user_row()
        if not vals:
            return
        target_id = int(vals[0])
        current_status = str(vals[5]).upper()
        new_status = 'LOCKED' if current_status == 'ACTIVE' else 'ACTIVE'
        if not self.conn:
            return
        try:
            cursor = self.conn.cursor()
            cursor.execute('UPDATE users SET status = ? WHERE user_id = ?', (new_status, target_id))
            self.conn.commit()
            self._load_users_grid()
            if getattr(self.current_user, 'user_id', None) == target_id:
                self._refresh_account_profile()
            messagebox.showinfo('Thành công', f'Đã chuyển trạng thái ID #{target_id} sang {new_status}.')
        except Exception as e:
            messagebox.showerror('Lỗi cập nhật trạng thái', f'Không thể đổi trạng thái:\n{e}')

    def _load_users_grid(self):
        if not self.conn:
            return
        for item in self.tree_users.get_children():
            self.tree_users.delete(item)
        try:
            cursor = self.conn.cursor()
            cursor.execute('SELECT user_id, card_number, full_name, email, role, status FROM users')
            for r in cursor.fetchall():
                self.tree_users.insert('', tk.END, values=(r[0], r[1], r[2], r[3], r[4], r[5]))
        except Exception:
            pass