"""
F8 – Hàng đợi duyệt nhãn (độ tin cậy thấp hoặc tiêu cực mạnh), lưu bản sửa vào
`outputs/corrections.csv` để huấn luyện lại sau, và áp dụng nhãn đã sửa lên dashboard.
"""
from __future__ import annotations

import csv
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from app.predictor import LABELS
from app.services.config_store import get_runtime_config
from app.services.storage import get_corrections_file

DEFAULT_CORRECTIONS_PATH = get_corrections_file()
DEFAULT_LOW_CONF = float(os.environ.get("NGUONG_TIN_CAY", os.environ.get("REVIEW_LOW_CONF", 0.6)))
DEFAULT_STRONG_NEG = float(os.environ.get("REVIEW_STRONG_NEG", 0.85))

NEG_LABEL = LABELS["cam_xuc"][0]
NEU_LABEL = LABELS["cam_xuc"][1]
POS_LABEL = LABELS["cam_xuc"][2]

CORRECTIONS_COLUMNS = [
    "y_kien",
    "cam_xuc_mo_hinh",
    "chu_de_mo_hinh",
    "cam_xuc_sua",
    "chu_de_sua",
    "thoi_gian",
    "id_phien",
    "row_id",
]

_write_lock = threading.Lock()


def get_corrections_path(path: Path | str | None = None) -> Path:
    if path is not None:
        return Path(path)
    return get_corrections_file()


