"""
Dịch vụ đồng bộ Google Forms (chỉ đọc qua Google Forms API v1 & Drive API v3):
- Trích form ID từ đường dẫn sửa form (`/forms/d/<id>/edit`).
- Ẩn danh dữ liệu: bỏ `respondentEmail`, che email/SĐT bằng regex, băm `responseId`.
- Tự đề xuất ánh xạ câu hỏi theo kiểu (`textQuestion`, `RADIO`/`DROP_DOWN`, `CHECKBOX`, `scaleQuestion`/lưới).
- Tính thống kê checkbox, phân bố thang đo, biểu đồ "Điểm hài lòng × Cảm xúc dự đoán" và tương quan Spearman.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from app.predictor import LABELS
from app.services.auth import decrypt_secret, encrypt_secret, refresh_google_access_token
from app.services.db import get_gforms_token, save_gforms_token
from app.services.io_files import normalize_col_name

NEG_LABEL, NEU_LABEL, POS_LABEL = LABELS["cam_xuc"]
SENTIMENT_ORDINAL = {NEG_LABEL: 0.0, NEU_LABEL: 1.0, POS_LABEL: 2.0}

_FORM_EDIT_RE = re.compile(r"docs\.google\.com/forms/d/([A-Za-z0-9_-]{10,128})(?:/|$|\?)", re.I)
_FORM_PUBLIC_RE = re.compile(r"docs\.google\.com/forms/d/e/([A-Za-z0-9_-]+)", re.I)
_RAW_ID_RE = re.compile(r"^[A-Za-z0-9_-]{15,128}$")

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.\-]*\d){8,10}(?!\d)")
_LEADING_NUM_RE = re.compile(r"^\s*(\d+(?:[.,]\d+)?)")

VALID_MAPPING_ROLES = (
    "van_ban",
    "khoa",
    "hoc_ky",
    "giang_vien",
    "hoc_phan",
    "checkbox_thong_ke",
    "thang_do",
    "bo_qua",
)

_FILTER_KEYWORDS = {
    "khoa": ("khoa", "bo_mon", "don_vi", "nganh", "faculty"),
    "hoc_ky": ("hoc_ky", "hocky", "ky_hoc", "nam_hoc", "semester", "hk"),
    "giang_vien": ("giang_vien", "giangvien", "giao_vien", "thay_co", "gv"),
    "hoc_phan": ("hoc_phan", "hocphan", "mon_hoc", "monhoc", "ten_mon", "hp"),
}


# ==================== TRÍCH FORM ID & ẨN DANH ====================

def extract_form_id(url_or_id: str) -> str:
    """Trích Google Form ID từ link sửa form (`/forms/d/<id>/edit`) hoặc mã ID thuần."""
    s = (url_or_id or "").strip()
    if not s:
        raise ValueError("Vui lòng nhập đường dẫn sửa Google Form hoặc mã Form ID.")
    if _FORM_PUBLIC_RE.search(s):
        raise ValueError(
            "Đường dẫn này là link điền form công khai (/forms/d/e/.../viewform), không đọc được câu trả lời. "
            "Vui lòng dán link sửa form dạng https://docs.google.com/forms/d/<id>/edit (bạn cần có quyền chỉnh sửa form)."
        )
    m = _FORM_EDIT_RE.search(s)
    if m:
        return m.group(1)
    if _RAW_ID_RE.match(s) and "/" not in s and " " not in s:
        return s
    raise ValueError(
        "Đường dẫn Google Form không hợp lệ. Vui lòng dán link sửa form dạng "
        "https://docs.google.com/forms/d/<form_id>/edit."
    )


def redact_pii(text: str) -> str:
    """Che email và số điện thoại xuất hiện trong câu trả lời bằng regex."""
    if not text:
        return ""
    out = _EMAIL_RE.sub("[email đã ẩn]", str(text))
    out = _PHONE_RE.sub("[SĐT đã ẩn]", out)
    return out.strip()


def hash_response_id(response_id: str, form_id: str = "") -> str:
    """Băm `responseId` bằng SHA-256 (không lưu mã gốc)."""
    raw = f"{form_id}:{response_id}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def sanitize_response(raw_resp: dict[str, Any], form_id: str) -> dict[str, Any]:
    """
    Làm sạch một bản ghi từ Google Forms `responses.list`:
    - Không lưu `respondentEmail`.
    - Băm `responseId`.
    - Che email/SĐT trong mọi câu trả lời văn bản.
    """
    rid = str(raw_resp.get("responseId") or "")
    submitted = str(raw_resp.get("lastSubmittedTime") or raw_resp.get("createTime") or "")
    clean_answers: dict[str, list[str]] = {}
    for qid, ans_obj in (raw_resp.get("answers") or {}).items():
        text_answers = (ans_obj.get("textAnswers") or {}).get("answers") or []
        vals = [redact_pii(str(a.get("value") or "")) for a in text_answers]
        vals = [v for v in vals if v]
        if vals:
            clean_answers[str(qid)] = vals
    return {
        "response_hash": hash_response_id(rid, form_id),
        "last_submitted_time": submitted,
        "answers": clean_answers,
    }


# ==================== GỌI GOOGLE API (DỄ MOCK TRONG TEST) ====================

def get_valid_access_token(email: str) -> tuple[str, str]:
    """Giải mã token từ DB và tự làm mới bằng `refresh_token` nếu sắp hết hạn."""
    tok_row = get_gforms_token(email)
    if not tok_row:
        raise ValueError("Tài khoản chưa kết nối Google Forms. Vui lòng bấm 'Kết nối Google Forms'.")
    scopes = tok_row.get("scopes") or ""
    access_tok = decrypt_secret(tok_row.get("access_token_enc") or "")
    expires_at = int(tok_row.get("expires_at") or 0)
    if access_tok and expires_at > int(time.time()) + 60:
        return access_tok, scopes

    refresh_tok = decrypt_secret(tok_row.get("refresh_token_enc") or "")
    refreshed = refresh_google_access_token(refresh_tok)
    new_access = refreshed["access_token"]
    new_exp = int(time.time()) + int(refreshed.get("expires_in") or 3600)
    new_scopes = refreshed.get("scope") or scopes
    save_gforms_token(
        email=email,
        refresh_token_enc=encrypt_secret(refresh_tok),
        access_token_enc=encrypt_secret(new_access),
        expires_at=new_exp,
        scopes=new_scopes,
    )
    return new_access, new_scopes


def _google_get_json(url: str, access_token: str, timeout: float = 20.0) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        code = e.code
        if code == 401:
            raise ValueError(
                "Phiên kết nối Google Forms đã hết hạn hoặc bị thu hồi. Vui lòng bấm 'Kết nối Google Forms' lại."
            ) from e
        if code == 403:
            raise ValueError(
                "Bạn không có quyền đọc biểu mẫu này (HTTP 403). Google Forms API chỉ cho phép đọc câu trả lời "
                "đối với biểu mẫu mà tài khoản của bạn có quyền chỉnh sửa."
            ) from e
        if code == 404:
            raise ValueError(
                "Không tìm thấy Google Form này (HTTP 404). Hãy kiểm tra lại link sửa form hoặc quyền truy cập."
            ) from e
        raise ValueError(f"Google API trả về lỗi HTTP {code}.") from e
    except Exception as e:
        raise ValueError(f"Không kết nối được tới Google API: {e}") from e


def list_drive_forms(access_token: str, page_size: int = 30) -> list[dict[str, Any]]:
    """Liệt kê các Google Form của tài khoản qua Drive API (`drive.metadata.readonly`)."""
    qs = urllib.parse.urlencode({
        "q": "mimeType='application/vnd.google-apps.form' and trashed=false",
        "fields": "files(id,name,modifiedTime,webViewLink)",
        "orderBy": "modifiedTime desc",
        "pageSize": str(page_size),
    })
    data = _google_get_json(f"https://www.googleapis.com/drive/v3/files?{qs}", access_token)
    files = data.get("files") or []
    return [
        {
            "form_id": f.get("id", ""),
            "title": f.get("name", "(Không có tiêu đề)"),
            "modified_time": f.get("modifiedTime", ""),
            "edit_url": f.get("webViewLink") or f"https://docs.google.com/forms/d/{f.get('id', '')}/edit",
        }
        for f in files
        if f.get("id")
    ]


def fetch_google_form(form_id: str, access_token: str) -> dict[str, Any]:
    """Gọi `forms.get` lấy cấu trúc câu hỏi của biểu mẫu."""
    url = f"https://forms.googleapis.com/v1/forms/{urllib.parse.quote(form_id)}"
    return _google_get_json(url, access_token)


def fetch_google_form_responses(
    form_id: str,
    access_token: str,
    after_time: str = "",
    max_pages: int = 20,
) -> list[dict[str, Any]]:
    """Gọi `responses.list` (hỗ trợ lọc tăng dần theo `lastSubmittedTime` và phân trang)."""
    all_resps: list[dict[str, Any]] = []
    page_token = ""
    for _ in range(max_pages):
        params: dict[str, str] = {"pageSize": "500"}
        if after_time:
            params["filter"] = f"timestamp > {after_time}"
        if page_token:
            params["pageToken"] = page_token
        qs = urllib.parse.urlencode(params)
        url = f"https://forms.googleapis.com/v1/forms/{urllib.parse.quote(form_id)}/responses?{qs}"
        data = _google_get_json(url, access_token)
        all_resps.extend(data.get("responses") or [])
        page_token = str(data.get("nextPageToken") or "")
        if not page_token:
            break
    return all_resps


# ==================== PHÂN TÍCH CẤU TRÚC & ĐỀ XUẤT ÁNH XẠ ====================

def _guess_filter_role(title: str) -> str:
    norm = normalize_col_name(title)
    for role, kws in _FILTER_KEYWORDS.items():
        if any(kw in norm for kw in kws):
            return role
    return "bo_qua"


def _parse_numeric_value(val: str) -> float | None:
    m = _LEADING_NUM_RE.match(str(val or ""))
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", "."))
    except ValueError:
        return None


def parse_form_schema(form_json: dict[str, Any]) -> dict[str, Any]:
    """
    Chuyển JSON của `forms.get` thành danh sách câu hỏi chuẩn hóa kèm vai trò gợi ý:
    - textQuestion → `van_ban`
    - choiceQuestion RADIO / DROP_DOWN → `khoa`/`hoc_ky`/`giang_vien`/`hoc_phan` hoặc `bo_qua`
    - choiceQuestion CHECKBOX → `checkbox_thong_ke`
    - scaleQuestion / lưới đánh giá số → `thang_do`
    """
    info = form_json.get("info") or {}
    form_id = str(form_json.get("formId") or "")
    title = str(info.get("title") or info.get("documentTitle") or "Google Form")
    description = str(info.get("description") or "")

    questions: list[dict[str, Any]] = []
    used_filter_roles: set[str] = set()

    for item in form_json.get("items") or []:
        item_title = str(item.get("title") or "").strip()

        # 1. Câu hỏi đơn
        q_item = item.get("questionItem")
        if q_item and q_item.get("question"):
            q = q_item["question"]
            qid = str(q.get("questionId") or "")
            if not qid:
                continue

            if "textQuestion" in q:
                is_para = bool((q.get("textQuestion") or {}).get("paragraph"))
                questions.append({
                    "question_id": qid,
                    "title": item_title or f"Câu hỏi văn bản ({qid})",
                    "loai": "text_paragraph" if is_para else "text_short",
                    "loai_hien_thi": "Đoạn văn" if is_para else "Trả lời ngắn",
                    "vai_tro_goi_y": "van_ban",
                    "options": [],
                    "has_other": False,
                })
            elif "choiceQuestion" in q:
                cq = q.get("choiceQuestion") or {}
                ctype = str(cq.get("type") or "RADIO").upper()
                raw_opts = cq.get("options") or []
                opts = [str(o.get("value") or "").strip() for o in raw_opts if not o.get("isOther") and o.get("value")]
                has_other = any(bool(o.get("isOther")) for o in raw_opts)
                if ctype == "CHECKBOX":
                    questions.append({
                        "question_id": qid,
                        "title": item_title or f"Hộp kiểm ({qid})",
                        "loai": "choice_checkbox",
                        "loai_hien_thi": "Hộp kiểm (nhiều chọn)",
                        "vai_tro_goi_y": "checkbox_thong_ke",
                        "options": opts,
                        "has_other": has_other,
                    })
                else:
                    guessed = _guess_filter_role(item_title)
                    if guessed in used_filter_roles:
                        guessed = "bo_qua"
                    elif guessed != "bo_qua":
                        used_filter_roles.add(guessed)
                    questions.append({
                        "question_id": qid,
                        "title": item_title or f"Chọn một ({qid})",
                        "loai": "choice_single",
                        "loai_hien_thi": "Danh sách thả xuống" if ctype == "DROP_DOWN" else "Trắc nghiệm (1 chọn)",
                        "vai_tro_goi_y": guessed,
                        "options": opts,
                        "has_other": has_other,
                    })
            elif "scaleQuestion" in q:
                sq = q.get("scaleQuestion") or {}
                questions.append({
                    "question_id": qid,
                    "title": item_title or f"Thang đo ({qid})",
                    "loai": "scale",
                    "loai_hien_thi": f"Thang đo ({sq.get('low', 1)}–{sq.get('high', 5)})",
                    "vai_tro_goi_y": "thang_do",
                    "low": int(sq.get("low", 1)),
                    "high": int(sq.get("high", 5)),
                    "low_label": str(sq.get("lowLabel") or ""),
                    "high_label": str(sq.get("highLabel") or ""),
                    "options": [],
                    "has_other": False,
                })
            continue

        # 2. Lưới đánh giá / câu hỏi nhóm (questionGroupItem)
        grp = item.get("questionGroupItem")
        if grp:
            grid = grp.get("grid") or {}
            cols = grid.get("columns") or {}
            col_type = str(cols.get("type") or "RADIO").upper()
            col_opts = [str(o.get("value") or "").strip() for o in (cols.get("options") or []) if o.get("value")]
            # Kiểm tra xem các cột lưới có phải thang số (1..5) hay không
            num_vals = [_parse_numeric_value(o) for o in col_opts]
            is_numeric_grid = bool(col_opts) and all(v is not None for v in num_vals)
            for row_q in grp.get("questions") or []:
                qid = str(row_q.get("questionId") or "")
                if not qid:
                    continue
                row_lbl = str((row_q.get("rowQuestion") or {}).get("title") or "").strip()
                full_title = f"{item_title} – {row_lbl}" if (item_title and row_lbl) else (row_lbl or item_title or qid)
                if col_type == "CHECKBOX":
                    questions.append({
                        "question_id": qid,
                        "title": full_title,
                        "loai": "choice_checkbox",
                        "loai_hien_thi": "Lưới hộp kiểm",
                        "vai_tro_goi_y": "checkbox_thong_ke",
                        "options": col_opts,
                        "has_other": False,
                    })
                elif is_numeric_grid:
                    lo = int(min(v for v in num_vals if v is not None))
                    hi = int(max(v for v in num_vals if v is not None))
                    questions.append({
                        "question_id": qid,
                        "title": full_title,
                        "loai": "grid_scale",
                        "loai_hien_thi": f"Lưới đánh giá ({lo}–{hi})",
                        "vai_tro_goi_y": "thang_do",
                        "low": lo,
                        "high": hi,
                        "options": col_opts,
                        "has_other": False,
                    })
                else:
                    # Lưới đánh giá chữ (vd: Rất không hài lòng .. Rất hài lòng) → ánh xạ điểm 1..K
                    questions.append({
                        "question_id": qid,
                        "title": full_title,
                        "loai": "grid_scale",
                        "loai_hien_thi": f"Lưới đánh giá ({len(col_opts)} mức)",
                        "vai_tro_goi_y": "thang_do" if len(col_opts) >= 3 else "bo_qua",
                        "low": 1,
                        "high": max(1, len(col_opts)),
                        "options": col_opts,
                        "has_other": False,
                    })

    suggested_mapping = {q["question_id"]: q["vai_tro_goi_y"] for q in questions}
    return {
        "form_id": form_id,
        "title": title,
        "description": description,
        "questions": questions,
        "goi_y_anh_xa": suggested_mapping,
    }


# ==================== CHUYỂN DỮ LIỆU & THỐNG KÊ CHECKBOX / THANG ĐO ====================

def _score_from_answer(val: str, q_meta: dict[str, Any]) -> float | None:
    num = _parse_numeric_value(val)
    if num is not None:
        return num
    opts = q_meta.get("options") or []
    if val in opts:
        return float(opts.index(val) + 1)
    return None


def build_sync_payload(
    schema: dict[str, Any],
    sanitized_responses: list[dict[str, Any]],
    mapping: dict[str, str] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """
    Chuyển danh sách câu trả lời đã ẩn danh thành:
    1. DataFrame đưa vào luồng phân tích `AnalysisStore` (cột `y_kien`, `giang_vien`, `hoc_phan`, `khoa`, `hoc_ky`, `cau_hoi`, `response_hash`).
    2. `gforms_context` chứa thống kê checkbox, phân bố thang đo và điểm thang đo theo `response_hash` để tính tương quan Spearman sau khi mô hình dự đoán.
    """
    q_by_id = {q["question_id"]: q for q in schema.get("questions") or []}
    effective_map = dict(schema.get("goi_y_anh_xa") or {})
    if mapping:
        for qid, role in mapping.items():
            if qid in q_by_id and role in VALID_MAPPING_ROLES:
                effective_map[qid] = role

    text_qids = [qid for qid, r in effective_map.items() if r == "van_ban" and qid in q_by_id]
    checkbox_qids = [qid for qid, r in effective_map.items() if r == "checkbox_thong_ke" and qid in q_by_id]
    scale_qids = [qid for qid, r in effective_map.items() if r == "thang_do" and qid in q_by_id]
    filter_qids = {
        role: [qid for qid, r in effective_map.items() if r == role and qid in q_by_id]
        for role in ("khoa", "hoc_ky", "giang_vien", "hoc_phan")
    }

    # Thống kê checkbox
    cb_total: dict[str, int] = {qid: 0 for qid in checkbox_qids}
    cb_counts: dict[str, dict[str, int]] = {
        qid: {opt: 0 for opt in (q_by_id[qid].get("options") or [])}
        for qid in checkbox_qids
    }
    cb_other_counts: dict[str, int] = {qid: 0 for qid in checkbox_qids}

    # Thống kê thang đo & bảng điểm theo từng response_hash
    scale_values: dict[str, list[float]] = {qid: [] for qid in scale_qids}
    response_scales: dict[str, dict[str, float]] = {}

    rows: list[dict[str, Any]] = []

    for resp in sanitized_responses:
        rhash = resp.get("response_hash", "")
        answers = resp.get("answers") or {}

        # 1. Cột lọc
        f_vals: dict[str, str] = {}
        for role, qids in filter_qids.items():
            picked = ""
            for qid in qids:
                vals = answers.get(qid) or []
                if vals:
                    picked = vals[0]
                    break
            f_vals[role] = picked

        # 2. Điểm thang đo (lưu lại để ghép với cảm xúc dự đoán)
        r_sc: dict[str, float] = {}
        for qid in scale_qids:
            vals = answers.get(qid) or []
            if not vals:
                continue
            sc = _score_from_answer(vals[0], q_by_id[qid])
            if sc is not None:
                scale_values[qid].append(sc)
                r_sc[qid] = sc
        if r_sc:
            response_scales[rhash] = r_sc

        # 3. Hộp kiểm (KHÔNG đưa lựa chọn sẵn vào mô hình; chỉ đưa phần chữ của "Khác" nếu có)
        for qid in checkbox_qids:
            vals = answers.get(qid) or []
            if not vals:
                continue
            cb_total[qid] += 1
            known_opts = set(q_by_id[qid].get("options") or [])
            for v in vals:
                if v in known_opts:
                    cb_counts[qid][v] = cb_counts[qid].get(v, 0) + 1
                else:
                    cb_other_counts[qid] += 1
                    # Phần chữ của mục "Khác" → đưa vào mô hình như phản hồi văn bản
                    if v.strip():
                        rows.append({
                            "y_kien": v.strip(),
                            "giang_vien": f_vals["giang_vien"],
                            "hoc_phan": f_vals["hoc_phan"],
                            "khoa": f_vals["khoa"],
                            "hoc_ky": f_vals["hoc_ky"],
                            "cau_hoi": f"{q_by_id[qid]['title']} (Khác)",
                            "response_hash": rhash,
                        })

        # 4. Câu hỏi văn bản (cho phép nhiều câu hỏi văn bản, giữ `cau_hoi` để phân tích riêng)
        for qid in text_qids:
            vals = answers.get(qid) or []
            joined = " ".join(v for v in vals if v.strip()).strip()
            if not joined:
                continue
            rows.append({
                "y_kien": joined,
                "giang_vien": f_vals["giang_vien"],
                "hoc_phan": f_vals["hoc_phan"],
                "khoa": f_vals["khoa"],
                "hoc_ky": f_vals["hoc_ky"],
                "cau_hoi": q_by_id[qid]["title"],
                "response_hash": rhash,
            })

    # Tổng hợp thống kê checkbox
    checkbox_stats: list[dict[str, Any]] = []
    for qid in checkbox_qids:
        tot = cb_total[qid]
        opts_out = []
        for opt, cnt in cb_counts[qid].items():
            opts_out.append({
                "nhan": opt,
                "so_luot": cnt,
                "ti_le": round(cnt / tot * 100.0, 1) if tot else 0.0,
            })
        if cb_other_counts[qid] > 0 or q_by_id[qid].get("has_other"):
            cnt = cb_other_counts[qid]
            opts_out.append({
                "nhan": "Khác (đưa chữ vào phân tích cảm xúc)",
                "so_luot": cnt,
                "ti_le": round(cnt / tot * 100.0, 1) if tot else 0.0,
            })
        opts_out.sort(key=lambda x: (-x["so_luot"], x["nhan"]))
        checkbox_stats.append({
            "question_id": qid,
            "title": q_by_id[qid]["title"],
            "tong_tra_loi": tot,
            "lua_chon": opts_out,
        })

    # Tổng hợp thống kê thang đo
    scale_stats: list[dict[str, Any]] = []
    for qid in scale_qids:
        vals = scale_values[qid]
        q_meta = q_by_id[qid]
        lo = int(q_meta.get("low", 1))
        hi = int(q_meta.get("high", 5))
        n = len(vals)
        mean_v = round(float(np.mean(vals)), 2) if n else None
        std_v = round(float(np.std(vals, ddof=1)), 2) if n > 1 else 0.0
        dist = []
        for lv in range(lo, hi + 1):
            cnt = sum(1 for v in vals if int(round(v)) == lv)
            dist.append({
                "diem": lv,
                "so_luot": cnt,
                "ti_le": round(cnt / n * 100.0, 1) if n else 0.0,
            })
        scale_stats.append({
            "question_id": qid,
            "title": q_meta["title"],
            "low": lo,
            "high": hi,
            "so_luot": n,
            "trung_binh": mean_v,
            "do_lech_chuan": std_v,
            "phan_bo": dist,
        })

    df = pd.DataFrame(
        rows,
        columns=["y_kien", "giang_vien", "hoc_phan", "khoa", "hoc_ky", "cau_hoi", "response_hash"],
    )
    context = {
        "form_id": schema.get("form_id", ""),
        "form_title": schema.get("title", ""),
        "so_luot_tra_loi": len(sanitized_responses),
        "mapping": effective_map,
        "checkbox_stats": checkbox_stats,
        "scale_stats": scale_stats,
        "response_scales": response_scales,
        "row_meta": [{"cau_hoi": r["cau_hoi"], "response_hash": r["response_hash"]} for r in rows],
    }
    return df, context


def _interpret_spearman(rho: float | None, p_val: float | None) -> str:
    if rho is None:
        return "Chưa đủ dữ liệu ghép cặp hoặc phương sai bằng 0."
    abs_r = abs(rho)
    direction = "thuận" if rho >= 0 else "nghịch"
    if abs_r >= 0.7:
        strength = "mạnh"
    elif abs_r >= 0.4:
        strength = "trung bình"
    elif abs_r >= 0.2:
        strength = "nhẹ"
    else:
        strength = "rất yếu"
    sig = "có ý nghĩa thống kê (p < 0,05)" if (p_val is not None and p_val < 0.05) else "chưa đủ ý nghĩa thống kê (p ≥ 0,05)"
    return f"Tương quan {direction} {strength} giữa điểm thang đo và cảm xúc dự đoán ({sig})."


def compute_gforms_post_stats(rows_df: pd.DataFrame, gforms_context: dict[str, Any]) -> dict[str, Any]:
    """
    Tính các thống kê hậu dự đoán cho phiên đồng bộ Google Forms:
    - Phân tích riêng từng câu hỏi văn bản (`per_question_stats`).
    - Biểu đồ "Điểm hài lòng × Cảm xúc dự đoán" và hệ số tương quan Spearman (0/1/2) cho từng thang đo.
    """
    row_meta = gforms_context.get("row_meta") or []
    response_scales = gforms_context.get("response_scales") or {}
    scale_stats = gforms_context.get("scale_stats") or []

    # Ghép `cau_hoi` và `response_hash` theo `row_id`
    valid = rows_df[rows_df["hop_le"].astype(str).str.lower().isin(("true", "1", "yes"))].copy()
    cau_hoi_list = []
    rhash_list = []
    for rid in valid["row_id"].tolist():
        idx = int(rid)
        if 0 <= idx < len(row_meta):
            cau_hoi_list.append(row_meta[idx].get("cau_hoi", ""))
            rhash_list.append(row_meta[idx].get("response_hash", ""))
        else:
            cau_hoi_list.append("")
            rhash_list.append("")
    valid["cau_hoi"] = cau_hoi_list
    valid["response_hash"] = rhash_list

    # 1. Phân tích riêng từng câu hỏi văn bản
    per_question_stats: list[dict[str, Any]] = []
    for q_title, grp in valid.groupby("cau_hoi", sort=False):
        if not str(q_title).strip():
            continue
        n = int(len(grp))
        dem = {cx: int((grp["cam_xuc"] == cx).sum()) for cx in LABELS["cam_xuc"]}
        ti_le = {cx: round(dem[cx] / n * 100.0, 1) if n else 0.0 for cx in LABELS["cam_xuc"]}
        per_question_stats.append({
            "cau_hoi": str(q_title),
            "so_y_kien": n,
            "cam_xuc_dem": dem,
            "cam_xuc_ti_le": ti_le,
        })

    # 2. Điểm hài lòng × Cảm xúc dự đoán & Spearman (0 = Tiêu cực, 1 = Trung tính, 2 = Tích cực)
    # Gộp cảm xúc theo response_hash (1 phản hồi = 1 quan sát độc lập cho Spearman)
    resp_ord: dict[str, float] = {}
    resp_dom_label: dict[str, str] = {}
    for rhash, grp in valid.groupby("response_hash", sort=False):
        if not rhash:
            continue
        ords = [SENTIMENT_ORDINAL.get(cx, 1.0) for cx in grp["cam_xuc"].tolist()]
        mean_ord = float(np.mean(ords))
        resp_ord[rhash] = mean_ord
        # Nhãn đại diện cho biểu đồ phân bố
        if mean_ord < 0.67:
            resp_dom_label[rhash] = NEG_LABEL
        elif mean_ord > 1.33:
            resp_dom_label[rhash] = POS_LABEL
        else:
            resp_dom_label[rhash] = NEU_LABEL

    scale_vs_sentiment: list[dict[str, Any]] = []
    for st in scale_stats:
        qid = st["question_id"]
        lo, hi = int(st["low"]), int(st["high"])
        xs: list[float] = []
        ys: list[float] = []
        buckets: dict[int, dict[str, int]] = {
            lv: {cx: 0 for cx in LABELS["cam_xuc"]} for lv in range(lo, hi + 1)
        }
        for rhash, sc_map in response_scales.items():
            if qid not in sc_map or rhash not in resp_ord:
                continue
            sc = float(sc_map[qid])
            xs.append(sc)
            ys.append(resp_ord[rhash])
            lv = max(lo, min(hi, int(round(sc))))
            buckets[lv][resp_dom_label[rhash]] += 1

        rho_val: float | None = None
        p_val: float | None = None
        if len(xs) >= 3 and len(set(xs)) > 1 and len(set(ys)) > 1:
            sp = spearmanr(xs, ys)
            if not math.isnan(sp.statistic):
                rho_val = round(float(sp.statistic), 4)
            if not math.isnan(sp.pvalue):
                p_val = round(float(sp.pvalue), 4)

        chart_rows = []
        for lv in range(lo, hi + 1):
            counts = buckets[lv]
            tot = sum(counts.values())
            chart_rows.append({
                "diem": lv,
                "tong": tot,
                "dem": counts,
                "ti_le": {cx: round(counts[cx] / tot * 100.0, 1) if tot else 0.0 for cx in LABELS["cam_xuc"]},
            })

        scale_vs_sentiment.append({
            "question_id": qid,
            "title": st["title"],
            "so_cap_ghep": len(xs),
            "spearman_rho": rho_val,
            "spearman_p": p_val,
            "dien_giai": _interpret_spearman(rho_val, p_val),
            "phan_bo_theo_diem": chart_rows,
        })

    return {
        "form_id": gforms_context.get("form_id", ""),
        "form_title": gforms_context.get("form_title", ""),
        "so_luot_tra_loi": int(gforms_context.get("so_luot_tra_loi", 0)),
        "per_question_stats": per_question_stats,
        "checkbox_stats": gforms_context.get("checkbox_stats") or [],
        "scale_stats": scale_stats,
        "scale_vs_sentiment": scale_vs_sentiment,
    }
