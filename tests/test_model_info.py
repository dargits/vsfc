"""Kiểm thử Việc 5 – Trang 'Về mô hình' đọc models/thong_tin_mo_hinh.json."""
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
client.__enter__()


def test_file_mau_thong_tin_mo_hinh_hop_le():
    p = Path("models/thong_tin_mo_hinh.json")
    assert p.exists()
    data = json.loads(p.read_text(encoding="utf-8"))
    for key in ("du_lieu_huan_luyen", "ngay_huan_luyen", "cam_xuc", "chu_de", "gioi_han_da_biet"):
        assert key in data
    assert len(data["cam_xuc"]["nhan"]) == 3
    assert len(data["chu_de"]["nhan"]) == 4


def test_api_model_info_doc_duoc_du_lieu_that(tmp_path, monkeypatch):
    sample = {
        "du_lieu_huan_luyen": "UIT-VSFC",
        "ngay_huan_luyen": "2026-04-01",
        "cam_xuc": {
            "accuracy": 0.939,
            "macro_f1": 0.846,
            "nhan": ["Tiêu cực", "Trung tính", "Tích cực"],
            "f1_tung_lop": {"Tiêu cực": 0.94, "Trung tính": 0.63, "Tích cực": 0.96},
            "ma_tran_nham_lan": [[1300, 30, 50], [40, 100, 27], [30, 20, 1569]],
        },
        "chu_de": {
            "accuracy": 0.91,
            "macro_f1": 0.82,
            "nhan": ["Giảng viên", "Chương trình đào tạo", "Cơ sở vật chất", "Khác"],
            "f1_tung_lop": {"Giảng viên": 0.94, "Chương trình đào tạo": 0.82, "Cơ sở vật chất": 0.91, "Khác": 0.61},
            "ma_tran_nham_lan": [[2000, 50, 10, 20], [60, 500, 10, 15], [5, 5, 130, 5], [20, 15, 5, 100]],
        },
        "gioi_han_da_biet": ["Lớp Trung tính ít mẫu."],
    }
    (tmp_path / "thong_tin_mo_hinh.json").write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("MODELS_DIR", str(tmp_path))

    r = client.get("/api/model-info")
    assert r.status_code == 200
    j = r.json()
    assert j["da_dien_so_lieu"] is True
    assert j["thong_tin"]["cam_xuc"]["macro_f1"] == 0.846
    assert "cam_xuc" in j["mo_hinh_dang_chay"]
    assert "thoi_gian_du_doan_tb_ms" in j


def test_trang_chu_co_dai_gioi_thieu_3_buoc_va_chi_so():
    html = Path("app/static/index.html").read_text(encoding="utf-8")
    assert "Tải khảo sát" in html
    assert "Tự phân loại cảm xúc" in html
    assert "Vấn đề nổi bật &amp; báo cáo" in html
    for eid in ("empty-f1-cx", "empty-f1-cd", "empty-avg-ms"):
        assert eid in html
