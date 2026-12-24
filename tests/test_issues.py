"""Kiểm thử F2 – Trích vấn đề nổi bật và điểm mạnh bằng log-odds có làm trơn."""
import pandas as pd

from app.services.issues import mine_issues_and_strengths


def _make_sample_df():
    rows = []
    # Cơ sở vật chất – tiêu cực: máy_chiếu xuất hiện nhiều (kèm mờ/hỏng) và tên_riêng phải bị bỏ
    csvc_neg = [
        ("máy chiếu phòng học quá mờ", "máy_chiếu phòng_học quá mờ tên_riêng", 0.96),
        ("máy chiếu mờ không nhìn thấy chữ", "máy_chiếu mờ không nhìn thấy chữ", 0.94),
        ("máy chiếu mờ và rất nóng", "máy_chiếu mờ và rất nóng", 0.91),
        ("phòng học máy chiếu hỏng mờ quá", "phòng_học máy_chiếu hỏng mờ quá", 0.98),
        ("máy chiếu bị mờ suốt cả buổi", "máy_chiếu bị mờ suốt cả buổi", 0.89),
    ]
    for yk, seg, p in csvc_neg:
        rows.append({
            "row_id": len(rows), "y_kien": yk, "sau_tien_xu_ly": seg,
            "giang_vien": "GV A01", "hoc_phan": "CSDL", "khoa": "CNTT", "hoc_ky": "HK1",
            "hop_le": True, "cam_xuc": "Tiêu cực", "cam_xuc_do_tin_cay": p,
            "cam_xuc_tieu_cuc": p, "cam_xuc_trung_tinh": 0.02, "cam_xuc_tich_cuc": 1 - p - 0.02,
            "chu_de": "Cơ sở vật chất", "chu_de_do_tin_cay": 0.95, "nhieu_y": False,
        })

    # Giảng viên – tích cực: nhiệt_tình được khen nhiều
    gv_pos = [
        ("thầy dạy rất nhiệt tình và dễ hiểu", "thầy dạy rất nhiệt_tình và dễ_hiểu", 0.97),
        ("cô giảng bài nhiệt tình tận tâm", "cô giảng_bài nhiệt_tình tận_tâm", 0.95),
        ("giảng viên nhiệt tình hỗ trợ sinh viên", "giảng_viên nhiệt_tình hỗ_trợ sinh_viên", 0.92),
        ("thầy hướng dẫn rất nhiệt tình", "thầy hướng_dẫn rất nhiệt_tình", 0.90),
    ]
    for yk, seg, p in gv_pos:
        rows.append({
            "row_id": len(rows), "y_kien": yk, "sau_tien_xu_ly": seg,
            "giang_vien": "GV A01", "hoc_phan": "CSDL", "khoa": "CNTT", "hoc_ky": "HK1",
            "hop_le": True, "cam_xuc": "Tích cực", "cam_xuc_do_tin_cay": p,
            "cam_xuc_tieu_cuc": 0.02, "cam_xuc_trung_tinh": 0.02, "cam_xuc_tich_cuc": p,
            "chu_de": "Giảng viên", "chu_de_do_tin_cay": 0.95, "nhieu_y": False,
        })

    # Chương trình đào tạo – trung tính làm nền
    for i in range(4):
        rows.append({
            "row_id": len(rows), "y_kien": f"môn học có ba tín chỉ {i}",
            "sau_tien_xu_ly": "môn_học có ba tín_chỉ",
            "giang_vien": "GV A02", "hoc_phan": "Web", "khoa": "CNTT", "hoc_ky": "HK1",
            "hop_le": True, "cam_xuc": "Trung tính", "cam_xuc_do_tin_cay": 0.8,
            "cam_xuc_tieu_cuc": 0.1, "cam_xuc_trung_tinh": 0.8, "cam_xuc_tich_cuc": 0.1,
            "chu_de": "Chương trình đào tạo", "chu_de_do_tin_cay": 0.9, "nhieu_y": False,
        })
    return pd.DataFrame(rows)


def test_may_chieu_nam_trong_top_van_de_csvc():
    df = _make_sample_df()
    res = mine_issues_and_strengths(df, min_count=3, top_k=5)
    csvc_issues = res["van_de_noi_bat"]["Cơ sở vật chất"]
    assert len(csvc_issues) >= 1
    terms = [it["cum_tu"] for it in csvc_issues]
    assert any("máy_chiếu" in t for t in terms)
    # Không chứa tên_riêng
    assert all("tên_riêng" not in t for t in terms)
    # Kiểm tra gộp trùng lặp: không xuất hiện đồng thời cả "máy_chiếu" và "máy_chiếu mờ"
    assert not ("máy_chiếu" in terms and "máy_chiếu mờ" in terms)
    # Tối đa 3 câu tiêu biểu và sắp theo xác suất tiêu cực giảm dần
    top0 = csvc_issues[0]
    assert 1 <= len(top0["cau_tieu_bieu"]) <= 3
    probs = [ex["xac_suat"] for ex in top0["cau_tieu_bieu"]]
    assert probs == sorted(probs, reverse=True)


def test_diem_manh_giang_vien():
    df = _make_sample_df()
    res = mine_issues_and_strengths(df, min_count=3, top_k=5)
    gv_strengths = res["diem_manh"]["Giảng viên"]
    assert len(gv_strengths) >= 1
    assert any("nhiệt_tình" in it["cum_tu"] for it in gv_strengths)
    assert gv_strengths[0]["so_luot_nhac"] >= 3
    assert gv_strengths[0]["ti_le_phan_tram"] > 0
