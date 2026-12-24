"""Kiểm thử F1 – đọc CSV/XLSX, ghép cột tự động, tác vụ nền, lưu đĩa, lọc, MIN_N và cảnh báo."""
import io
import time

import pandas as pd
from fastapi.testclient import TestClient

from app.api import analyses as analyses_api
from app.main import app
from app.services.analysis import AnalysisStore, compute_alerts, compute_dashboard, compute_rankings
from app.services.io_files import guess_columns, read_tabular_bytes

client = TestClient(app)
client.__enter__()


def test_doan_cot_co_dau_va_khong_dau():
    df1 = pd.DataFrame({
        "STT": ["1"],
        "Giảng viên": ["GV A01"],
        "Học phần": ["CSDL"],
        "Khoa/Bộ môn": ["CNTT"],
        "Học kỳ": ["HK1 2024-2025"],
        "Ý kiến sinh viên": ["Thầy dạy rất nhiệt tình và dễ hiểu"],
    })
    g1 = guess_columns(df1)
    assert g1["y_kien"] == "Ý kiến sinh viên"
    assert g1["giang_vien"] == "Giảng viên"
    assert g1["hoc_phan"] == "Học phần"
    assert g1["khoa"] == "Khoa/Bộ môn"
    assert g1["hoc_ky"] == "Học kỳ"

    df2 = pd.DataFrame({
        "id": ["1"],
        "GV": ["GV B02"],
        "mon_hoc": ["Mạng máy tính"],
        "don_vi": ["Kỹ thuật"],
        "hk": ["HK2"],
        "noi_dung": ["Phòng học hơi nóng nhưng thầy giảng hay"],
    })
    g2 = guess_columns(df2)
    assert g2["giang_vien"] == "GV"
    assert g2["hoc_phan"] == "mon_hoc"
    assert g2["khoa"] == "don_vi"
    assert g2["hoc_ky"] == "hk"
    assert g2["y_kien"] == "noi_dung"


def test_doc_xlsx():
    df_in = pd.DataFrame({
        "Giảng viên": ["GV A01", "GV A02"],
        "Học phần": ["CSDL", "Lập trình Web"],
        "Ý kiến": ["Thầy dạy rất hay", "Phòng học nóng quá"],
    })
    buf = io.BytesIO()
    df_in.to_excel(buf, index=False, engine="openpyxl")
    df_out = read_tabular_bytes(buf.getvalue(), "khao_sat.xlsx")
    assert len(df_out) == 2
    assert list(df_out.columns) == ["Giảng viên", "Học phần", "Ý kiến"]
    assert df_out["Ý kiến"].iloc[0] == "Thầy dạy rất hay"


def test_nguong_min_n_va_canh_bao():
    rows = []
    # GV A01: 12 ý kiến ở HK1 (2 tiêu cực = 16.7%) và 12 ý kiến ở HK2 (7 tiêu cực = 58.3%) -> cả tăng đột biến & tiêu cực cao
    for i in range(12):
        rows.append({
            "row_id": len(rows), "y_kien": "x", "sau_tien_xu_ly": "x",
            "giang_vien": "GV A01", "hoc_phan": "CSDL", "khoa": "CNTT", "hoc_ky": "HK1",
            "hop_le": True, "cam_xuc": "Tiêu cực" if i < 2 else "Tích cực",
            "cam_xuc_do_tin_cay": 0.9, "cam_xuc_tieu_cuc": 0.9 if i < 2 else 0.1,
            "cam_xuc_trung_tinh": 0.05, "cam_xuc_tich_cuc": 0.05 if i < 2 else 0.85,
            "chu_de": "Giảng viên", "chu_de_do_tin_cay": 0.9, "nhieu_y": False,
        })
    for i in range(12):
        rows.append({
            "row_id": len(rows), "y_kien": "x", "sau_tien_xu_ly": "x",
            "giang_vien": "GV A01", "hoc_phan": "CSDL", "khoa": "CNTT", "hoc_ky": "HK2",
            "hop_le": True, "cam_xuc": "Tiêu cực" if i < 7 else "Tích cực",
            "cam_xuc_do_tin_cay": 0.9, "cam_xuc_tieu_cuc": 0.9 if i < 7 else 0.1,
            "cam_xuc_trung_tinh": 0.05, "cam_xuc_tich_cuc": 0.05 if i < 7 else 0.85,
            "chu_de": "Giảng viên", "chu_de_do_tin_cay": 0.9, "nhieu_y": False,
        })
    # GV B02: chỉ có 4 ý kiến (< MIN_N=10) -> chưa đủ dữ liệu
    for i in range(4):
        rows.append({
            "row_id": len(rows), "y_kien": "x", "sau_tien_xu_ly": "x",
            "giang_vien": "GV B02", "hoc_phan": "Web", "khoa": "CNTT", "hoc_ky": "HK2",
            "hop_le": True, "cam_xuc": "Tiêu cực",
            "cam_xuc_do_tin_cay": 0.9, "cam_xuc_tieu_cuc": 0.9,
            "cam_xuc_trung_tinh": 0.05, "cam_xuc_tich_cuc": 0.05,
            "chu_de": "Giảng viên", "chu_de_do_tin_cay": 0.9, "nhieu_y": False,
        })
    df = pd.DataFrame(rows)

    ranks = compute_rankings(df, "giang_vien", min_n=10)
    by_name = {r["ten"]: r for r in ranks}
    assert by_name["GV A01"]["du_du_lieu"] is True
    assert by_name["GV B02"]["du_du_lieu"] is False
    assert "Chưa đủ dữ liệu" in by_name["GV B02"]["ghi_chu"]

    alerts = compute_alerts(df, min_n=10, alert_neg_pct=40.0, alert_delta_pp=15.0)
    assert any(a["ten"] == "GV A01" and a["loai_canh_bao"] == "tang_dot_bien" for a in alerts)
    # GV B02 không đủ 10 ý kiến nên không bị đưa vào cảnh báo
    assert not any(a["ten"] == "GV B02" for a in alerts)

    dash = compute_dashboard(df, [], {"id": "t1", "so_dong": len(df), "so_dong_hop_le": len(df), "so_dong_bo_qua": 0}, filters={"hoc_ky": "HK2"}, min_n=10)
    assert dash["tong_quan"]["so_y_kien"] == 16


