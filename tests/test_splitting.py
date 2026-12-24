"""Kiểm thử F3 – Tách câu nhiều ý (hàm thuần)."""
from app.services.splitting import analyze_clauses, analyze_clauses_batch, split_clauses


def test_tach_nhung():
    parts = split_clauses("thầy dạy hay nhưng phòng học nóng")
    assert parts == ["thầy dạy hay", "phòng học nóng"]


def test_khong_tach_cau_don():
    assert split_clauses("cô dạy không nhiệt tình lắm") == ["cô dạy không nhiệt tình lắm"]


def test_tach_tuy_nhien():
    parts = split_clauses("môn học hay, tuy nhiên đề thi quá dài")
    assert parts == ["môn học hay", "đề thi quá dài"]


def test_khong_tach_cau_ngan():
    assert split_clauses("ok") == ["ok"]
    assert split_clauses("") == []


def test_tach_tuy_nhung_va_dau_cham_phay():
    parts = split_clauses("tuy bài giảng hơi khó nhưng thầy giải thích rất kỹ")
    assert parts == ["bài giảng hơi khó", "thầy giải thích rất kỹ"]

    parts2 = split_clauses("giảng viên nhiệt tình; phòng học quá chật")
    assert parts2 == ["giảng viên nhiệt tình", "phòng học quá chật"]


def test_tach_dau_phay_nguong_3_tu():
    # Vế phải chỉ có 2 từ -> không tách
    assert split_clauses("phòng học nóng, máy hỏng") == ["phòng học nóng, máy hỏng"]
    # Cả hai vế đều >= 3 từ -> tách
    assert split_clauses("thầy dạy rất hay, phòng học quá nóng") == [
        "thầy dạy rất hay",
        "phòng học quá nóng",
    ]


def test_khong_tach_pho_tu_con():
    # "không còn" không phải liên từ tương phản
    assert split_clauses("em không còn thắc mắc gì thêm") == ["em không còn thắc mắc gì thêm"]
    # "còn" tương phản giữa hai vế -> tách
    assert split_clauses("thầy giảng dễ hiểu, còn tài liệu hơi cũ") == [
        "thầy giảng dễ hiểu",
        "tài liệu hơi cũ",
    ]


def test_analyze_clauses_nhieu_y():
    def fake_predict(texts):
        out = []
        for t in texts:
            if "thầy" in t:
                out.append({"cam_xuc": "Tích cực", "chu_de": "Giảng viên", "sau_tien_xu_ly": t})
            else:
                out.append({"cam_xuc": "Tiêu cực", "chu_de": "Cơ sở vật chất", "sau_tien_xu_ly": t})
        return out

    res = analyze_clauses("thầy dạy hay nhưng phòng học nóng", fake_predict)
    assert res["nhieu_y"] is True
    assert len(res["cac_y"]) == 2
    assert res["cac_y"][0]["cam_xuc"] == "Tích cực"
    assert res["cac_y"][1]["cam_xuc"] == "Tiêu cực"

    # Hai vế cùng cảm xúc và chủ đề -> không đánh dấu nhiều ý
    def same_predict(texts):
        return [{"cam_xuc": "Tích cực", "chu_de": "Giảng viên", "sau_tien_xu_ly": t} for t in texts]

    res2 = analyze_clauses("thầy dạy hay, thầy giảng rất nhiệt tình", same_predict)
    assert res2["nhieu_y"] is False
    assert res2["cac_y"] == []

    # Kiểm tra batch
    batch = analyze_clauses_batch(
        ["ok", "thầy dạy hay nhưng phòng học nóng"],
        fake_predict,
    )
    assert batch[0]["nhieu_y"] is False
    assert batch[1]["nhieu_y"] is True and len(batch[1]["cac_y"]) == 2
