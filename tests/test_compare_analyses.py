"""Kiểm thử Mục 7 – So sánh 2 phiên phân tích."""
import pandas as pd

from app.services.analysis import compare_analyses


def _build_session(rows_spec):
    rows = []
    for idx, (text, seg, cx, cd) in enumerate(rows_spec):
        rows.append({
            "row_id": idx,
            "hop_le": True,
            "y_kien": text,
            "sau_tien_xu_ly": seg,
            "giang_vien": "GV A01",
            "hoc_phan": "CSDL",
            "khoa": "CNTT",
            "hoc_ky": "HK1",
            "cam_xuc": cx,
            "cam_xuc_do_tin_cay": 0.92,
            "chu_de": cd,
            "chu_de_do_tin_cay": 0.90,
            "nhieu_y": False,
        })
    return pd.DataFrame(rows)


def test_so_sanh_hai_phien_chenh_lech_va_van_de_moi():
    # Phiên 1: Cơ sở vật chất chủ yếu tích cực, chỉ 1 câu tiêu cực về quạt
    df1 = _build_session([
        ("Phòng học mát mẻ và sạch sẽ", "phòng_học mát_mẻ và sạch_sẽ", "Tích cực", "Cơ sở vật chất"),
        ("Phòng học rộng rãi thoáng mát", "phòng_học rộng_rãi thoáng mát", "Tích cực", "Cơ sở vật chất"),
        ("Phòng học sạch đẹp", "phòng_học sạch đẹp", "Tích cực", "Cơ sở vật chất"),
        ("Quạt hơi kêu to", "quạt hơi kêu to", "Tiêu cực", "Cơ sở vật chất"),
        ("Thầy dạy rất hay", "thầy dạy rất hay", "Tích cực", "Giảng viên"),
    ])
    # Phiên 2: Cơ sở vật chất tăng mạnh tiêu cực và xuất hiện cụm mới "máy chiếu" (4 lần)
    df2 = _build_session([
        ("Máy chiếu mờ quá không thấy chữ", "máy_chiếu mờ quá không thấy chữ", "Tiêu cực", "Cơ sở vật chất"),
        ("Máy chiếu hỏng liên tục trong giờ", "máy_chiếu hỏng liên_tục trong giờ", "Tiêu cực", "Cơ sở vật chất"),
        ("Máy chiếu bị mờ và tối", "máy_chiếu bị mờ và tối", "Tiêu cực", "Cơ sở vật chất"),
        ("Máy chiếu phòng này rất mờ", "máy_chiếu phòng này rất mờ", "Tiêu cực", "Cơ sở vật chất"),
        ("Thầy dạy rất hay", "thầy dạy rất hay", "Tích cực", "Giảng viên"),
    ])

    res = compare_analyses(
        {"id": "a1", "ten_tep": "hk1.csv", "thoi_gian_tao": "2026-01-01"},
        df1,
        {"id": "a2", "ten_tep": "hk2.csv", "thoi_gian_tao": "2026-06-01"},
        df2,
        min_count=3,
    )

    csvc = next(r for r in res["theo_chu_de"] if r["chu_de"] == "Cơ sở vật chất")
    assert csvc["ti_le_1"]["Tiêu cực"] == 25.0
    assert csvc["ti_le_2"]["Tiêu cực"] == 100.0
    assert csvc["chenh_lech_tieu_cuc"] == 75.0

    gv = next(r for r in res["theo_chu_de"] if r["chu_de"] == "Giảng viên")
    assert gv["chenh_lech_tieu_cuc"] == 0.0

    new_terms = [it["hien_thi"] for it in res["van_de_moi_xuat_hien"]]
    assert any("máy chiếu" in t for t in new_terms)
