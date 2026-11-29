"""Application settings loaded from config.ini (optional) and LMS_* environment variables."""
import configparser
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILE = Path(os.environ.get("LMS_CONFIG_FILE", PROJECT_ROOT / "config.ini"))


@dataclass(frozen=True)
class DatabaseSettings:
    server: str
    database: str
    driver: str
    trusted_connection: bool
    username: str
    password: str


@dataclass(frozen=True)
class SmtpSettings:
    host: str
    port: int
    use_tls: bool
    username: str
    password: str
    sender: str

    @property
    def enabled(self) -> bool:
        return bool(self.host)


@dataclass(frozen=True)
class NotificationSettings:
    due_reminder_days: int
    job_interval_minutes: int


@dataclass(frozen=True)
class Settings:
    database: DatabaseSettings
    smtp: SmtpSettings
    notifications: NotificationSettings


def _truthy(value: str) -> bool:
    return str(value).strip().lower() in ("1", "yes", "true", "on")


def load_settings(path: Optional[Path] = None) -> Settings:
    # interpolation=None: allow "%" in passwords
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(path or CONFIG_FILE, encoding="utf-8")

    def get(section: str, key: str, default: str = "") -> str:
        env = os.environ.get(f"LMS_{section.upper()}_{key.upper()}")
        if env is not None:
            return env
        return parser.get(section, key, fallback=default).strip()

    return Settings(
        database=DatabaseSettings(
            server=get("db", "server", "") or get("database", "server", r"localhost\SQLEXPRESS"),
            database=get("db", "database", "") or get("database", "database", "library_management_system"),
            driver=get("db", "driver", "") or get("database", "driver", ""),
            trusted_connection=_truthy(get("db", "trusted_connection", "") or get("database", "trusted_connection", "yes")),
            username=get("db", "username", "") or get("database", "username", ""),
            password=get("db", "password", "") or get("database", "password", ""),
        ),
        smtp=SmtpSettings(
            host=get("smtp", "host"),
            port=int(get("smtp", "port", "587") or 587),
            use_tls=_truthy(get("smtp", "use_tls", "yes")),
            username=get("smtp", "username"),
            password=get("smtp", "password"),
            sender=get("smtp", "sender", "Library <no-reply@library.local>"),
        ),
        notifications=NotificationSettings(
            due_reminder_days=int(get("notifications", "due_reminder_days", "2") or 2),
            job_interval_minutes=int(get("notifications", "job_interval_minutes", "30") or 30),
        ),
    )
