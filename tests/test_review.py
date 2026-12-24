"""Kiểm thử F8 – Hàng đợi duyệt, lưu outputs/corrections.csv và áp dụng nhãn đã sửa lên dashboard."""
import io
import time

import pandas as pd
from fastapi.testclient import TestClient

from app.api import analyses as analyses_api
from app.main import app
from app.services.analysis import AnalysisStore
from app.services.review import (
    apply_corrections_to_df,
    build_review_queue,
    load_corrections_map,
    save_correction,
)

client = TestClient(app)
client.__enter__()


def test_luu_va_ap_dung_corrections(tmp_path):
    corr_file = tmp_path / "corrections.csv"
    save_correction(
        y_kien="phòng học nóng quá",
        cam_xuc_mo_hinh="Trung tính",
        chu_de_mo_hinh="Khác",
        cam_xuc_sua="Tiêu cực",
        chu_de_sua="Cơ sở vật chất",
        id_phien="abc123",
        row_id=0,
        path=corr_file,
    )
    assert corr_file.exists()
    cmap = load_corrections_map(corr_file)
    assert "phòng học nóng quá" in cmap
    assert cmap["phòng học nóng quá"]["cam_xuc_sua"] == "Tiêu cực"

    df = pd.DataFrame([
        {
            "row_id": 0, "y_kien": "phòng học nóng quá", "sau_tien_xu_ly": "phòng_học nóng quá",
            "giang_vien": "", "hoc_phan": "", "khoa": "", "hoc_ky": "",
            "hop_le": True, "cam_xuc": "Trung tính", "cam_xuc_do_tin_cay": 0.45,
            "cam_xuc_tieu_cuc": 0.3, "cam_xuc_trung_tinh": 0.45, "cam_xuc_tich_cuc": 0.25,
            "chu_de": "Khác", "chu_de_do_tin_cay": 0.4, "nhieu_y": False,
        },
        {
            "row_id": 1, "y_kien": "thầy dạy rất hay", "sau_tien_xu_ly": "thầy dạy rất hay",
            "giang_vien": "", "hoc_phan": "", "khoa": "", "hoc_ky": "",
            "hop_le": True, "cam_xuc": "Tích cực", "cam_xuc_do_tin_cay": 0.95,
            "cam_xuc_tieu_cuc": 0.02, "cam_xuc_trung_tinh": 0.03, "cam_xuc_tich_cuc": 0.95,
            "chu_de": "Giảng viên", "chu_de_do_tin_cay": 0.96, "nhieu_y": False,
        },
    ])
    q = build_review_queue(df, cmap, low_conf=0.6, strong_neg=0.85)
    assert q["tong"] == 1 and q["da_sua"] == 1 and q["chua_sua"] == 0

    df_fixed, applied = apply_corrections_to_df(df, cmap)
    assert applied == 1
    assert df_fixed.loc[0, "cam_xuc"] == "Tiêu cực"
    assert df_fixed.loc[0, "chu_de"] == "Cơ sở vật chất"


def test_api_review_va_dashboard_dung_nhan_da_sua(tmp_path, monkeypatch):
    corr_file = tmp_path / "corrections.csv"
    monkeypatch.setenv("CORRECTIONS_PATH", str(corr_file))
    store = AnalysisStore(results_dir=tmp_path / "analyses", max_analyses=5, batch_size=4)
    monkeypatch.setattr(analyses_api, "_store", store)

    csv_text = (
        "y_kien,giang_vien,hoc_phan\n"
        "phòng học nóng máy chiếu hỏng,GV A01,CSDL\n"
        "thầy dạy rất nhiệt tình dễ hiểu,GV A01,CSDL\n"
    )
    r = client.post("/api/analyses", files={"file": ("r.csv", io.BytesIO(csv_text.encode("utf-8-sig")), "text/csv")})
    aid = r.json()["id"]
    deadline = time.time() + 15
    while time.time() < deadline:
        if client.get(f"/api/analyses/{aid}/status").json()["trang_thai"] == "hoan_thanh":
            break
        time.sleep(0.1)

    # Lấy hàng đợi duyệt
    rq = client.get(f"/api/analyses/{aid}/review-queue?low_conf=0.99")
    assert rq.status_code == 200 and rq.json()["tong"] >= 1

    # Sửa nhãn câu đầu tiên thành Trung tính / Khác
    res_save = client.post("/api/review/corrections", json={
        "y_kien": "phòng học nóng máy chiếu hỏng",
        "cam_xuc_mo_hinh": "Tiêu cực",
        "chu_de_mo_hinh": "Cơ sở vật chất",
        "cam_xuc_sua": "Trung tính",
        "chu_de_sua": "Khác",
        "id_phien": aid,
        "row_id": 0,
    })
    assert res_save.status_code == 200
    assert corr_file.exists()

    # Dashboard với dung_nhan_da_sua=true phải phản ánh nhãn đã sửa
    dash_fixed = client.get(f"/api/analyses/{aid}?dung_nhan_da_sua=true").json()
    assert dash_fixed["tong_quan"]["so_dong_da_sua"] == 1
    assert dash_fixed["tong_quan"]["cam_xuc_dem"]["Trung tính"] >= 1

    # Tải corrections.csv
    dl = client.get("/api/review/corrections.csv")
    assert dl.status_code == 200 and "cam_xuc_sua" in dl.content.decode("utf-8-sig")
