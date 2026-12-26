"""
F1 – Quản lý tác vụ phân tích nền, lưu trữ đĩa (CSV + JSON), lọc đa chiều,
thống kê dashboard, xếp hạng theo ngưỡng MIN_N, xu hướng học kỳ và cảnh báo.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from app import preprocess as P
from app.predictor import LABELS
from app.services.config_store import get_runtime_config
from app.services.db import delete_analysis_record, upsert_analysis_record
from app.services.splitting import analyze_clauses_batch
from app.services.storage import get_results_dir

DEFAULT_RESULTS_DIR = get_results_dir()
DEFAULT_MAX_ANALYSES = int(os.environ.get("MAX_ANALYSES", 20))
DEFAULT_MIN_N = int(os.environ.get("MIN_N", 10))
DEFAULT_ALERT_NEG_PCT = float(os.environ.get("ALERT_NEG_PCT", 40.0))
DEFAULT_ALERT_DELTA_PP = float(os.environ.get("ALERT_DELTA_PP", 15.0))
DEFAULT_BATCH_SIZE = int(os.environ.get("BATCH_SIZE", 48))

_VALID_TEXT_RE = re.compile(r"[0-9A-Za-zÀ-ỹđĐ]")
_VI_ACCENT_RE = re.compile(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.IGNORECASE)
NEG_LABEL = LABELS["cam_xuc"][0]   # "Tiêu cực"
NEU_LABEL = LABELS["cam_xuc"][1]   # "Trung tính"
POS_LABEL = LABELS["cam_xuc"][2]   # "Tích cực"
LOW_CONF_LABEL = "Cần xem lại"


def is_unaccented_text(text: str) -> bool:
    """Trả về True nếu câu có từ 2 từ chữ cái trở lên nhưng hoàn toàn không có dấu tiếng Việt."""
    s = (text or "").strip()
    words = re.findall(r"[A-Za-zÀ-ỹđĐ]+", s)
    return len(words) >= 2 and not bool(_VI_ACCENT_RE.search(s))

ROW_COLUMNS = [
    "row_id",
    "y_kien",
    "sau_tien_xu_ly",
    "giang_vien",
    "hoc_phan",
    "khoa",
    "hoc_ky",
    "hop_le",
    "cam_xuc",
    "cam_xuc_do_tin_cay",
    "cam_xuc_tieu_cuc",
    "cam_xuc_trung_tinh",
    "cam_xuc_tich_cuc",
    "chu_de",
    "chu_de_do_tin_cay",
    "nhieu_y",
]


def _natural_sort_key(value: str) -> list[Any]:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", str(value or ""))]


def _round_pct(num: int, den: int) -> float:
    return round((num / den) * 100.0, 1) if den > 0 else 0.0


def build_units_df(
    rows_df: pd.DataFrame,
    clauses: list[dict],
    filters: dict[str, str] | None = None,
) -> pd.DataFrame:
    """
    Lọc dữ liệu hợp lệ theo bộ lọc (`khoa`, `hoc_ky`, `giang_vien`, `hoc_phan`, `chu_de`, `cam_xuc`)
    và chế độ đếm (`che_do`: `'cau'` mặc định hoặc `'y'`).
    Hàm thuần, không sửa `rows_df`.
    """
    f = filters or {}
    che_do = f.get("che_do") or "cau"
    if rows_df.empty:
        return rows_df.copy()

    valid = rows_df[rows_df["hop_le"].astype(str).str.lower().isin(("true", "1", "yes"))].copy()
    for col in ("khoa", "hoc_ky", "giang_vien", "hoc_phan"):
        val = (f.get(col) or "").strip()
        if val:
            valid = valid[valid[col].astype(str) == val]

    if che_do == "y" and not valid.empty:
        clauses_by_row: dict[int, list[dict]] = {}
        for cl in clauses:
            rid = int(cl["row_id"])
            clauses_by_row.setdefault(rid, []).append(cl)

        expanded: list[dict] = []
        for rec in valid.to_dict("records"):
            rid = int(rec["row_id"])
            is_multi = str(rec.get("nhieu_y", "")).lower() in ("true", "1", "yes")
            if is_multi and rid in clauses_by_row:
                for cl in clauses_by_row[rid]:
                    expanded.append({
                        "row_id": rid,
                        "y_kien": cl["van_ban"],
                        "sau_tien_xu_ly": cl.get("sau_tien_xu_ly", ""),
                        "giang_vien": rec.get("giang_vien", ""),
                        "hoc_phan": rec.get("hoc_phan", ""),
                        "khoa": rec.get("khoa", ""),
                        "hoc_ky": rec.get("hoc_ky", ""),
                        "hop_le": True,
                        "cam_xuc": cl["cam_xuc"],
                        "cam_xuc_do_tin_cay": float(cl.get("cam_xuc_do_tin_cay", rec.get("cam_xuc_do_tin_cay", 0.0))),
                        "cam_xuc_tieu_cuc": float(cl.get("cam_xuc_tieu_cuc", rec.get("cam_xuc_tieu_cuc", 0.0))),
                        "cam_xuc_trung_tinh": float(cl.get("cam_xuc_trung_tinh", rec.get("cam_xuc_trung_tinh", 0.0))),
                        "cam_xuc_tich_cuc": float(cl.get("cam_xuc_tich_cuc", rec.get("cam_xuc_tich_cuc", 0.0))),
                        "chu_de": cl["chu_de"],
                        "chu_de_do_tin_cay": float(cl.get("chu_de_do_tin_cay", rec.get("chu_de_do_tin_cay", 0.0))),
                        "nhieu_y": True,
                    })
            else:
                expanded.append(rec)
        units = pd.DataFrame(expanded) if expanded else valid.iloc[0:0].copy()
    else:
        units = valid

    for col in ("chu_de", "cam_xuc"):
        val = (f.get(col) or "").strip()
        if val and not units.empty:
            units = units[units[col].astype(str) == val]

    return units


def compute_rankings(units: pd.DataFrame, col: str, min_n: int) -> list[dict]:
    """Tính bảng xếp hạng cho một chiều (`giang_vien` hoặc `hoc_phan`) với ngưỡng `min_n`."""
    if units.empty or col not in units.columns:
        return []
    sub = units[units[col].astype(str).str.strip() != ""]
    if sub.empty:
        return []

    rows: list[dict] = []
    for name, grp in sub.groupby(col, sort=False):
        n = int(len(grp))
        n_pos = int((grp["cam_xuc"] == POS_LABEL).sum())
        n_neg = int((grp["cam_xuc"] == NEG_LABEL).sum())
        n_neu = int((grp["cam_xuc"] == NEU_LABEL).sum())
        du = n >= min_n
        rows.append({
            "ten": str(name),
            "so_y_kien": n,
            "so_tich_cuc": n_pos,
            "so_trung_tinh": n_neu,
            "so_tieu_cuc": n_neg,
            "ti_le_tich_cuc": _round_pct(n_pos, n) if du else None,
            "ti_le_tieu_cuc": _round_pct(n_neg, n) if du else None,
            "ti_le_tich_cuc_thuc": _round_pct(n_pos, n),
            "ti_le_tieu_cuc_thuc": _round_pct(n_neg, n),
            "du_du_lieu": du,
            "ghi_chu": "" if du else f"Chưa đủ dữ liệu (< {min_n} ý kiến)",
        })

    rows.sort(key=lambda r: (not r["du_du_lieu"], -(r["ti_le_tieu_cuc_thuc"]), -r["so_y_kien"], r["ten"]))
    return rows


def compute_semester_trend(units: pd.DataFrame) -> list[dict]:
    """Tính tỉ lệ tiêu cực theo học kỳ (tổng và theo từng chủ đề)."""
    if units.empty or "hoc_ky" not in units.columns:
        return []
    sub = units[units["hoc_ky"].astype(str).str.strip() != ""]
    if sub.empty:
        return []

    semesters = sorted(sub["hoc_ky"].astype(str).unique().tolist(), key=_natural_sort_key)
    trend: list[dict] = []
    for sem in semesters:
        g = sub[sub["hoc_ky"].astype(str) == sem]
        n = int(len(g))
        n_neg = int((g["cam_xuc"] == NEG_LABEL).sum())
        by_topic: dict[str, float | None] = {}
        for cd in LABELS["chu_de"]:
            gt = g[g["chu_de"] == cd]
            if len(gt) > 0:
                by_topic[cd] = _round_pct(int((gt["cam_xuc"] == NEG_LABEL).sum()), int(len(gt)))
            else:
                by_topic[cd] = None
        trend.append({
            "hoc_ky": sem,
            "so_y_kien": n,
            "so_tieu_cuc": n_neg,
            "ti_le_tieu_cuc": _round_pct(n_neg, n),
            "theo_chu_de": by_topic,
        })
    return trend


def compute_alerts(
    units: pd.DataFrame,
    min_n: int,
    alert_neg_pct: float,
    alert_delta_pp: float,
) -> list[dict]:
    """
    Phát hiện cảnh báo cho giảng viên và học phần:
    - Tỉ lệ tiêu cực >= `alert_neg_pct` (khi số ý kiến >= `min_n`)
    - Tăng >= `alert_delta_pp` điểm phần trăm so với học kỳ trước (mỗi học kỳ >= `min_n`)
    """
    alerts: list[dict] = []
    if units.empty:
        return alerts

    has_sem = "hoc_ky" in units.columns and units["hoc_ky"].astype(str).str.strip().ne("").any()
    semesters = (
        sorted(units[units["hoc_ky"].astype(str).str.strip() != ""]["hoc_ky"].astype(str).unique().tolist(),
               key=_natural_sort_key)
        if has_sem else []
    )

    for col, label in (("giang_vien", "Giảng viên"), ("hoc_phan", "Học phần")):
        if col not in units.columns:
            continue
        sub = units[units[col].astype(str).str.strip() != ""]
        if sub.empty:
            continue

        for name, grp in sub.groupby(col, sort=False):
            n = int(len(grp))
            if n >= min_n:
                n_neg = int((grp["cam_xuc"] == NEG_LABEL).sum())
                neg_pct = _round_pct(n_neg, n)
                if neg_pct >= alert_neg_pct:
                    alerts.append({
                        "loai_doi_tuong": label,
                        "ten": str(name),
                        "loai_canh_bao": "tieu_cuc_cao",
                        "ly_do": f"Tỉ lệ tiêu cực đạt {neg_pct:.1f}% (≥ {alert_neg_pct:.0f}%)",
                        "ti_le_tieu_cuc": neg_pct,
                        "so_y_kien": n,
                        "so_tieu_cuc": n_neg,
                    })

            # Kiểm tra tăng đột biến giữa hai học kỳ gần nhất có đủ dữ liệu
            if len(semesters) >= 2:
                sem_stats = []
                for sem in semesters:
                    gs = grp[grp["hoc_ky"].astype(str) == sem]
                    ns = int(len(gs))
                    if ns >= min_n:
                        nn = int((gs["cam_xuc"] == NEG_LABEL).sum())
                        sem_stats.append((sem, ns, nn, _round_pct(nn, ns)))
                if len(sem_stats) >= 2:
                    prev_sem, prev_n, _, prev_pct = sem_stats[-2]
                    curr_sem, curr_n, curr_neg, curr_pct = sem_stats[-1]
                    delta = round(curr_pct - prev_pct, 1)
                    if delta >= alert_delta_pp:
                        alerts.append({
                            "loai_doi_tuong": label,
                            "ten": str(name),
                            "loai_canh_bao": "tang_dot_bien",
                            "ly_do": (
                                f"Tỉ lệ tiêu cực tăng +{delta:.1f} điểm % "
                                f"từ {prev_sem} ({prev_pct:.1f}%, {prev_n} ý kiến) "
                                f"lên {curr_sem} ({curr_pct:.1f}%, {curr_n} ý kiến)"
                            ),
                            "ti_le_tieu_cuc": curr_pct,
                            "muc_tang_diem_pt": delta,
                            "ky_truoc": prev_sem,
                            "ky_sau": curr_sem,
                            "so_y_kien": curr_n,
                            "so_tieu_cuc": curr_neg,
                        })

    alerts.sort(key=lambda a: (0 if a["loai_canh_bao"] == "tang_dot_bien" else 1, -a["ti_le_tieu_cuc"], -a["so_y_kien"]))
    return alerts


def _fmt_vi_int(n: int) -> str:
    return f"{int(n):,}".replace(",", ".")


def _fmt_vi_pct(val: float) -> str:
    return f"{float(val):.1f}%".replace(".", ",")


def build_auto_summary(
    units: pd.DataFrame,
    tong_quan: dict,
    theo_chu_de: dict,
    canh_bao: list[dict],
) -> str:
    """Sinh câu tóm tắt tự động theo mẫu từ số liệu (không dùng LLM), cập nhật theo bộ lọc."""
    total = int(tong_quan.get("so_y_kien", 0))
    if total == 0:
        return "Chưa có phản hồi nào phù hợp với bộ lọc hiện tại."

    from app.services.issues import mine_issues_and_strengths

    unit_lbl = "ý (sau tách câu)" if tong_quan.get("che_do") == "y" else "phản hồi"
    neg_cnt = int((tong_quan.get("cam_xuc_dem") or {}).get(NEG_LABEL, 0))
    neg_pct = float((tong_quan.get("cam_xuc_ti_le") or {}).get(NEG_LABEL, 0.0))

    parts = [
        f"Trong phạm vi hiện tại có {_fmt_vi_int(total)} {unit_lbl}, tỉ lệ tiêu cực là {_fmt_vi_pct(neg_pct)} ({_fmt_vi_int(neg_cnt)} ý kiến)."
    ]

    # Chủ đề có nhiều phản hồi tiêu cực nhất + 2-3 cụm từ nổi bật từ F2
    topic_negs = [(cd, int((theo_chu_de.get(cd) or {}).get(NEG_LABEL, 0))) for cd in LABELS["chu_de"]]
    top_topic, top_neg = max(topic_negs, key=lambda x: x[1])
    if top_neg > 0:
        phrases: list[str] = []
        if not units.empty and "sau_tien_xu_ly" in units.columns:
            mined = mine_issues_and_strengths(units, min_count=3, top_k=3)
            items = (mined.get("van_de_noi_bat") or {}).get(top_topic) or []
            if not items:
                mined = mine_issues_and_strengths(units, min_count=2, top_k=3)
                items = (mined.get("van_de_noi_bat") or {}).get(top_topic) or []
            phrases = [f"“{it['hien_thi']}”" for it in items[:3]]
        if phrases:
            parts.append(
                f"Chủ đề có nhiều phản hồi tiêu cực nhất là {top_topic} ({_fmt_vi_int(top_neg)} ý kiến), nổi bật với các cụm từ: {', '.join(phrases)}."
            )
        else:
            parts.append(
                f"Chủ đề có nhiều phản hồi tiêu cực nhất là {top_topic} ({_fmt_vi_int(top_neg)} ý kiến)."
            )

    # Cảnh báo tăng đột biến mạnh nhất nếu có
    spikes = [a for a in (canh_bao or []) if a.get("loai_canh_bao") == "tang_dot_bien"]
    if spikes:
        spikes.sort(key=lambda a: (-float(a.get("muc_tang_diem_pt", 0.0)), -int(a.get("so_y_kien", 0))))
        top_spike = spikes[0]
        delta_str = f"{float(top_spike.get('muc_tang_diem_pt', 0.0)):.1f}".replace(".", ",")
        parts.append(
            f"Cảnh báo tăng đột biến mạnh nhất: {top_spike['loai_doi_tuong']} {top_spike['ten']} "
            f"tăng +{delta_str} điểm % tiêu cực (từ {top_spike.get('ky_truoc', '')} lên {top_spike.get('ky_sau', '')}, "
            f"căn cứ {_fmt_vi_int(top_spike.get('so_y_kien', 0))} ý kiến)."
        )

    return " ".join(parts)


def compute_dashboard(
    rows_df: pd.DataFrame,
    clauses: list[dict],
    meta: dict,
    filters: dict[str, str] | None = None,
    min_n: int | None = None,
    alert_neg_pct: float | None = None,
    alert_delta_pp: float | None = None,
) -> dict:
    """Tính toàn bộ số liệu dashboard cho một lần phân tích theo bộ lọc."""
    cfg = get_runtime_config()
    min_n_val = int(cfg["min_n"]) if min_n is None else min_n
    neg_thr = float(cfg["alert_neg_pct"]) if alert_neg_pct is None else alert_neg_pct
    delta_thr = float(cfg["alert_delta_pp"]) if alert_delta_pp is None else alert_delta_pp
    f = filters or {}
    che_do = f.get("che_do") or "cau"

    units = build_units_df(rows_df, clauses, filters=f)
    total_units = int(len(units))

    cx_counts = {cx: int((units["cam_xuc"] == cx).sum()) if total_units else 0 for cx in LABELS["cam_xuc"]}
    cx_pcts = {cx: _round_pct(cx_counts[cx], total_units) for cx in LABELS["cam_xuc"]}

    if total_units:
        ct = pd.crosstab(units["chu_de"], units["cam_xuc"]).reindex(
            index=LABELS["chu_de"], columns=LABELS["cam_xuc"], fill_value=0
        )
    else:
        ct = pd.DataFrame(0, index=LABELS["chu_de"], columns=LABELS["cam_xuc"])
    theo_chu_de = {
        cd: {cx: int(ct.loc[cd, cx]) for cx in LABELS["cam_xuc"]}
        for cd in LABELS["chu_de"]
    }

    valid_base = rows_df[rows_df["hop_le"].astype(str).str.lower().isin(("true", "1", "yes"))]
    so_cau_nhieu_y = int(valid_base["nhieu_y"].astype(str).str.lower().isin(("true", "1", "yes")).sum()) if not valid_base.empty else 0

    low_conf_thr = float(cfg["review_low_conf"])
    if total_units:
        cx_c = pd.to_numeric(units["cam_xuc_do_tin_cay"], errors="coerce").fillna(0.0)
        cd_c = pd.to_numeric(units["chu_de_do_tin_cay"], errors="coerce").fillna(0.0)
        so_can_xem_lai = int(((cx_c < low_conf_thr) | (cd_c < low_conf_thr)).sum())
        so_khong_dau = int(units["y_kien"].astype(str).map(is_unaccented_text).sum())
    else:
        so_can_xem_lai = 0
        so_khong_dau = 0

    tong_quan = {
        "so_dong": int(meta.get("so_dong", len(rows_df))),
        "so_dong_hop_le": int(meta.get("so_dong_hop_le", len(valid_base))),
        "so_dong_bo_qua": int(meta.get("so_dong_bo_qua", len(rows_df) - len(valid_base))),
        "so_y_kien": total_units,
        "so_cau_nhieu_y": so_cau_nhieu_y,
        "so_can_xem_lai": so_can_xem_lai,
        "so_khong_dau": so_khong_dau,
        "che_do": che_do,
        "cam_xuc_dem": cx_counts,
        "cam_xuc_ti_le": cx_pcts,
    }
    canh_bao = compute_alerts(units, min_n_val, neg_thr, delta_thr)

    return {
        "id": meta["id"],
        "ten_tep": meta.get("ten_tep", ""),
        "thoi_gian_tao": meta.get("thoi_gian_tao", ""),
        "thoi_gian_giay": meta.get("thoi_gian_giay", 0.0),
        "mo_hinh": meta.get("mo_hinh", {}),
        "la_du_lieu_demo": bool(meta.get("la_du_lieu_demo", False)),
        "cot_anh_xa": meta.get("cot_anh_xa", {}),
        "bo_loc_ap_dung": {k: v for k, v in f.items() if v},
        "bo_loc_tuy_chon": meta.get("bo_loc_tuy_chon", {}),
        "nhan_chuan": LABELS,
        "nguong": {
            "min_n": min_n_val,
            "ti_le_tieu_cuc_canh_bao": neg_thr,
            "muc_tang_diem_pt_canh_bao": delta_thr,
            "nguong_tin_cay": low_conf_thr,
        },
        "tong_quan": tong_quan,
        "tom_tat_tu_dong": build_auto_summary(units, tong_quan, theo_chu_de, canh_bao),
        "theo_chu_de": theo_chu_de,
        "xep_hang_giang_vien": compute_rankings(units, "giang_vien", min_n_val),
        "xep_hang_hoc_phan": compute_rankings(units, "hoc_phan", min_n_val),
        "xu_huong_hoc_ky": compute_semester_trend(units),
        "canh_bao": canh_bao,
    }


def compare_analyses(
    meta1: dict,
    rows1: pd.DataFrame,
    meta2: dict,
    rows2: pd.DataFrame,
    min_count: int = 3,
) -> dict:
    """So sánh 2 phiên phân tích: tỉ lệ cảm xúc theo chủ đề cạnh nhau và cụm vấn đề mới xuất hiện ở phiên sau."""
    from app.services.issues import mine_issues_and_strengths

    v1 = rows1[rows1["hop_le"].astype(str).str.lower().isin(("true", "1", "yes"))] if not rows1.empty else rows1
    v2 = rows2[rows2["hop_le"].astype(str).str.lower().isin(("true", "1", "yes"))] if not rows2.empty else rows2

    def _rates(df_sub: pd.DataFrame) -> tuple[int, dict[str, float]]:
        n = int(len(df_sub))
        return n, {cx: _round_pct(int((df_sub["cam_xuc"] == cx).sum()) if n else 0, n) for cx in LABELS["cam_xuc"]}

    bang_so_sanh: list[dict] = []
    for cd in LABELS["chu_de"]:
        sub1 = v1[v1["chu_de"] == cd] if not v1.empty else v1
        sub2 = v2[v2["chu_de"] == cd] if not v2.empty else v2
        n1, r1 = _rates(sub1)
        n2, r2 = _rates(sub2)
        bang_so_sanh.append({
            "chu_de": cd,
            "so_y_kien_1": n1,
            "ti_le_1": r1,
            "so_y_kien_2": n2,
            "ti_le_2": r2,
            "chenh_lech_tieu_cuc": round(r2[NEG_LABEL] - r1[NEG_LABEL], 1),
            "chenh_lech_tich_cuc": round(r2[POS_LABEL] - r1[POS_LABEL], 1),
        })

    n1_all, r1_all = _rates(v1)
    n2_all, r2_all = _rates(v2)
    tong_cong = {
        "chu_de": "Tổng cộng",
        "so_y_kien_1": n1_all,
        "ti_le_1": r1_all,
        "so_y_kien_2": n2_all,
        "ti_le_2": r2_all,
        "chenh_lech_tieu_cuc": round(r2_all[NEG_LABEL] - r1_all[NEG_LABEL], 1),
        "chenh_lech_tich_cuc": round(r2_all[POS_LABEL] - r1_all[POS_LABEL], 1),
    }

    iss1 = mine_issues_and_strengths(v1, min_count=min_count, top_k=10) if not v1.empty else {"van_de_noi_bat": {}}
    iss2 = mine_issues_and_strengths(v2, min_count=min_count, top_k=10) if not v2.empty else {"van_de_noi_bat": {}}

    van_de_moi: list[dict] = []
    for cd in LABELS["chu_de"]:
        old_terms = {it["cum_tu"] for it in (iss1.get("van_de_noi_bat") or {}).get(cd, [])}
        for it in (iss2.get("van_de_noi_bat") or {}).get(cd, []):
            if it["cum_tu"] not in old_terms:
                van_de_moi.append({
                    "chu_de": cd,
                    "cum_tu": it["cum_tu"],
                    "hien_thi": it["hien_thi"],
                    "so_luot_nhac": it["so_luot_nhac"],
                    "ti_le_phan_tram": it["ti_le_phan_tram"],
                    "cau_tieu_bieu": (it.get("cau_tieu_bieu") or [])[:1],
                })
    van_de_moi.sort(key=lambda x: (-x["so_luot_nhac"], -x["ti_le_phan_tram"], x["hien_thi"]))

    return {
        "phien_1": {
            "id": meta1["id"],
            "ten_tep": meta1.get("ten_tep", ""),
            "thoi_gian_tao": meta1.get("thoi_gian_tao", ""),
            "so_y_kien": n1_all,
        },
        "phien_2": {
            "id": meta2["id"],
            "ten_tep": meta2.get("ten_tep", ""),
            "thoi_gian_tao": meta2.get("thoi_gian_tao", ""),
            "so_y_kien": n2_all,
        },
        "nhan_chuan": LABELS,
        "tong_cong": tong_cong,
        "theo_chu_de": bang_so_sanh,
        "van_de_moi_xuat_hien": van_de_moi,
    }


class AnalysisStore:
    """
    Quản lý tác vụ nền (1 luồng riêng) và lưu trữ kết quả phân tích (bộ nhớ + đĩa CSV/JSON).
    """

    def __init__(
        self,
        results_dir: Path | str | None = None,
        max_analyses: int | None = None,
        batch_size: int | None = None,
    ):
        self.results_dir = Path(results_dir) if results_dir is not None else get_results_dir()
        self.max_analyses = max_analyses if max_analyses is not None else int(os.environ.get("MAX_ANALYSES", DEFAULT_MAX_ANALYSES))
        self.batch_size = batch_size if batch_size is not None else int(os.environ.get("BATCH_SIZE", DEFAULT_BATCH_SIZE))
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="analysis-worker")
        self._jobs: OrderedDict[str, dict] = OrderedDict()
        self._cache: OrderedDict[str, tuple[pd.DataFrame, list[dict]]] = OrderedDict()
        self._load_existing_from_disk()

    def _load_existing_from_disk(self) -> None:
        if not self.results_dir.exists():
            return
        metas: list[dict] = []
        for sub in self.results_dir.iterdir():
            meta_file = sub / "meta.json"
            if sub.is_dir() and meta_file.exists():
                try:
                    m = json.loads(meta_file.read_text(encoding="utf-8"))
                    if m.get("id") and (sub / "rows.csv").exists():
                        metas.append(m)
                except Exception:
                    continue
        metas.sort(key=lambda m: m.get("thoi_gian_tao", ""))
        for m in metas[-self.max_analyses :]:
            self._jobs[m["id"]] = m

    def _enforce_limit_locked(self) -> None:
        while len(self._jobs) > self.max_analyses:
            old_id, _ = self._jobs.popitem(last=False)
            self._cache.pop(old_id, None)
            old_dir = self.results_dir / old_id
            if old_dir.exists():
                shutil.rmtree(old_dir, ignore_errors=True)

    def _queue_snapshot_locked(self) -> list[dict]:
        """Trả danh sách các tác vụ đang chạy hoặc đang chờ theo đúng thứ tự xử lý."""
        active = [
            m for m in self._jobs.values()
            if m.get("trang_thai") in ("dang_xu_ly", "dang_cho")
        ]
        # Đưa tác vụ đang xử lý lên đầu, giữ nguyên thứ tự FIFO cho các tác vụ đang chờ
        active.sort(key=lambda m: (0 if m.get("trang_thai") == "dang_xu_ly" else 1, m.get("thoi_gian_tao", "")))
        snap = []
        waiting_pos = 0
        now = time.time()
        for m in active:
            st = m.get("trang_thai")
            if st == "dang_xu_ly":
                pos = 0
                started = m.get("_started_ts")
                elapsed = round(max(0.0, now - started), 1) if started else 0.0
            else:
                waiting_pos += 1
                pos = waiting_pos
                elapsed = 0.0
            snap.append({
                "id": m["id"],
                "ten_tep": m.get("ten_tep", ""),
                "trang_thai": st,
                "tien_do": m.get("tien_do", 0.0),
                "so_dong": m.get("so_dong", 0),
                "so_dong_hop_le": m.get("so_dong_hop_le", 0),
                "so_dong_da_xu_ly": m.get("so_dong_da_xu_ly", 0),
                "vi_tri_hang_doi": pos,
                "da_chay_giay": elapsed,
                "la_du_lieu_demo": bool(m.get("la_du_lieu_demo", False)),
            })
        return snap

    def get_queue(self, owner_email: str | None = None, include_all: bool = True) -> list[dict]:
        with self._lock:
            q = self._queue_snapshot_locked()
            if include_all:
                return q
            want = (owner_email or "").strip().lower()
            return [
                item for item in q
                if str(self._jobs.get(item["id"], {}).get("owner_email") or "").strip().lower() == want
            ]

    def apply_runtime_config(self, cfg: dict) -> None:
        with self._lock:
            if "max_analyses" in cfg:
                self.max_analyses = int(cfg["max_analyses"])
            if "batch_size" in cfg:
                self.batch_size = int(cfg["batch_size"])
            self._enforce_limit_locked()

    def delete_analysis(self, aid: str) -> tuple[bool, str]:
        with self._lock:
            m = self._jobs.get(aid)
            if not m:
                return False, "Không tìm thấy phiên phân tích."
            if m.get("trang_thai") in ("dang_xu_ly", "dang_cho"):
                return False, "Không thể xóa phiên đang xử lý hoặc đang chờ trong hàng đợi."
            self._jobs.pop(aid, None)
            self._cache.pop(aid, None)
        folder = self.results_dir / aid
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)
        try:
            delete_analysis_record(aid)
        except Exception:
            pass
        return True, "Đã xóa phiên phân tích."

    def clear_completed_analyses(self) -> int:
        to_remove: list[str] = []
        with self._lock:
            for aid, m in list(self._jobs.items()):
                if m.get("trang_thai") not in ("dang_xu_ly", "dang_cho"):
                    to_remove.append(aid)
                    self._jobs.pop(aid, None)
                    self._cache.pop(aid, None)
        for aid in to_remove:
            folder = self.results_dir / aid
            if folder.exists():
                shutil.rmtree(folder, ignore_errors=True)
            try:
                delete_analysis_record(aid)
            except Exception:
                pass
        return len(to_remove)

    def list_analyses(self, owner_email: str | None = None, include_all: bool = False) -> list[dict]:
        with self._lock:
            queue = self._queue_snapshot_locked()
            pos_by_id = {q["id"]: q["vi_tri_hang_doi"] for q in queue}
            items = list(self._jobs.values())
        items.reverse()
        if not include_all:
            want = (owner_email or "").strip().lower()
            items = [m for m in items if str(m.get("owner_email") or "").strip().lower() == want]
        return [
            {
                "id": m["id"],
                "owner_email": str(m.get("owner_email") or ""),
                "ten_tep": m.get("ten_tep", ""),
                "trang_thai": m.get("trang_thai", "hoan_thanh"),
                "tien_do": m.get("tien_do", 100.0),
                "so_dong": m.get("so_dong", 0),
                "so_dong_hop_le": m.get("so_dong_hop_le", 0),
                "so_dong_da_xu_ly": m.get("so_dong_da_xu_ly", 0),
                "so_dong_bo_qua": m.get("so_dong_bo_qua", 0),
                "vi_tri_hang_doi": pos_by_id.get(m["id"], 0),
                "thoi_gian_tao": m.get("thoi_gian_tao", ""),
                "thoi_gian_giay": m.get("thoi_gian_giay", 0.0),
                "la_du_lieu_demo": bool(m.get("la_du_lieu_demo", False)),
                "source_form_id": str(m.get("source_form_id") or ""),
            }
            for m in items
        ]

    def get_status(self, aid: str) -> dict | None:
        with self._lock:
            m = self._jobs.get(aid)
            if not m:
                return None
            out = dict(m)
            queue = self._queue_snapshot_locked()
        pos_map = {q["id"]: q for q in queue}
        qinfo = pos_map.get(aid)
        out["vi_tri_hang_doi"] = qinfo["vi_tri_hang_doi"] if qinfo else 0
        out["da_chay_giay"] = qinfo["da_chay_giay"] if qinfo else out.get("thoi_gian_giay", 0.0)
        out["hang_doi"] = queue
        out.pop("_started_ts", None)
        return out

    def get_data(self, aid: str) -> tuple[dict, pd.DataFrame, list[dict]] | None:
        with self._lock:
            meta = self._jobs.get(aid)
            if not meta:
                return None
            meta_copy = dict(meta)
            cached = self._cache.get(aid)
        if cached is not None:
            return meta_copy, cached[0], cached[1]
        if meta_copy.get("trang_thai") != "hoan_thanh":
            return meta_copy, pd.DataFrame(columns=ROW_COLUMNS), []

        folder = self.results_dir / aid
        rows_path = folder / "rows.csv"
        clauses_path = folder / "clauses.json"
        if not rows_path.exists():
            return None
        df = pd.read_csv(rows_path, encoding="utf-8", dtype=str, keep_default_na=False)
        for num_col in ("cam_xuc_do_tin_cay", "cam_xuc_tieu_cuc", "cam_xuc_trung_tinh", "cam_xuc_tich_cuc", "chu_de_do_tin_cay"):
            if num_col in df.columns:
                df[num_col] = pd.to_numeric(df[num_col], errors="coerce").fillna(0.0)
        if "row_id" in df.columns:
            df["row_id"] = pd.to_numeric(df["row_id"], errors="coerce").fillna(0).astype(int)
        clauses = json.loads(clauses_path.read_text(encoding="utf-8")) if clauses_path.exists() else []
        with self._lock:
            self._cache[aid] = (df, clauses)
            while len(self._cache) > self.max_analyses:
                self._cache.popitem(last=False)
        return meta_copy, df, clauses

    def get_gforms_stats(self, aid: str) -> dict | None:
        p = self.results_dir / aid / "gforms_stats.json"
        if not p.exists():
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None

    def start_job(
        self,
        df: pd.DataFrame,
        filename: str,
        column_map: dict[str, str],
        predictor,
        is_demo: bool = False,
        split_multi: bool = True,
        owner_email: str = "",
        source_form_id: str = "",
        gforms_context: dict | None = None,
    ) -> dict:
        aid = uuid.uuid4().hex[:12]
        y_col = column_map["y_kien"]
        texts = df[y_col].astype(str).str.strip().tolist()
        valid_mask = [bool(_VALID_TEXT_RE.search(t)) for t in texts]
        n_total = len(texts)
        n_valid = sum(valid_mask)
        n_skip = n_total - n_valid

        meta = {
            "id": aid,
            "owner_email": (owner_email or "").strip().lower(),
            "source_form_id": str(source_form_id or ""),
            "ten_tep": filename,
            "trang_thai": "dang_cho",
            "tien_do": 0.0,
            "so_dong": n_total,
            "so_dong_hop_le": n_valid,
            "so_dong_da_xu_ly": 0,
            "so_dong_bo_qua": n_skip,
            "loi": "",
            "thoi_gian_tao": datetime.now(timezone.utc).isoformat(),
            "thoi_gian_giay": 0.0,
            "la_du_lieu_demo": bool(is_demo),
            "mo_hinh": predictor.info(),
            "cot_anh_xa": dict(column_map),
            "bo_loc_tuy_chon": {},
        }
        with self._lock:
            self._jobs[aid] = meta
            self._enforce_limit_locked()
            queue = self._queue_snapshot_locked()
            pos = next((q["vi_tri_hang_doi"] for q in queue if q["id"] == aid), 0)

        self._executor.submit(
            self._run_job, aid, df.copy(), texts, valid_mask, column_map, predictor, split_multi, gforms_context
        )
        out = dict(meta)
        out["vi_tri_hang_doi"] = pos
        out["hang_doi"] = queue
        return out

    def _update_job(self, aid: str, **fields: Any) -> None:
        with self._lock:
            if aid in self._jobs:
                self._jobs[aid].update(fields)

    def _run_job(
        self,
        aid: str,
        df: pd.DataFrame,
        texts: list[str],
        valid_mask: list[bool],
        column_map: dict[str, str],
        predictor,
        split_multi: bool = True,
        gforms_context: dict | None = None,
    ) -> None:
        t0 = time.perf_counter()
        self._update_job(aid, trang_thai="dang_xu_ly", tien_do=0.0, _started_ts=time.time())
        try:
            n_total = len(texts)
            opt_vals: dict[str, list[str]] = {}
            for role in ("giang_vien", "hoc_phan", "khoa", "hoc_ky"):
                cname = column_map.get(role, "")
                if cname and cname in df.columns:
                    opt_vals[role] = df[cname].astype(str).str.strip().tolist()
                else:
                    opt_vals[role] = [""] * n_total

            records: list[dict] = []
            for i in range(n_total):
                records.append({
                    "row_id": i,
                    "y_kien": texts[i],
                    "sau_tien_xu_ly": "",
                    "giang_vien": opt_vals["giang_vien"][i],
                    "hoc_phan": opt_vals["hoc_phan"][i],
                    "khoa": opt_vals["khoa"][i],
                    "hoc_ky": opt_vals["hoc_ky"][i],
                    "hop_le": valid_mask[i],
                    "cam_xuc": "" if valid_mask[i] else "(dòng trống – bỏ qua)",
                    "cam_xuc_do_tin_cay": 0.0,
                    "cam_xuc_tieu_cuc": 0.0,
                    "cam_xuc_trung_tinh": 0.0,
                    "cam_xuc_tich_cuc": 0.0,
                    "chu_de": "",
                    "chu_de_do_tin_cay": 0.0,
                    "nhieu_y": False,
                })

            valid_indices = [i for i, ok in enumerate(valid_mask) if ok]
            n_valid = len(valid_indices)
            clauses_all: list[dict] = []
            processed = 0

            for start in range(0, n_valid, self.batch_size):
                batch_idx = valid_indices[start : start + self.batch_size]
                batch_texts = [texts[i] for i in batch_idx]
                batch_segs = [P.preprocess(t) for t in batch_texts]
                preds = predictor.predict_segmented(batch_texts, batch_segs, batch_size=self.batch_size)
                if split_multi:
                    splits = analyze_clauses_batch(
                        batch_texts,
                        lambda sents: predictor.predict(sents, batch_size=self.batch_size),
                    )
                else:
                    splits = [{"nhieu_y": False, "cac_y": []} for _ in batch_texts]

                for row_i, pred, sp in zip(batch_idx, preds, splits):
                    rec = records[row_i]
                    cx_prob = pred["cam_xuc_xac_suat"]
                    cd_prob = pred["chu_de_xac_suat"]
                    rec["sau_tien_xu_ly"] = pred["sau_tien_xu_ly"]
                    rec["cam_xuc"] = pred["cam_xuc"]
                    rec["cam_xuc_do_tin_cay"] = round(max(cx_prob.values()), 4)
                    rec["cam_xuc_tieu_cuc"] = round(cx_prob.get(NEG_LABEL, 0.0), 4)
                    rec["cam_xuc_trung_tinh"] = round(cx_prob.get(NEU_LABEL, 0.0), 4)
                    rec["cam_xuc_tich_cuc"] = round(cx_prob.get(POS_LABEL, 0.0), 4)
                    rec["chu_de"] = pred["chu_de"]
                    rec["chu_de_do_tin_cay"] = round(max(cd_prob.values()), 4)
                    rec["nhieu_y"] = bool(sp["nhieu_y"])
                    if sp["nhieu_y"]:
                        for cl in sp["cac_y"]:
                            c_cx = cl.get("cam_xuc_xac_suat", {})
                            c_cd = cl.get("chu_de_xac_suat", {})
                            clauses_all.append({
                                "row_id": row_i,
                                "van_ban": cl["van_ban"],
                                "sau_tien_xu_ly": cl.get("sau_tien_xu_ly", ""),
                                "cam_xuc": cl["cam_xuc"],
                                "cam_xuc_do_tin_cay": round(max(c_cx.values()), 4) if c_cx else 0.0,
                                "cam_xuc_tieu_cuc": round(c_cx.get(NEG_LABEL, 0.0), 4),
                                "cam_xuc_trung_tinh": round(c_cx.get(NEU_LABEL, 0.0), 4),
                                "cam_xuc_tich_cuc": round(c_cx.get(POS_LABEL, 0.0), 4),
                                "chu_de": cl["chu_de"],
                                "chu_de_do_tin_cay": round(max(c_cd.values()), 4) if c_cd else 0.0,
                            })

                processed += len(batch_idx)
                pct = round((processed / n_valid) * 100.0, 1) if n_valid else 100.0
                self._update_job(aid, so_dong_da_xu_ly=processed, tien_do=pct)

            out_df = pd.DataFrame(records, columns=ROW_COLUMNS)
            options = {}
            for role in ("khoa", "hoc_ky", "giang_vien", "hoc_phan"):
                vals = sorted(
                    {v for v in out_df[role].astype(str).tolist() if v.strip()},
                    key=_natural_sort_key,
                )
                options[role] = vals
            options["chu_de"] = list(LABELS["chu_de"])
            options["cam_xuc"] = list(LABELS["cam_xuc"])

            elapsed = round(time.perf_counter() - t0, 2)
            # Ghi đầy đủ CSV + JSON xuống đĩa TRƯỚC khi chuyển trạng thái sang "hoan_thanh"
            folder = self.results_dir / aid
            folder.mkdir(parents=True, exist_ok=True)
            out_df.to_csv(folder / "rows.csv", index=False, encoding="utf-8")
            (folder / "clauses.json").write_text(
                json.dumps(clauses_all, ensure_ascii=False), encoding="utf-8"
            )
            if gforms_context is not None:
                from app.services.gforms import compute_gforms_post_stats
                gf_stats = compute_gforms_post_stats(out_df, gforms_context)
                (folder / "gforms_stats.json").write_text(
                    json.dumps(gf_stats, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            with self._lock:
                meta_snap = dict(self._jobs[aid])
            meta_snap.pop("_started_ts", None)
            meta_snap.update(
                trang_thai="hoan_thanh",
                tien_do=100.0,
                so_dong_da_xu_ly=n_valid,
                thoi_gian_giay=elapsed,
                bo_loc_tuy_chon=options,
            )
            (folder / "meta.json").write_text(
                json.dumps(meta_snap, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            try:
                upsert_analysis_record(meta_snap)
            except Exception:
                pass
            with self._lock:
                self._cache[aid] = (out_df, clauses_all)
                if aid in self._jobs:
                    self._jobs[aid].update(meta_snap)
                self._enforce_limit_locked()
        except Exception as exc:
            self._update_job(
                aid,
                trang_thai="loi",
                loi=f"Lỗi khi xử lý tệp: {exc}",
                thoi_gian_giay=round(time.perf_counter() - t0, 2),
            )