def list_corrections(path: Path | str | None = None) -> list[dict]:
    """Đọc toàn bộ lịch sử các bản sửa nhãn từ `corrections.csv` (mới nhất trước)."""
    p = get_corrections_path(path)
    if not p.exists():
        return []
    try:
        df = pd.read_csv(p, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    except Exception:
        return []
    if df.empty:
        return []
    recs = df.to_dict("records")
    recs.reverse()
    return recs


def load_corrections_map(path: Path | str | None = None) -> dict[str, dict]:
    """Trả về ánh xạ `{y_kien_da_cat_khoang_trang: ban_sua_moi_nhat}`."""
    p = get_corrections_path(path)
    if not p.exists():
        return {}
    try:
        df = pd.read_csv(p, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    except Exception:
        return {}
    mapping: dict[str, dict] = {}
    for rec in df.to_dict("records"):
        key = str(rec.get("y_kien", "")).strip()
        if key and rec.get("cam_xuc_sua") in LABELS["cam_xuc"] and rec.get("chu_de_sua") in LABELS["chu_de"]:
            mapping[key] = rec
    return mapping


def save_correction(
    y_kien: str,
    cam_xuc_mo_hinh: str,
    chu_de_mo_hinh: str,
    cam_xuc_sua: str,
    chu_de_sua: str,
    id_phien: str = "",
    row_id: str | int = "",
    path: Path | str | None = None,
) -> dict:
    """Lưu một bản sửa nhãn vào `outputs/corrections.csv` (UTF-8 BOM, khóa luồng an toàn)."""
    text = (y_kien or "").strip()
    if not text:
        raise ValueError("Câu phản hồi không được để trống.")
    if cam_xuc_sua not in LABELS["cam_xuc"]:
        raise ValueError(f"Nhãn cảm xúc sửa '{cam_xuc_sua}' không hợp lệ.")
    if chu_de_sua not in LABELS["chu_de"]:
        raise ValueError(f"Nhãn chủ đề sửa '{chu_de_sua}' không hợp lệ.")

    record = {
        "y_kien": text,
        "cam_xuc_mo_hinh": cam_xuc_mo_hinh or "",
        "chu_de_mo_hinh": chu_de_mo_hinh or "",
        "cam_xuc_sua": cam_xuc_sua,
        "chu_de_sua": chu_de_sua,
        "thoi_gian": datetime.now(timezone.utc).isoformat(),
        "id_phien": str(id_phien or ""),
        "row_id": str(row_id if row_id is not None else ""),
    }

    p = get_corrections_path(path)
    with _write_lock:
        p.parent.mkdir(parents=True, exist_ok=True)
        need_header = not p.exists() or p.stat().st_size == 0
        with p.open("a", encoding="utf-8-sig" if need_header else "utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CORRECTIONS_COLUMNS)
            if need_header:
                writer.writeheader()
            writer.writerow(record)

    return record


def apply_corrections_to_df(
    rows_df: pd.DataFrame,
    corrections_map: dict[str, dict],
) -> tuple[pd.DataFrame, int]:
    """
    Áp dụng nhãn đã sửa lên bản sao của `rows_df`.
    Trả về `(df_da_ap_dung, so_dong_duoc_sua)`.
    """
    if rows_df.empty or not corrections_map:
        return rows_df, 0

    out = rows_df.copy()
    applied = 0
    for idx, row in out.iterrows():
        if str(row.get("hop_le", "")).lower() not in ("true", "1", "yes"):
            continue
        key = str(row.get("y_kien", "")).strip()
        corr = corrections_map.get(key)
        if not corr:
            continue
        cx_new = corr["cam_xuc_sua"]
        cd_new = corr["chu_de_sua"]
        out.at[idx, "cam_xuc"] = cx_new
        out.at[idx, "chu_de"] = cd_new
        out.at[idx, "cam_xuc_do_tin_cay"] = 1.0
        out.at[idx, "chu_de_do_tin_cay"] = 1.0
        out.at[idx, "cam_xuc_tieu_cuc"] = 1.0 if cx_new == NEG_LABEL else 0.0
        out.at[idx, "cam_xuc_trung_tinh"] = 1.0 if cx_new == NEU_LABEL else 0.0
        out.at[idx, "cam_xuc_tich_cuc"] = 1.0 if cx_new == POS_LABEL else 0.0
        applied += 1

    return out, applied


def build_review_queue(
    rows_df: pd.DataFrame,
    corrections_map: dict[str, dict],
    low_conf: float | None = None,
    strong_neg: float | None = None,
    filter_mode: str = "tat_ca",
    limit: int = 100,
) -> dict:
    """
    Xây dựng hàng đợi duyệt gồm các câu có độ tin cậy thấp (< low_conf) hoặc tiêu cực mạnh (>= strong_neg).
    """
    cfg = get_runtime_config()
    lc = float(cfg["review_low_conf"]) if low_conf is None else low_conf
    sn = float(cfg["review_strong_neg"]) if strong_neg is None else strong_neg
    if rows_df.empty:
        return {"tong": 0, "chua_sua": 0, "da_sua": 0, "nguong_tin_cay": lc, "nguong_tieu_cuc": sn, "danh_sach": []}

    valid = rows_df[rows_df["hop_le"].astype(str).str.lower().isin(("true", "1", "yes"))]
    items: list[dict] = []
    for rec in valid.to_dict("records"):
        cx_conf = float(rec.get("cam_xuc_do_tin_cay", 0.0))
        cd_conf = float(rec.get("chu_de_do_tin_cay", 0.0))
        neg_prob = float(rec.get("cam_xuc_tieu_cuc", 0.0))
        is_low = (cx_conf < lc) or (cd_conf < lc)
        is_strong_neg = (rec.get("cam_xuc") == NEG_LABEL) and (neg_prob >= sn)
        if not (is_low or is_strong_neg):
            continue

        reasons = []
        if is_low:
            reasons.append(f"Độ tin cậy thấp (< {int(lc * 100)}%)")
        if is_strong_neg:
            reasons.append("Tiêu cực mạnh")

        text = str(rec.get("y_kien", "")).strip()
        corr = corrections_map.get(text)
        da_sua = corr is not None

        if filter_mode == "chua_sua" and da_sua:
            continue
        if filter_mode == "da_sua" and not da_sua:
            continue
        if filter_mode == "tin_cay_thap" and not is_low:
            continue
        if filter_mode == "tieu_cuc_manh" and not is_strong_neg:
            continue

        items.append({
            "row_id": int(rec.get("row_id", 0)),
            "y_kien": text,
            "giang_vien": rec.get("giang_vien", ""),
            "hoc_phan": rec.get("hoc_phan", ""),
            "hoc_ky": rec.get("hoc_ky", ""),
            "cam_xuc_mo_hinh": rec.get("cam_xuc", ""),
            "cam_xuc_do_tin_cay": round(cx_conf, 4),
            "chu_de_mo_hinh": rec.get("chu_de", ""),
            "chu_de_do_tin_cay": round(cd_conf, 4),
            "ly_do": reasons,
            "uu_tien_thap": min(cx_conf, cd_conf),
            "da_sua": da_sua,
            "cam_xuc_sua": corr["cam_xuc_sua"] if corr else rec.get("cam_xuc", ""),
            "chu_de_sua": corr["chu_de_sua"] if corr else rec.get("chu_de", ""),
            "thoi_gian_sua": corr.get("thoi_gian", "") if corr else "",
        })

    items.sort(key=lambda x: (x["da_sua"], x["uu_tien_thap"], -x["cam_xuc_do_tin_cay"]))
    n_da_sua = sum(1 for it in items if it["da_sua"])
    return {
        "tong": len(items),
        "chua_sua": len(items) - n_da_sua,
        "da_sua": n_da_sua,
        "nguong_tin_cay": lc,
        "nguong_tieu_cuc": sn,
        "danh_sach": items[:limit],
    }
