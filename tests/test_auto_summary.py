"""Kiểm thử Mục 5 – Câu tóm tắt tự động đầu Tổng quan."""
import pandas as pd

from app.services.analysis import compute_dashboard


def _make_df():
    rows = []
    # HK1: 10 câu tích cực cho HP Mạng
    for i in range(10):
        rows.append({
            "row_id": i,
            "hop_le": True,
            "y_kien": "Thầy giảng rất dễ hiểu và nhiệt tình",
            "sau_tien_xu_ly": "thầy giảng rất dễ_hiểu và nhiệt_tình",
            "giang_vien": "GV A01",
            "hoc_phan": "Mạng máy tính",
            "khoa": "CNTT",
            "hoc_ky": "HK1 2025-2026",
            "cam_xuc": "Tích cực",
            "cam_xuc_do_tin_cay": 0.95,
            "chu_de": "Giảng viên",
            "chu_de_do_tin_cay": 0.92,
            "nhieu_y": False,
        })
    # HK2: 10 câu tiêu cực cho HP Mạng về máy chiếu mờ
    for i in range(10, 20):
        rows.append({
            "row_id": i,
            "hop_le": True,
            "y_kien": "Phòng học nóng và máy chiếu mờ quá",
            "sau_tien_xu_ly": "phòng_học nóng và máy_chiếu mờ quá",
            "giang_vien": "GV A01",
            "hoc_phan": "Mạng máy tính",
            "khoa": "CNTT",
            "hoc_ky": "HK2 2025-2026",
            "cam_xuc": "Tiêu cực",
            "cam_xuc_do_tin_cay": 0.94,
            "chu_de": "Cơ sở vật chất",
            "chu_de_do_tin_cay": 0.91,
            "nhieu_y": False,
        })
    return pd.DataFrame(rows)


def test_tom_tat_tu_dong_du_thong_tin_va_cap_nhat_theo_loc():
    df = _make_df()
    meta = {"id": "s1", "ten_tep": "demo.csv", "so_dong": 20, "so_dong_hop_le": 20, "so_dong_bo_qua": 0}
    dash = compute_dashboard(df, [], meta, min_n=10)
    summary = dash["tom_tat_tu_dong"]

    assert "20 phản hồi" in summary
    assert "50,0%" in summary
    assert "Cơ sở vật chất" in summary
    assert "máy chiếu" in summary or "phòng học" in summary
    assert "Cảnh báo tăng đột biến mạnh nhất" in summary
    assert "Mạng máy tính" in summary or "GV A01" in summary

    # Lọc riêng HK1 → tỉ lệ tiêu cực 0%, không có cảnh báo tăng đột biến
    dash_hk1 = compute_dashboard(df, [], meta, filters={"hoc_ky": "HK1 2025-2026"}, min_n=10)
    s_hk1 = dash_hk1["tom_tat_tu_dong"]
    assert "10 phản hồi" in s_hk1
    assert "0,0%" in s_hk1
    assert "Cảnh báo tăng đột biến" not in s_hk1
