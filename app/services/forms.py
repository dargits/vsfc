"""
Dịch vụ Biểu mẫu khảo sát (Google Form clone) lưu trên SQLite (`forms`, `form_questions`, `form_responses`).

Hỗ trợ:
- Tạo / sửa / đóng-mở / xóa Form (chỉ `admin` và `giang_vien`).
- Các loại câu hỏi: `short_text`, `paragraph`, `multiple_choice`, `checkboxes`, `rating` (1–5 sao).
- Gửi phản hồi công khai qua `/form/{slug}`.
- Xuất phản hồi ra CSV (UTF-8 BOM), nhập hàng loạt từ CSV/XLSX vào Form,
  và chuyển đổi phản hồi của Form thành DataFrame để phân tích cảm xúc & chủ đề trực tiếp.
"""
from __future__ import annotations

import io
import json
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from app.services.db import _connect, _db_lock, init_db

VALID_QTYPES = ("short_text", "paragraph", "multiple_choice", "checkboxes", "rating")


def _row_to_question(row) -> dict[str, Any]:
    try:
        opts = json.loads(row["options_json"] or "[]")
    except Exception:
        opts = []
    return {
        "id": row["id"],
        "order_index": int(row["order_index"]),
        "qtype": row["qtype"],
        "label": row["label"],
        "required": bool(row["required"]),
        "options": opts if isinstance(opts, list) else [],
        "is_feedback": bool(row["is_feedback"]),
    }


