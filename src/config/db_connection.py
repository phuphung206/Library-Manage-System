"""Singleton SQL Server connection (Repository/DAO layer, NFR-04)."""
import re

import pyodbc

from src.config.settings import load_settings


def pick_odbc_driver(preferred: str = "") -> str:
    """Use the configured driver, otherwise the newest installed 'ODBC Driver NN for SQL Server'."""
    if preferred:
        return preferred
    installed = pyodbc.drivers()
    versioned = sorted(
        (d for d in installed if re.match(r"ODBC Driver \d+ for SQL Server", d)),
        key=lambda d: int(re.findall(r"\d+", d)[0]),
        reverse=True,
    )
    if versioned:
        return versioned[0]
    if "SQL Server Native Client 11.0" in installed:
        return "SQL Server Native Client 11.0"
    return "SQL Server"


def build_connection_string(db) -> str:
    parts = [
        f"DRIVER={{{pick_odbc_driver(db.driver)}}}",
        f"SERVER={db.server}",
        f"DATABASE={db.database}",
    ]
    if db.trusted_connection:
        parts.append("Trusted_Connection=yes")
    else:
        parts += [f"UID={db.username}", f"PWD={db.password}"]
    # Newer drivers (18+) encrypt by default; trust the local self-signed certificate.
    parts.append("TrustServerCertificate=yes")
    return ";".join(parts) + ";"


class DatabaseConnection:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._conn = None
            cls._instance.last_error = None
        return cls._instance

    def get_connection(self):
        if self._conn is None:
            settings = load_settings().database
            try:
                self._conn = pyodbc.connect(build_connection_string(settings))
                print(f"Connected to SQL Server {settings.server} / {settings.database}")
            except pyodbc.Error as e:
                self.last_error = str(e)
                print(f"Database connection failed: {e}")
                self._conn = None
        return self._conn