def test_luong_tac_vu_nen_va_luu_dia(tmp_path, monkeypatch):
    store = AnalysisStore(results_dir=tmp_path / "analyses", max_analyses=5, batch_size=2)
    monkeypatch.setattr(analyses_api, "_store", store)

    csv_text = (
        "y_kien,giang_vien,hoc_phan,khoa,hoc_ky\n"
        "thầy dạy rất nhiệt tình nhưng phòng học nóng,GV A01,CSDL,CNTT,HK1\n"
        "cô giảng hay tận tâm,GV A01,CSDL,CNTT,HK1\n"
        "máy chiếu hỏng phòng học nóng,GV A02,Mạng,CNTT,HK2\n"
        ",GV A02,Mạng,CNTT,HK2\n"
    )
    # Kiểm tra /inspect
    ins = client.post(
        "/api/analyses/inspect",
        files={"file": ("test.csv", io.BytesIO(csv_text.encode("utf-8-sig")), "text/csv")},
    )
    assert ins.status_code == 200
    assert ins.json()["goi_y_cot"]["giang_vien"] == "giang_vien"

    # Khởi chạy tác vụ nền
    r = client.post(
        "/api/analyses",
        files={"file": ("test.csv", io.BytesIO(csv_text.encode("utf-8-sig")), "text/csv")},
    )
    assert r.status_code == 200
    aid = r.json()["id"]

    # Chờ hoàn thành qua endpoint /status
    deadline = time.time() + 15
    status_data = None
    while time.time() < deadline:
        st = client.get(f"/api/analyses/{aid}/status")
        assert st.status_code == 200
        status_data = st.json()
        if status_data["trang_thai"] == "hoan_thanh":
            break
        time.sleep(0.1)

    assert status_data is not None and status_data["trang_thai"] == "hoan_thanh"
    assert status_data["tien_do"] == 100.0
    assert "vi_tri_hang_doi" in status_data and "hang_doi" in status_data
    assert status_data["so_dong"] == 4 and status_data["so_dong_hop_le"] == 3 and status_data["so_dong_bo_qua"] == 1

    # Kiểm tra /api/analyses trả kèm hang_doi
    lst = client.get("/api/analyses").json()
    assert "hang_doi" in lst and isinstance(lst["hang_doi"], list)

    # Kiểm tra tệp đã ghi xuống đĩa (CSV + JSON)
    out_dir = tmp_path / "analyses" / aid
    assert (out_dir / "meta.json").exists()
    assert (out_dir / "rows.csv").exists()
    assert (out_dir / "clauses.json").exists()

    # Lấy dashboard và lọc theo khoa / học kỳ / chế độ theo ý
    dash = client.get(f"/api/analyses/{aid}?che_do=cau").json()
    assert dash["tong_quan"]["so_y_kien"] == 3
    dash_hk2 = client.get(f"/api/analyses/{aid}?hoc_ky=HK2").json()
    assert dash_hk2["tong_quan"]["so_y_kien"] == 1

    # Lấy danh sách dòng
    rows_resp = client.get(f"/api/analyses/{aid}/rows?limit=10").json()
    assert rows_resp["tong"] == 3

    # Khởi tạo AnalysisStore mới đọc lại từ đĩa (mô phỏng khởi động lại server)
    store2 = AnalysisStore(results_dir=tmp_path / "analyses", max_analyses=5)
    assert any(item["id"] == aid for item in store2.list_analyses())
    reloaded = store2.get_data(aid)
    assert reloaded is not None and len(reloaded[1]) == 4


def test_du_lieu_minh_hoa_va_api_demo(tmp_path, monkeypatch):
    from scripts.tao_du_lieu_demo import DEMO_NOTE, tao_du_lieu_demo

    df_a = tao_du_lieu_demo(n_rows=60, seed=2025)
    df_b = tao_du_lieu_demo(n_rows=60, seed=2025)
    assert len(df_a) == 60
    assert df_a.equals(df_b)  # tái lập theo seed cố định
    assert (df_a["ghi_chu"] == DEMO_NOTE).all()

    store = AnalysisStore(results_dir=tmp_path / "analyses", max_analyses=5, batch_size=32)
    monkeypatch.setattr(analyses_api, "_store", store)
    r = client.post("/api/analyses/demo?n_rows=30")
    assert r.status_code == 200
    j = r.json()
    assert j["la_du_lieu_demo"] is True
    aid = j["id"]
    deadline = time.time() + 15
    while time.time() < deadline:
        if client.get(f"/api/analyses/{aid}/status").json()["trang_thai"] == "hoan_thanh":
            break
        time.sleep(0.1)
    dash = client.get(f"/api/analyses/{aid}").json()
    assert dash["la_du_lieu_demo"] is True
    assert dash["tong_quan"]["so_y_kien"] == 30
