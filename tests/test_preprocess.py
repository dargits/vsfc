"""Kiểm thử tiền xử lý từ điển viết tắt ABBREV (v1) và ABBREV_V2 + quy tắc \d+p."""
import pytest

from app import preprocess as P


def test_abbrev_v1_giu_nguyen_ven():
    # ABBREV gốc không chứa các mục mới của v2 và không chứa "đt"
    assert "ko" in P.ABBREV and P.ABBREV["gv"] == "giảng viên"
    for new_key in ("e", "cx", "btl", "deadline", "đkhp", "đt"):
        assert new_key not in P.ABBREV


def test_abbrev_v2_khong_chua_dt():
    assert "đt" not in P.ABBREV_V2
    assert P.clean_text("đt của em bị hết pin", abbrev_version="v2") == "đt của em bị hết pin"


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("e thấy môn này ổn", "em thấy môn này ổn"),
        ("sao z thầy", "sao vậy thầy"),
        ("sao zị cô", "sao vậy cô"),
        ("sao dzị", "sao vậy"),
        ("sao v bạn", "sao vậy bạn"),
        ("kh hiểu bài", "không hiểu bài"),
        ("hem thấy slide", "không thấy slide"),
        ("hông có tài liệu", "không có tài liệu"),
        ("hổng hiểu gì", "không hiểu gì"),
        ("vậy thui ạ", "vậy thôi ạ"),
        ("môn này cx hay", "môn này cũng hay"),
        ("thầy cg nhiệt tình", "thầy cũng nhiệt tình"),
        ("chất lượng bt", "chất lượng bình thường"),
        ("cô ns hơi nhanh", "cô nói hơi nhanh"),
        ("thầy nch dễ gần", "thầy nói chuyện dễ gần"),
        ("bài trc dễ hơn", "bài trước dễ hơn"),
        ("làm bài ntn ạ", "làm bài như thế nào ạ"),
        ("e lm bài đầy đủ", "em làm bài đầy đủ"),
        ("thầy cho vd thực tế", "thầy cho ví dụ thực tế"),
        ("e ib hỏi bài mà cô rep rất nhanh", "em nhắn tin hỏi bài mà cô trả lời rất nhanh"),
        ("iu cô thw thầy", "yêu cô thương thầy"),
        ("wifi ktx chậm quá", "wifi ký túc xá chậm quá"),
        ("đkhp bị lỗi mạng", "đăng ký học phần bị lỗi mạng"),
        ("hp này rất bổ ích", "học phần này rất bổ ích"),
        ("thầy hd rất kĩ", "thầy hướng dẫn rất kỹ"),
        ("nd bài giảng rõ ràng", "nội dung bài giảng rõ ràng"),
        ("btl hơi nặng", "bài tập lớn hơi nặng"),
        ("học kì này ổn", "học kỳ này ổn"),
        ("deadline dí liên tục", "hạn nộp dí liên tục"),
    ],
)
def test_abbrev_v2_tat_ca_muc_moi(raw, expected):
    assert P.clean_text(raw, abbrev_version="v2") == expected


def test_quy_tac_p_chi_sau_so():
    assert P.clean_text("thầy hay đi muộn 15p và nghỉ sớm 5p", abbrev_version="v2") == "thầy hay đi muộn 15 phút và nghỉ sớm 5 phút"
    # "p" đứng riêng hoặc đứng trước số (mã phòng) KHÔNG được thay thành "phút"
    assert P.clean_text("học ở p 201 và phòng p302", abbrev_version="v2") == "học ở p 201 và phòng p302"
    # Với v1 không mở rộng 15p
    assert P.clean_text("đi muộn 15p", abbrev_version="v1") == "đi muộn 15p"


def test_bien_moi_truong_abbrev_version(monkeypatch):
    # Mặc định (không đặt biến môi trường) -> v2
    monkeypatch.delenv("ABBREV_VERSION", raising=False)
    assert P.clean_text("e cx làm btl kịp deadline 10p") == "em cũng làm bài tập lớn kịp hạn nộp 10 phút"

    # Ép về v1 -> chỉ mở rộng từ điển v1
    monkeypatch.setenv("ABBREV_VERSION", "v1")
    assert P.clean_text("gv ko rep btl 10p") == "giảng viên không rep btl 10p"

    # Đặt lại v2
    monkeypatch.setenv("ABBREV_VERSION", "v2")
    assert P.clean_text("gv ko rep btl 10p") == "giảng viên không trả lời bài tập lớn 10 phút"
