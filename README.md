# Library Management System (Group 12)

Desktop library management system built with **Python (Tkinter + ttkbootstrap)** and **Microsoft SQL Server**,
following a three-tier MVC + Repository architecture (views → services → repositories → SQL Server).

## Features

| Requirement | Where |
|---|---|
| FR-01 Register member card | Login screen → *Register a library card*; Circulation → *Register member* |
| FR-02 Login / logout, role-based workspace | Login screen; sidebar menu depends on the role (Guest / Member / Librarian / Admin) |
| FR-03 Personal profile, history, reservations, fines | *My profile* (members) |
| FR-04 Manage users & roles | *Members* → *Users & roles* (admin) |
| FR-05/06 Book titles & barcode copies | *Catalog* → *Titles & copies* (librarian, admin) |
| FR-07 Search & filter catalog | *Catalog* → *Search catalog (OPAC)* — also available to guests |
| FR-08 Check-out · FR-09 Check-in · FR-10 Renew · FR-11 FIFO reservations | *Circulation* (renewal also from *My profile*) |
| FR-12 Automatic fines · FR-13 Payments & receipts | Calculated on check-in; *Fine payments* (cash) and *My profile → Pay online* |
| FR-14 Automated notifications | In-app inbox (*My profile → Notifications*) + e-mail via SMTP |
| FR-15 Reports, Excel / PDF export | *Reports & Config → Reports* |
| FR-16 Dynamic configuration | *Reports & Config → System configuration* (admin) |

## Setup

### 1. Database
1. Open **SQL Server Management Studio** and run `Database/schema.sql`
   (it **drops and recreates** all tables — SQL Server 2012 or newer).
2. Run `Database/seed_data.sql` to load sample data.
3. Upgrading an existing database from an earlier version instead? Run
   `Database/migrations/001_notifications_email_sent.sql` — it keeps your data.

Sample accounts (password **`123456`** for all):

| Role | Login | Notes |
|---|---|---|
| Admin | `phu.admin@lms.example.com` | full access |
| Librarian | `minh.lib@lms.example.com` | circulation, catalog, fines, reports |
| Member | `phuphung206@gmail.com` (`MEM-2026-007`) | **demo account with a real mailbox**: loan due in 2 days, first in the queue for *How to Win Friends* |
| Member | `sofia@example.com` | has an overdue loan |
| Member | `mai.le@example.com` | has unpaid fines → borrowing blocked |
| Member | `jamie@example.com` | locked account |

Sample members use `example.com` addresses. These domains are reserved for testing and the app never sends
e-mail to them, so only the demo account receives real e-mails.

### 2. Configuration
Copy `config.example.ini` to `config.ini` and edit it. `config.ini` is git-ignored.

```ini
[database]
server = LAPTOP-XXXX\SQLEXPRESS
database = library_management_system
trusted_connection = yes
```

The ODBC driver is detected automatically (newest *ODBC Driver NN for SQL Server*).
Every value can also be set with an environment variable such as `LMS_DATABASE_SERVER`.

### 3. Run
```bash
pip install -r requirements.txt
python main.py
```

## E-mail notifications (FR-14)
Notifications are always stored in the database and shown in *My profile → Notifications*.
To also send e-mails, fill in the `[smtp]` section of `config.ini`
(Gmail: `smtp.gmail.com`, port `587`, and an [App Password](https://support.google.com/accounts/answer/185833)).

| Notification | When |
|---|---|
| Due reminder | `due_reminder_days` (default 2) before the due date |
| Overdue alert | once, when a loan becomes overdue |
| Reservation ready | immediately when a returned copy is held for the next member (48 h) |
| Temporary password | when a user uses *Forgot password?* |

Check the settings before a demo (connects, logs in and optionally sends a test message):

```bash
python -m src.jobs.test_email phuphung206@gmail.com
```

If port 587 is blocked (antivirus mail scanning, school Wi-Fi), the app automatically retries on port 465.

While the app is open the jobs run every `job_interval_minutes`. To run them daily even when the app is
closed, schedule this command (Windows Task Scheduler / cron):

```bash
python -m src.jobs.run_notifications
```

> Online fine payment uses `SimulatedPaymentGateway` (no real money). Replace it with a class that implements
> `charge()` and `refund()` to integrate VNPay / MoMo.

## Tests
```bash
python -m pytest -q
```

## Docker (optional)
```bash
docker compose up -d                 # SQL Server 2022 with schema + sample data on localhost,1433
docker compose run --rm tests        # run the test suite in a container
```
Then use `server = localhost,1433`, `trusted_connection = no`, `username = sa`,
`password = Lms#Dev2026` in `config.ini`. The desktop app itself runs on the host.

## Project structure
```
Database/            schema.sql, seed_data.sql, migrations/
src/config/          settings (config.ini), singleton DB connection
src/models/          domain entities
src/repositories/    all SQL (parameterized queries, ACID transactions)
src/services/        business rules (auth, catalog, circulation, fines, notifications, reports)
src/views/           Tkinter screens
src/jobs/            command-line notification job
tests/               pytest suite (services with mocked repositories)
```
