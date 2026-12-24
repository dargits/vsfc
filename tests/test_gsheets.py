"""Kiểm thử F7 – Chuyển liên kết Google Sheets sang CSV export và xử lý lỗi (không gọi mạng thật)."""
import time

import pytest
from fastapi.testclient import TestClient

from app.api import analyses as analyses_api
from app.main import app
from app.services import gsheets
from app.services.analysis import AnalysisStore
from app.services.gsheets import to_gsheets_export_url

client = TestClient(app)
client.__enter__()


def test_chuyen_link_gsheets_hop_le():
    url1 = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz123456/edit#gid=987654"
    exp1, sid1 = to_gsheets_export_url(url1)
    assert sid1 == "1AbCdEfGhIjKlMnOpQrStUvWxYz123456"
    assert exp1 == "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz123456/export?format=csv&gid=987654"

    # Không có gid -> không ép gid=0 để tránh HTTP 400 khi tab đầu không có gid=0
    url2 = "https://docs.google.com/spreadsheets/d/abc_123-XYZ/edit?usp=sharing"
    exp2, sid2 = to_gsheets_export_url(url2)
    assert sid2 == "abc_123-XYZ"
    assert exp2.endswith("/export?format=csv")

    # Dạng đa tài khoản /u/0/d/<ID>
    url3 = "https://docs.google.com/spreadsheets/u/0/d/abc_123-XYZ/edit?rtpof=true&sd=true"
    exp3, sid3 = to_gsheets_export_url(url3)
    assert sid3 == "abc_123-XYZ"
    assert exp3.endswith("/export?format=csv")

    # Dạng xuất bản lên web /d/e/2PACX-.../pubhtml
    url4 = "https://docs.google.com/spreadsheets/d/e/2PACX-1vTestPubId/pubhtml"
    exp4, sid4 = to_gsheets_export_url(url4)
    assert sid4 == "2PACX-1vTestPubId"
    assert exp4.endswith("/pub?output=csv")


def test_fallback_xlsx_khi_csv_loi_400(monkeypatch):
    import urllib.error

    class FakeXlsxResp:
        headers = {"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}

        def geturl(self):
            return "https://docs.google.com/spreadsheets/d/1AbCdEfGhIj/export?format=xlsx"

        def read(self, _n=-1):
            return b"PK\x03\x04fake-xlsx-bytes"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=15.0):
        if "format=xlsx" in req.full_url:
            return FakeXlsxResp()
        raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {}, None)

    monkeypatch.setattr(gsheets.urllib.request, "urlopen", fake_urlopen)
    raw, fname = gsheets.fetch_google_sheet_csv("https://docs.google.com/spreadsheets/d/1AbCdEfGhIj/edit")
    assert raw.startswith(b"PK\x03\x04")
    assert fname.endswith(".xlsx")


def test_link_gsheets_khong_hop_le():
    with pytest.raises(ValueError, match="docs.google.com"):
        to_gsheets_export_url("https://example.com/file.csv")
    with pytest.raises(ValueError, match="spreadsheet ID"):
        to_gsheets_export_url("https://docs.google.com/document/d/12345/edit")


def test_phat_hien_sheet_chua_chia_se(monkeypatch):
    class FakeResp:
        headers = {"Content-Type": "text/html; charset=utf-8"}

        def geturl(self):
            return "https://accounts.google.com/ServiceLogin"

        def read(self, _n=-1):
            return b"<!DOCTYPE html><html><body>Sign in</body></html>"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(gsheets.urllib.request, "urlopen", lambda req, timeout=15.0: FakeResp())
    with pytest.raises(ValueError, match="chia sẻ công khai"):
        gsheets.fetch_google_sheet_csv("https://docs.google.com/spreadsheets/d/1AbCdEfGhIj/edit")


def test_api_gsheet_inspect_va_phan_tich(tmp_path, monkeypatch):
    csv_raw = (
        "Ý kiến,Giảng viên,Học phần\n"
        "thầy dạy rất nhiệt tình và dễ hiểu,GV A01,CSDL\n"
        "phòng học nóng máy chiếu mờ,GV A02,Mạng\n"
    ).encode("utf-8-sig")
    monkeypatch.setattr(analyses_api, "fetch_google_sheet_csv", lambda url: (csv_raw, "google_sheet_demo.csv"))
    store = AnalysisStore(results_dir=tmp_path / "analyses", max_analyses=5, batch_size=4)
    monkeypatch.setattr(analyses_api, "_store", store)

    ins = client.post(
        "/api/analyses/gsheet/inspect",
        json={"url": "https://docs.google.com/spreadsheets/d/1AbCdEfGhIj/edit"},
    )
    assert ins.status_code == 200
    assert ins.json()["goi_y_cot"]["y_kien"] == "Ý kiến"

    r = client.post(
        "/api/analyses/gsheet",
        json={"url": "https://docs.google.com/spreadsheets/d/1AbCdEfGhIj/edit"},
    )
    assert r.status_code == 200
    aid = r.json()["id"]
    deadline = time.time() + 15
    while time.time() < deadline:
        if client.get(f"/api/analyses/{aid}/status").json()["trang_thai"] == "hoan_thanh":
            break
        time.sleep(0.1)
    dash = client.get(f"/api/analyses/{aid}").json()
    assert dash["tong_quan"]["so_y_kien"] == 2