def _row_to_form(row, questions: list[dict[str, Any]] | None = None, response_count: int = 0) -> dict[str, Any]:
    out = {
        "id": row["id"],
        "slug": row["slug"],
        "owner_email": row["owner_email"],
        "title": row["title"],
        "description": row["description"],
        "giang_vien": row["giang_vien"],
        "hoc_phan": row["hoc_phan"],
        "khoa": row["khoa"],
        "hoc_ky": row["hoc_ky"],
        "status": row["status"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "so_phan_hoi": int(response_count),
    }
    if questions is not None:
        out["questions"] = questions
    return out


def _validate_questions(questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not questions:
        raise ValueError("Biểu mẫu phải có ít nhất 1 câu hỏi.")
    cleaned: list[dict[str, Any]] = []
    for idx, q in enumerate(questions):
        label = str(q.get("label") or "").strip()
        if not label:
            raise ValueError(f"Câu hỏi thứ {idx + 1} không được để trống nội dung.")
        qtype = str(q.get("qtype") or "paragraph").strip()
        if qtype not in VALID_QTYPES:
            raise ValueError(f"Loại câu hỏi '{qtype}' không hợp lệ.")
        opts = q.get("options") or []
        if isinstance(opts, str):
            opts = [x.strip() for x in opts.splitlines() if x.strip()]
        else:
            opts = [str(x).strip() for x in opts if str(x).strip()]
        if qtype in ("multiple_choice", "checkboxes") and len(opts) < 2:
            raise ValueError(f"Câu hỏi '{label}' cần ít nhất 2 lựa chọn.")
        cleaned.append({
            "id": str(q.get("id") or f"q_{uuid.uuid4().hex[:8]}"),
            "order_index": idx,
            "qtype": qtype,
            "label": label,
            "required": bool(q.get("required", False)),
            "options": opts if qtype in ("multiple_choice", "checkboxes") else [],
            "is_feedback": bool(q.get("is_feedback", qtype in ("paragraph", "short_text"))),
        })
    return cleaned


def create_form(
    owner_email: str,
    title: str,
    description: str = "",
    giang_vien: str = "",
    hoc_phan: str = "",
    khoa: str = "",
    hoc_ky: str = "",
    questions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    init_db()
    t = (title or "").strip()
    if not t:
        raise ValueError("Tiêu đề biểu mẫu không được để trống.")
    qs = _validate_questions(questions or [])
    fid = uuid.uuid4().hex[:12]
    slug = secrets.token_urlsafe(6).replace("_", "").replace("-", "").lower()[:8]
    now = datetime.now(timezone.utc).isoformat()

    with _db_lock:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO forms (
                    id, slug, owner_email, title, description,
                    giang_vien, hoc_phan, khoa, hoc_ky, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'dang_mo', ?, ?)
                """,
                (
                    fid, slug, owner_email.strip().lower(), t, (description or "").strip(),
                    (giang_vien or "").strip(), (hoc_phan or "").strip(),
                    (khoa or "").strip(), (hoc_ky or "").strip(), now, now,
                ),
            )
            for q in qs:
                conn.execute(
                    """
                    INSERT INTO form_questions (id, form_id, order_index, qtype, label, required, options_json, is_feedback)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        q["id"], fid, q["order_index"], q["qtype"], q["label"],
                        1 if q["required"] else 0,
                        json.dumps(q["options"], ensure_ascii=False),
                        1 if q["is_feedback"] else 0,
                    ),
                )
            conn.commit()
        finally:
            conn.close()
    return get_form(fid)  # type: ignore[return-value]


def update_form(
    form_id: str,
    title: str | None = None,
    description: str | None = None,
    giang_vien: str | None = None,
    hoc_phan: str | None = None,
    khoa: str | None = None,
    hoc_ky: str | None = None,
    status: str | None = None,
    questions: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    init_db()
    existing = get_form(form_id)
    if not existing:
        return None
    new_title = (title if title is not None else existing["title"]).strip()
    if not new_title:
        raise ValueError("Tiêu đề biểu mẫu không được để trống.")
    new_status = status if status in ("dang_mo", "da_dong") else existing["status"]
    qs = _validate_questions(questions) if questions is not None else None
    now = datetime.now(timezone.utc).isoformat()

    with _db_lock:
        conn = _connect()
        try:
            conn.execute(
                """
                UPDATE forms SET
                    title = ?, description = ?, giang_vien = ?, hoc_phan = ?,
                    khoa = ?, hoc_ky = ?, status = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_title,
                    (description if description is not None else existing["description"]).strip(),
                    (giang_vien if giang_vien is not None else existing["giang_vien"]).strip(),
                    (hoc_phan if hoc_phan is not None else existing["hoc_phan"]).strip(),
                    (khoa if khoa is not None else existing["khoa"]).strip(),
                    (hoc_ky if hoc_ky is not None else existing["hoc_ky"]).strip(),
                    new_status,
                    now,
                    form_id,
                ),
            )
            if qs is not None:
                conn.execute("DELETE FROM form_questions WHERE form_id = ?", (form_id,))
                for q in qs:
                    conn.execute(
                        """
                        INSERT INTO form_questions (id, form_id, order_index, qtype, label, required, options_json, is_feedback)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            q["id"], form_id, q["order_index"], q["qtype"], q["label"],
                            1 if q["required"] else 0,
                            json.dumps(q["options"], ensure_ascii=False),
                            1 if q["is_feedback"] else 0,
                        ),
                    )
            conn.commit()
        finally:
            conn.close()
    return get_form(form_id)


def delete_form(form_id: str) -> bool:
    init_db()
    with _db_lock:
        conn = _connect()
        try:
            cur = conn.execute("DELETE FROM forms WHERE id = ?", (form_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def get_form(form_id: str) -> dict[str, Any] | None:
    init_db()
    with _db_lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT * FROM forms WHERE id = ?", (form_id,)).fetchone()
            if not row:
                return None
            qrows = conn.execute(
                "SELECT * FROM form_questions WHERE form_id = ? ORDER BY order_index ASC", (form_id,)
            ).fetchall()
            cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM form_responses WHERE form_id = ?", (form_id,)
            ).fetchone()["c"]
            return _row_to_form(row, [_row_to_question(q) for q in qrows], cnt)
        finally:
            conn.close()


def get_form_by_slug(slug: str) -> dict[str, Any] | None:
    init_db()
    with _db_lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT * FROM forms WHERE slug = ?", (slug.strip(),)).fetchone()
            if not row:
                return None
            qrows = conn.execute(
                "SELECT * FROM form_questions WHERE form_id = ? ORDER BY order_index ASC", (row["id"],)
            ).fetchall()
            cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM form_responses WHERE form_id = ?", (row["id"],)
            ).fetchone()["c"]
            return _row_to_form(row, [_row_to_question(q) for q in qrows], cnt)
        finally:
            conn.close()


def list_forms(owner_email: str | None = None, include_all: bool = False) -> list[dict[str, Any]]:
    init_db()
    with _db_lock:
        conn = _connect()
        try:
            if include_all:
                rows = conn.execute(
                    """
                    SELECT f.*, (SELECT COUNT(*) FROM form_responses r WHERE r.form_id = f.id) AS cnt
                    FROM forms f ORDER BY f.created_at DESC
                    """
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT f.*, (SELECT COUNT(*) FROM form_responses r WHERE r.form_id = f.id) AS cnt
                    FROM forms f WHERE f.owner_email = ? ORDER BY f.created_at DESC
                    """,
                    ((owner_email or "").strip().lower(),),
                ).fetchall()
            return [_row_to_form(r, questions=None, response_count=r["cnt"]) for r in rows]
        finally:
            conn.close()


def submit_form_response(
    slug: str,
    answers: dict[str, Any],
    respondent_email: str = "",
) -> dict[str, Any]:
    form = get_form_by_slug(slug)
    if not form:
        raise ValueError("Không tìm thấy biểu mẫu khảo sát.")
    if form["status"] != "dang_mo":
        raise ValueError("Biểu mẫu này đã đóng, không còn nhận phản hồi.")

    cleaned: dict[str, Any] = {}
    for q in form["questions"]:
        qid = q["id"]
        val = answers.get(qid)
        if q["qtype"] == "checkboxes":
            vals = [str(x).strip() for x in (val if isinstance(val, list) else []) if str(x).strip()]
            if q["required"] and not vals:
                raise ValueError(f"Vui lòng trả lời câu hỏi bắt buộc: '{q['label']}'.")
            cleaned[qid] = vals
        elif q["qtype"] == "rating":
            s = str(val or "").strip()
            if q["required"] and not s:
                raise ValueError(f"Vui lòng đánh giá câu hỏi bắt buộc: '{q['label']}'.")
            if s:
                try:
                    n = int(s)
                    if not (1 <= n <= 5):
                        raise ValueError()
                    cleaned[qid] = n
                except Exception:
                    raise ValueError(f"Điểm đánh giá cho '{q['label']}' phải từ 1 đến 5.")
            else:
                cleaned[qid] = ""
        else:
            s = str(val or "").strip()
            if q["required"] and not s:
                raise ValueError(f"Vui lòng trả lời câu hỏi bắt buộc: '{q['label']}'.")
            cleaned[qid] = s

    rid = uuid.uuid4().hex[:12]
    now = datetime.now(timezone.utc).isoformat()
    with _db_lock:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO form_responses (id, form_id, respondent_email, answers_json, submitted_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (rid, form["id"], (respondent_email or "").strip().lower(), json.dumps(cleaned, ensure_ascii=False), now),
            )
            conn.commit()
        finally:
            conn.close()
    return {"id": rid, "form_id": form["id"], "submitted_at": now}


def list_form_responses(form_id: str, limit: int = 200) -> list[dict[str, Any]]:
    init_db()
    with _db_lock:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT * FROM form_responses WHERE form_id = ? ORDER BY submitted_at DESC LIMIT ?",
                (form_id, limit),
            ).fetchall()
            out = []
            for r in rows:
                try:
                    ans = json.loads(r["answers_json"] or "{}")
                except Exception:
                    ans = {}
                out.append({
                    "id": r["id"],
                    "respondent_email": r["respondent_email"],
                    "answers": ans,
                    "submitted_at": r["submitted_at"],
                })
            return out
        finally:
            conn.close()


def export_form_responses_csv(form_id: str) -> tuple[bytes, str]:
    """Xuất toàn bộ phản hồi của Form ra CSV UTF-8 BOM (mở trực tiếp trên Excel hoặc nhập lại vào Form)."""
    form = get_form(form_id)
    if not form:
        raise ValueError("Không tìm thấy biểu mẫu.")
    responses = list_form_responses(form_id, limit=50000)
    questions = form["questions"]

    rows: list[dict[str, Any]] = []
    for resp in responses:
        rec: dict[str, Any] = {
            "thoi_gian_gui": resp["submitted_at"],
            "giang_vien": form["giang_vien"],
            "hoc_phan": form["hoc_phan"],
            "khoa": form["khoa"],
            "hoc_ky": form["hoc_ky"],
        }
        ans = resp["answers"]
        for q in questions:
            v = ans.get(q["id"], "")
            if isinstance(v, list):
                v = "; ".join(v)
            rec[q["label"]] = v
        rows.append(rec)

    cols = ["thoi_gian_gui", "giang_vien", "hoc_phan", "khoa", "hoc_ky"] + [q["label"] for q in questions]
    df = pd.DataFrame(rows, columns=cols)
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8-sig"), f"form_{form['slug']}.csv"


def import_dataframe_into_form(form_id: str, df: pd.DataFrame) -> int:
    """
    Nhập hàng loạt phản hồi từ DataFrame (CSV/XLSX) vào một Form hiện có.
    Khớp cột theo tên câu hỏi (không phân biệt hoa thường); nếu không khớp,
    lấy cột văn bản dài nhất điền vào câu hỏi `is_feedback` đầu tiên.
    """
    form = get_form(form_id)
    if not form:
        raise ValueError("Không tìm thấy biểu mẫu.")
    if df.empty:
        raise ValueError("Tệp nhập vào không có dữ liệu.")

    questions = form["questions"]
    col_lower = {str(c).strip().lower(): str(c) for c in df.columns}
    q_to_col: dict[str, str] = {}
    for q in questions:
        lbl = q["label"].strip().lower()
        if lbl in col_lower:
            q_to_col[q["id"]] = col_lower[lbl]

    # Nếu không khớp câu hỏi nào theo tiêu đề -> ghép cột văn bản dài nhất vào câu hỏi ý kiến đầu tiên
    if not q_to_col:
        fb_q = next((q for q in questions if q["is_feedback"]), questions[0])
        longest_col = max(df.columns, key=lambda c: df[c].astype(str).str.len().mean())
        q_to_col[fb_q["id"]] = str(longest_col)

    now = datetime.now(timezone.utc).isoformat()
    inserted = 0
    with _db_lock:
        conn = _connect()
        try:
            for _, row in df.iterrows():
                ans: dict[str, Any] = {}
                has_any = False
                for q in questions:
                    col = q_to_col.get(q["id"])
                    if not col:
                        continue
                    raw_val = str(row.get(col, "") or "").strip()
                    if not raw_val:
                        continue
                    has_any = True
                    if q["qtype"] == "checkboxes":
                        ans[q["id"]] = [x.strip() for x in raw_val.split(";") if x.strip()]
                    else:
                        ans[q["id"]] = raw_val
                if not has_any:
                    continue
                rid = uuid.uuid4().hex[:12]
                conn.execute(
                    "INSERT INTO form_responses (id, form_id, respondent_email, answers_json, submitted_at) VALUES (?, ?, '', ?, ?)",
                    (rid, form_id, json.dumps(ans, ensure_ascii=False), now),
                )
                inserted += 1
            conn.commit()
        finally:
            conn.close()
    return inserted


def build_analysis_df_from_form(form_id: str) -> tuple[dict[str, Any], pd.DataFrame]:
    """Chuyển các phản hồi của Form thành DataFrame chuẩn để chạy phân tích cảm xúc & chủ đề trực tiếp."""
    form = get_form(form_id)
    if not form:
        raise ValueError("Không tìm thấy biểu mẫu.")
    responses = list_form_responses(form_id, limit=50000)
    if not responses:
        raise ValueError("Biểu mẫu chưa có phản hồi nào để phân tích.")

    fb_qs = [q for q in form["questions"] if q["is_feedback"]]
    if not fb_qs:
        fb_qs = [q for q in form["questions"] if q["qtype"] in ("paragraph", "short_text")] or form["questions"]

    rows: list[dict[str, Any]] = []
    for resp in responses:
        ans = resp["answers"]
        parts = []
        for q in fb_qs:
            v = ans.get(q["id"], "")
            if isinstance(v, list):
                v = ", ".join(v)
            s = str(v or "").strip()
            if s:
                parts.append(s)
        y_kien = ". ".join(parts)
        rows.append({
            "y_kien": y_kien,
            "giang_vien": form["giang_vien"],
            "hoc_phan": form["hoc_phan"],
            "khoa": form["khoa"],
            "hoc_ky": form["hoc_ky"],
        })
    df = pd.DataFrame(rows)
    return form, df
