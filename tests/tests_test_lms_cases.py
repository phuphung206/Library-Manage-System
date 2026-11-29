import os
import pytest
import openpyxl
from src.config.db_connection import DatabaseConnection


@pytest.fixture(scope="module")
def db_conn():
    db = DatabaseConnection()
    conn = db.get_connection()
    assert conn is not None, "Không thể kết nối tới SQL Server"
    yield conn


def test_template_has_test_cases():
    path = "Test_Cases_LMS.xlsx" if os.path.exists("Test_Cases_LMS.xlsx") else "Testing Document Template.xlsx"
    assert os.path.exists(path), "Không tìm thấy file Excel test case"
    wb = openpyxl.load_workbook(path)
    assert "Test Cases" in wb.sheetnames
    ws = wb["Test Cases"]
    headers = [ws.cell(1, c).value for c in range(1, 6)]
    assert headers == ["Test Case ID", "Function", "Test Steps", "Input Data", "Expected Result"]
    assert ws.max_row >= 4


def test_tc01_login_user_exists_and_active(db_conn):
    cursor = db_conn.cursor()
    cursor.execute("SELECT user_id, status FROM users WHERE username = ?", ("admin",))
    row = cursor.fetchone()
    assert row is not None, "Tài khoản admin chưa tồn tại trong bảng users"
    assert str(row[1]).upper() == "ACTIVE"


def test_tc07_update_profile_query_valid(db_conn):
    cursor = db_conn.cursor()
    cursor.execute("SELECT TOP 1 user_id, full_name, email FROM users")
    row = cursor.fetchone()
    assert row is not None


def test_tc09_opac_books_query_valid(db_conn):
    cursor = db_conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM book_titles")
    count = cursor.fetchone()[0]
    assert count >= 0


def test_tc14_loan_transactions_for_chart(db_conn):
    cursor = db_conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM loan_transactions")
    count = cursor.fetchone()[0]
    assert count >= 1, "Cần có dữ liệu trong loan_transactions để vẽ biểu đồ"


def test_tc15_reservation_config_48h_exists(db_conn):
    cursor = db_conn.cursor()
    cursor.execute(
        "SELECT config_value FROM system_configs WHERE config_key = 'RESERVATION_EXPIRY_HOURS'"
    )
    row = cursor.fetchone()
    assert row is not None
    assert str(row[0]).strip() == "48"
