"""
preprocess.py – Quy trình tiền xử lý dùng chung cho SVM, BiLSTM và PhoBERT
Đồ án: Phân tích cảm xúc và chủ đề phản hồi tiếng Việt của sinh viên (UIT-VSFC)

Các bước (theo thứ tự):
  1. Chuẩn hóa Unicode về dạng NFC và viết thường
  2. Chuẩn hóa vị trí dấu thanh (kiểu cũ "hoà" -> "hòa")
  3. Thay token ẩn danh "wzjwz123" bằng một ký hiệu chung
  4. Rút gọn ký tự lặp kéo dài ("quáaaa" -> "quá")
  5. Thay từ viết tắt / teencode phổ biến
  6. Bỏ ký tự đặc biệt, gom khoảng trắng
  7. Tách từ tiếng Việt (underthesea): "giảng viên" -> "giảng_viên"
"""
import os
import re
import unicodedata

NAME_TOKEN = "tên_riêng"

# 2. Dấu thanh kiểu mới -> kiểu cũ (thống nhất một cách viết)
_TONE_MAP = {
    "oà": "òa", "oá": "óa", "oả": "ỏa", "oã": "õa", "oạ": "ọa",
    "oè": "òe", "oé": "óe", "oẻ": "ỏe", "oẽ": "õe", "oẹ": "ọe",
    "uỳ": "ùy", "uý": "úy", "uỷ": "ủy", "uỹ": "ũy", "uỵ": "ụy",
}
_TONE_RE = re.compile(r"(?<![a-zà-ỹđ])([a-zđ]*?)(" + "|".join(_TONE_MAP) + r")(?![a-zà-ỹđ])")

# 5. Viết tắt / teencode (chỉ thay khi đứng thành một từ riêng)
ABBREV = {
    "ko": "không", "k": "không", "kg": "không", "khg": "không", "hok": "không", "hong": "không",
    "dc": "được", "đc": "được", "duoc": "được",
    "gv": "giảng viên", "sv": "sinh viên", "svien": "sinh viên",
    "cntt": "công nghệ thông tin", "ctđt": "chương trình đào tạo", "csvc": "cơ sở vật chất",
    "lt": "lý thuyết", "hk": "học kỳ", "tg": "thời gian",
    "j": "gì", "vs": "với", "r": "rồi", "mn": "mọi người",
    "mik": "mình", "mk": "mình", "nhìu": "nhiều", "bít": "biết",
    "thik": "thích", "dzậy": "vậy", "zậy": "vậy",
}

ABBREV_V2 = {
    **ABBREV,
    "e": "em",
    "z": "vậy", "zị": "vậy", "dzị": "vậy", "v": "vậy",
    "kh": "không", "hem": "không", "hông": "không", "hổng": "không",
    "thui": "thôi",
    "cx": "cũng", "cg": "cũng",
    "bt": "bình thường",
    "ns": "nói", "nch": "nói chuyện",
    "trc": "trước",
    "ntn": "như thế nào",
    "lm": "làm",
    "vd": "ví dụ",
    "ib": "nhắn tin", "rep": "trả lời",
    "iu": "yêu", "thw": "thương",
    "ktx": "ký túc xá",
    "đkhp": "đăng ký học phần", "hp": "học phần",
    "hd": "hướng dẫn", "nd": "nội dung", "btl": "bài tập lớn",
    "kì": "kỳ", "kĩ": "kỹ",
    "deadline": "hạn nộp",
}

_ABBREV_RE = re.compile(r"(?<![\wà-ỹđ])(" + "|".join(sorted(map(re.escape, ABBREV), key=len, reverse=True)) + r")(?![\wà-ỹđ])")
_ABBREV_V2_RE = re.compile(r"(?<![\wà-ỹđ])(" + "|".join(sorted(map(re.escape, ABBREV_V2), key=len, reverse=True)) + r")(?![\wà-ỹđ])")
_NUM_PHUT_RE = re.compile(r"(?<![\wà-ỹđ])(\d+)p(?![\wà-ỹđ])")

_ANON_RE = re.compile(r"wzjwz\d*")
_REPEAT_RE = re.compile(r"([a-zà-ỹđ])\1{2,}")
_SPECIAL_RE = re.compile(r"[^\w\sà-ỹđ_]")
_SPACE_RE = re.compile(r"\s+")


def normalize_unicode(text: str) -> str:
    return unicodedata.normalize("NFC", str(text)).lower()

def normalize_tone(text: str) -> str:
    def _fix(m):
        pre, v = m.group(1), m.group(2)
        if v.startswith("u") and pre.endswith("q"):   # "quý", "quỳ" đã đúng chuẩn
            return m.group(0)
        return pre + _TONE_MAP[v]
    return _TONE_RE.sub(_fix, text)

def replace_anon(text: str) -> str:
    return _ANON_RE.sub(NAME_TOKEN, text)

def reduce_repeat(text: str) -> str:
    return _REPEAT_RE.sub(r"\1", text)

def expand_abbrev(text: str, version: str | None = None) -> str:
    ver = (version or os.environ.get("ABBREV_VERSION", "v2")).strip().lower()
    if ver == "v1":
        return _ABBREV_RE.sub(lambda m: ABBREV[m.group(1)], text)
    text = _NUM_PHUT_RE.sub(r"\1 phút", text)
    return _ABBREV_V2_RE.sub(lambda m: ABBREV_V2[m.group(1)], text)

def remove_special(text: str) -> str:
    return _SPACE_RE.sub(" ", _SPECIAL_RE.sub(" ", text)).strip()

STEPS = [
    ("1. Chuẩn hóa Unicode + viết thường", normalize_unicode),
    ("2. Chuẩn hóa dấu thanh", normalize_tone),
    ("3. Thay token ẩn danh", replace_anon),
    ("4. Rút gọn ký tự lặp", reduce_repeat),
    ("5. Thay viết tắt", expand_abbrev),
    ("6. Bỏ ký tự đặc biệt", remove_special),
]

def clean_text(text: str, abbrev_version: str | None = None) -> str:
    for _, fn in STEPS:
        if fn is expand_abbrev:
            text = expand_abbrev(text, version=abbrev_version)
        else:
            text = fn(text)
    return text


_segmenter = None
def _get_segmenter():
    global _segmenter
    if _segmenter is None:
        from underthesea import word_tokenize
        _segmenter = lambda s: word_tokenize(s, format="text")
    return _segmenter

def segment(text: str) -> str:
    """7. Tách từ tiếng Việt; giữ nguyên ký hiệu tên_riêng."""
    if not text:
        return text
    seg = _get_segmenter()
    parts = [seg(p.strip()) if p.strip() else "" for p in text.split(NAME_TOKEN)]
    return f" {NAME_TOKEN} ".join(parts).strip().replace("  ", " ")

def preprocess(text: str, abbrev_version: str | None = None) -> str:
    """Toàn bộ quy trình: làm sạch + tách từ. Dùng cho cả huấn luyện và ứng dụng web."""
    return segment(clean_text(text, abbrev_version=abbrev_version))


if __name__ == "__main__":
    for s in ["Thầy dạy rất hay, nhiệt tìnhhhh!!!", "gv ko sửa bài cho sv , hoà nhã với wzjwz12 :))"]:
        print(s, "->", preprocess(s))
