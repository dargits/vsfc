"""
F1 – Đọc tệp khảo sát (CSV, XLSX) và tự động đoán ghép cột (có dấu / không dấu).
"""
from __future__ import annotations

import io
import re
import unicodedata
from typing import Any

import pandas as pd

OPTIONAL_ROLES = ("giang_vien", "hoc_phan", "khoa", "hoc_ky")
ALL_ROLES = ("y_kien",) + OPTIONAL_ROLES

_EXACT_ALIASES: dict[str, set[str]] = {
    "y_kien": {
        "y_kien", "phan_hoi", "noi_dung", "cau_phan_hoi", "nhan_xet", "gop_y",
        "danh_gia", "binh_luan", "noi_dung_phan_hoi", "y_kien_sinh_vien",
        "comment", "feedback", "text", "review", "sentence",
    },
    "giang_vien": {
        "giang_vien", "gv", "giao_vien", "thay_co", "ten_gv", "ten_giang_vien",
        "ma_gv", "ma_giang_vien", "lecturer", "teacher", "instructor",
    },
    "hoc_phan": {
        "hoc_phan", "mon_hoc", "mon", "ten_mon", "ten_hoc_phan", "ma_hoc_phan",
        "ma_mon", "hp", "course", "subject",
    },
    "khoa": {
        "khoa", "bo_mon", "khoa_bo_mon", "don_vi", "ten_khoa", "faculty", "department",
    },
    "hoc_ky": {
        "hoc_ky", "hk", "ky_hoc", "ky", "nam_hoc", "dot", "dot_khao_sat",
        "semester", "term",
    },
}

_SUBSTR_ALIASES: dict[str, tuple[str, ...]] = {
    "y_kien": ("phan_hoi", "y_kien", "noi_dung", "nhan_xet", "gop_y", "binh_luan", "feedback", "comment"),
    "giang_vien": ("giang_vien", "giao_vien", "ten_gv", "lecturer", "teacher"),
    "hoc_phan": ("hoc_phan", "mon_hoc", "ten_mon", "course", "subject"),
    "khoa": ("khoa", "bo_mon", "don_vi", "faculty", "department"),
    "hoc_ky": ("hoc_ky", "ky_hoc", "nam_hoc", "dot_khao_sat", "semester", "term"),
}


def normalize_col_name(name: Any) -> str:
    """Bỏ dấu tiếng Việt, chuyển chữ thường, thay ký tự không phải chữ/số thành `_`."""
    s = str(name or "").strip()
    s = s.replace("đ", "d").replace("Đ", "d")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s


def read_tabular_bytes(raw: bytes, filename: str) -> pd.DataFrame:
    """
    Đọc tệp CSV hoặc Excel (.xlsx) từ bytes thành DataFrame toàn chuỗi.
    Ném `ValueError` với thông báo tiếng Việt rõ ràng khi lỗi định dạng.
    """
    lower = (filename or "").lower()
    if lower.endswith(".xlsx"):
        try:
            df = pd.read_excel(io.BytesIO(raw), engine="openpyxl", dtype=str, keep_default_na=False)
        except Exception as e:
            raise ValueError(f"Không đọc được tệp Excel (.xlsx): {e}") from e
    elif lower.endswith(".csv"):
        df = None
        last_err = None
        for enc in ("utf-8-sig", "cp1258", "cp1252"):
            try:
                df = pd.read_csv(io.BytesIO(raw), encoding=enc, dtype=str, keep_default_na=False)
                break
            except UnicodeDecodeError as e:
                last_err = e
                continue
            except pd.errors.ParserError as e:
                raise ValueError(f"Tệp CSV bị lỗi định dạng: {e}") from e
        if df is None:
            raise ValueError(
                "Không đọc được bảng mã của tệp CSV. Hãy lưu lại dưới dạng 'CSV UTF-8'."
            ) from last_err
    else:
        raise ValueError("Chỉ hỗ trợ tệp .csv hoặc .xlsx.")

    if df.empty or len(df.columns) == 0:
        raise ValueError("Tệp không có dữ liệu.")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def guess_columns(df: pd.DataFrame) -> dict[str, str]:
    """
    Tự đoán ghép cột từ tiêu đề (và độ dài văn bản cho cột phản hồi).
    Trả về dict `{role: column_name_or_empty}` với các khóa:
    `y_kien`, `giang_vien`, `hoc_phan`, `khoa`, `hoc_ky`.
    """
    cols = [str(c) for c in df.columns]
    norm_map = {c: normalize_col_name(c) for c in cols}
    result: dict[str, str] = {r: "" for r in ALL_ROLES}
    used: set[str] = set()

    # Vòng 1: khớp chính xác
    for role in ALL_ROLES:
        aliases = _EXACT_ALIASES[role]
        for c in cols:
            if c not in used and norm_map[c] in aliases:
                result[role] = c
                used.add(c)
                break

    # Vòng 2: khớp chuỗi con
    for role in ALL_ROLES:
        if result[role]:
            continue
        substrs = _SUBSTR_ALIASES[role]
        for c in cols:
            if c not in used and any(sub in norm_map[c] for sub in substrs):
                result[role] = c
                used.add(c)
                break

    # Nếu chưa đoán được cột phản hồi -> chọn cột có độ dài văn bản trung bình lớn nhất (ưu tiên chưa dùng)
    if not result["y_kien"] and cols:
        candidates = [c for c in cols if c not in used] or cols
        result["y_kien"] = max(candidates, key=lambda c: df[c].astype(str).str.len().mean())

    return result


TEMPLATE_COLUMNS = ["Khoa", "Học kỳ", "Giảng viên", "Học phần", "Ý kiến phản hồi"]
TEMPLATE_SAMPLE_ROWS = [
    ["CNTT", "HK1 2025-2026", "GV A01", "Cơ sở dữ liệu", "Thầy giảng rất dễ hiểu, ví dụ thực tế và luôn hỗ trợ sinh viên sửa bài tập."],
    ["CNTT", "HK1 2025-2026", "GV A02", "Mạng máy tính", "Phòng học hơi nóng, máy chiếu bị mờ nên khó nhìn chữ trên bảng."],
    ["CNTT", "HK2 2025-2026", "GV A01", "Cơ sở dữ liệu", "Môn học hay và hữu ích, tuy nhiên đề thi cuối kỳ hơi dài so với thời gian làm bài."],
    ["Kinh tế", "HK2 2025-2026", "GV B03", "Kinh tế vi mô", "Cô dạy nhiệt tình, bài giảng rõ ràng nhưng giáo trình cập nhật hơi chậm."],
    ["Điện - Điện tử", "HK2 2025-2026", "GV C01", "Mạch điện tử", "Phòng thực hành có đầy đủ thiết bị, trợ giảng hướng dẫn rất tận tâm."],
]


def build_template_xlsx() -> bytes:
    """Sinh tệp mẫu Excel (.xlsx) gồm 5 cột chuẩn và 5 dòng ví dụ."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Mau_khao_sat"

    header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")

    ws.append(TEMPLATE_COLUMNS)
    for idx in range(1, len(TEMPLATE_COLUMNS) + 1):
        cell = ws.cell(row=1, column=idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row in TEMPLATE_SAMPLE_ROWS:
        ws.append(row)

    col_widths = [18, 16, 16, 22, 72]
    for idx, w in enumerate(col_widths, start=1):
        col_letter = chr(ord("A") + idx - 1)
        ws.column_dimensions[col_letter].width = w

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
