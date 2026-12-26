"""Kiểm thử Việc 4 – Độ tin cậy thấp (NGUONG_TIN_CAY, nhãn 'Cần xem lại', đếm câu không dấu)."""
import io
import time

from fastapi.testclient import TestClient

from app.api import analyses as analyses_api
from app.main import app
from app.services.analysis import AnalysisStore, is_unaccented_text

client = TestClient(app)
client.__enter__()


def test_nhan_dien_cau_khong_dau():
    assert is_unaccented_text("thay day rat nhiet tinh") is True
    assert is_unaccented_text("thầy dạy rất nhiệt tình") is False
    assert is_unaccented_text("ok") is False


def test_nguong_tin_cay_can_xem_lai_va_dashboard(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "storage"))
    # Đặt ngưỡng cao 0.99 để chắc chắn kích hoạt "Cần xem lại" trên mô hình SVM nhỏ
    monkeypatch.setenv("NGUONG_TIN_CAY", "0.99")
    store = AnalysisStore(results_dir=tmp_path / "storage" / "analyses", batch_size=4)
    monkeypatch.setattr(analyses_api, "_store", store)

    # 1. Phân tích một câu trả về can_xem_lai + nhan_kiem_tra="Cần xem lại" + khong_dau
    r1 = client.post("/api/predict", json={"text": "thay day rat hay"})
    assert r1.status_code == 200
    j1 = r1.json()
    assert j1["can_xem_lai"] is True
    assert j1["nhan_kiem_tra"] == "Cần xem lại"
    assert j1["khong_dau"] is True

    # 2. Phân tích tệp -> dashboard đếm riêng so_can_xem_lai và so_khong_dau, tự đưa vào hàng đợi duyệt
    csv_text = "y_kien\nthay day rat hay\nphòng học nóng máy chiếu hỏng\n"
    r = client.post("/api/analyses", files={"file": ("t.csv", io.BytesIO(csv_text.encode("utf-8-sig")), "text/csv")})
    aid = r.json()["id"]
    deadline = time.time() + 15
    while time.time() < deadline:
        if client.get(f"/api/analyses/{aid}/status").json()["trang_thai"] == "hoan_thanh":
            break
        time.sleep(0.1)

    dash = client.get(f"/api/analyses/{aid}").json()
    assert dash["tong_quan"]["so_can_xem_lai"] >= 1
    assert dash["tong_quan"]["so_khong_dau"] == 1
    assert dash["nguong"]["nguong_tin_cay"] == 0.99

    rows = client.get(f"/api/analyses/{aid}/rows").json()["dong"]
    assert any(row["nhan_kiem_tra"] == "Cần xem lại" for row in rows)
    assert any(row["khong_dau"] is True for row in rows)

    # Tự đưa vào hàng đợi duyệt
    rq = client.get(f"/api/analyses/{aid}/review-queue").json()
    assert rq["tong"] >= 1
