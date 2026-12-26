"""Kiểm thử Việc 3 – Chế độ demo (DEMO_MODE=1): chỉ đọc, xem không cần đăng nhập, chặn sửa/xóa."""
import time

from fastapi.testclient import TestClient

from app.api import analyses as analyses_api
from app.main import app
from app.services.analysis import AnalysisStore

client = TestClient(app)
client.__enter__()


def test_che_do_demo_chi_doc(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("DEMO_MODE", "1")
    store = AnalysisStore(results_dir=tmp_path / "storage" / "analyses", batch_size=16)
    monkeypatch.setattr(analyses_api, "_store", store)
    client.cookies.clear()

    # /api/auth/me và /health đều báo demo_mode=True
    assert client.get("/api/auth/me").json()["demo_mode"] is True
    assert client.get("/health").json()["demo_mode"] is True

    # Không cần đăng nhập vẫn chạy được phân tích dữ liệu minh họa & xem Tổng quan / Vấn đề / Báo cáo / Một câu
    r_demo = client.post("/api/analyses/demo?n_rows=30")
    assert r_demo.status_code == 200
    aid = r_demo.json()["id"]
    deadline = time.time() + 15
    while time.time() < deadline:
        if client.get(f"/api/analyses/{aid}/status").json()["trang_thai"] == "hoan_thanh":
            break
        time.sleep(0.1)

    assert client.get(f"/api/analyses/{aid}").status_code == 200
    assert client.get(f"/api/analyses/{aid}/issues").status_code == 200
    assert client.get(f"/api/analyses/{aid}/report.docx").status_code == 200
    assert client.post("/api/predict", json={"text": "thầy dạy rất hay"}).status_code == 200

    # Chế độ chỉ đọc: chặn xóa lịch sử và chặn sửa nhãn khi chưa là admin
    r_del = client.delete(f"/api/analyses/{aid}")
    assert r_del.status_code == 403 and "demo" in r_del.json()["detail"].lower()

    r_fix = client.post("/api/review/corrections", json={
        "y_kien": "thầy dạy hay",
        "cam_xuc_mo_hinh": "Tích cực",
        "chu_de_mo_hinh": "Giảng viên",
        "cam_xuc_sua": "Trung tính",
        "chu_de_sua": "Khác",
    })
    assert r_fix.status_code == 403 and "demo" in r_fix.json()["detail"].lower()
