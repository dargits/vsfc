"""Kiểm thử Mục 6 – Tải tệp mẫu Excel (.xlsx)."""
from fastapi.testclient import TestClient

from app.main import app
from app.services.io_files import TEMPLATE_COLUMNS, guess_columns, read_tabular_bytes

client = TestClient(app)
client.__enter__()


def test_tai_tep_mau_xlsx_hop_le():
    r = client.get("/api/analyses/template.xlsx")
    assert r.status_code == 200
    assert "spreadsheetml" in r.headers.get("content-type", "")
    assert "mau_khao_sat.xlsx" in r.headers.get("content-disposition", "")

    df = read_tabular_bytes(r.content, "mau_khao_sat.xlsx")
    assert list(df.columns) == TEMPLATE_COLUMNS
    assert len(df) == 5

    guessed = guess_columns(df)
    assert guessed["khoa"] == "Khoa"
    assert guessed["hoc_ky"] == "Học kỳ"
    assert guessed["giang_vien"] == "Giảng viên"
    assert guessed["hoc_phan"] == "Học phần"
    assert guessed["y_kien"] == "Ý kiến phản hồi"
