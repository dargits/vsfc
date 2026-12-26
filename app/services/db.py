"""
Cơ sở dữ liệu SQLite (`outputs/vsfc.db`) lưu trữ:
- `users`: tài khoản đăng nhập Google + vai trò (`admin`, `giang_vien`, `user`).
- `analyses`: lịch sử phiên phân tích gắn với từng tài khoản (`owner_email`).
- `forms`: biểu mẫu khảo sát (giống Google Form) do `admin` / `giang_vien` tạo.
- `form_questions`: danh sách câu hỏi của từng biểu mẫu.
- `form_responses`: câu trả lời sinh viên gửi lên biểu mẫu.

Dùng hoàn toàn `sqlite3` chuẩn của Python (không tốn thêm RAM / thư viện ngoài trên EC2).
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.services.config_store import DEFAULT_ADMIN_EMAIL
from app.services.storage import get_db_file

VALID_ROLES = ("admin", "giang_vien", "user")
_db_lock = threading.Lock()


def get_db_path() -> Path:
    return get_db_file()


def _connect(path: Path | None = None) -> sqlite3.Connection:
    p = path or get_db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(path: Path | None = None) -> None:
    with _db_lock:
        conn = _connect(path)
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    email TEXT PRIMARY KEY,
                    name TEXT NOT NULL DEFAULT '',
                    picture TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL DEFAULT 'user',
                    created_at TEXT NOT NULL,
                    last_login_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS analyses (
                    id TEXT PRIMARY KEY,
                    owner_email TEXT NOT NULL DEFAULT '',
                    ten_tep TEXT NOT NULL DEFAULT '',
                    trang_thai TEXT NOT NULL DEFAULT 'hoan_thanh',
                    so_dong INTEGER NOT NULL DEFAULT 0,
                    so_dong_hop_le INTEGER NOT NULL DEFAULT 0,
                    so_dong_bo_qua INTEGER NOT NULL DEFAULT 0,
                    thoi_gian_tao TEXT NOT NULL DEFAULT '',
                    thoi_gian_giay REAL NOT NULL DEFAULT 0.0,
                    la_du_lieu_demo INTEGER NOT NULL DEFAULT 0,
                    source_form_id TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_analyses_owner ON analyses(owner_email, thoi_gian_tao);

                CREATE TABLE IF NOT EXISTS forms (
                    id TEXT PRIMARY KEY,
                    slug TEXT UNIQUE NOT NULL,
                    owner_email TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    giang_vien TEXT NOT NULL DEFAULT '',
                    hoc_phan TEXT NOT NULL DEFAULT '',
                    khoa TEXT NOT NULL DEFAULT '',
                    hoc_ky TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'dang_mo',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_forms_owner ON forms(owner_email, created_at);

                CREATE TABLE IF NOT EXISTS form_questions (
                    id TEXT PRIMARY KEY,
                    form_id TEXT NOT NULL REFERENCES forms(id) ON DELETE CASCADE,
                    order_index INTEGER NOT NULL DEFAULT 0,
                    qtype TEXT NOT NULL DEFAULT 'paragraph',
                    label TEXT NOT NULL,
                    required INTEGER NOT NULL DEFAULT 0,
                    options_json TEXT NOT NULL DEFAULT '[]',
                    is_feedback INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_fq_form ON form_questions(form_id, order_index);

                CREATE TABLE IF NOT EXISTS form_responses (
                    id TEXT PRIMARY KEY,
                    form_id TEXT NOT NULL REFERENCES forms(id) ON DELETE CASCADE,
                    respondent_email TEXT NOT NULL DEFAULT '',
                    answers_json TEXT NOT NULL DEFAULT '{}',
                    submitted_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_fr_form ON form_responses(form_id, submitted_at);

                CREATE TABLE IF NOT EXISTS gforms_tokens (
                    email TEXT PRIMARY KEY,
                    refresh_token_enc TEXT NOT NULL DEFAULT '',
                    access_token_enc TEXT NOT NULL DEFAULT '',
                    expires_at INTEGER NOT NULL DEFAULT 0,
                    scopes TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS gforms_syncs (
                    id TEXT PRIMARY KEY,
                    owner_email TEXT NOT NULL,
                    form_id TEXT NOT NULL,
                    form_title TEXT NOT NULL DEFAULT '',
                    mapping_json TEXT NOT NULL DEFAULT '{}',
                    last_submitted_time TEXT NOT NULL DEFAULT '',
                    last_analysis_id TEXT NOT NULL DEFAULT '',
                    auto_sync_hours REAL NOT NULL DEFAULT 0,
                    last_sync_at TEXT NOT NULL DEFAULT '',
                    response_count INTEGER NOT NULL DEFAULT 0,
                    state_json TEXT NOT NULL DEFAULT '{}',
                    UNIQUE(owner_email, form_id)
                );
                CREATE INDEX IF NOT EXISTS idx_gfs_owner ON gforms_syncs(owner_email, last_sync_at);
                """
            )
            now = datetime.now(timezone.utc).isoformat()
            # Đảm bảo tài khoản admin gốc luôn tồn tại với role 'admin'
            conn.execute(
                """
                INSERT INTO users (email, name, picture, role, created_at, last_login_at)
                VALUES (?, 'Quản trị viên', '', 'admin', ?, ?)
                ON CONFLICT(email) DO UPDATE SET role = 'admin'
                """,
                (DEFAULT_ADMIN_EMAIL, now, now),
            )
            conn.commit()
        finally:
            conn.close()


# ==================== USERS & ROLES ====================

def upsert_user_login(email: str, name: str = "", picture: str = "") -> dict[str, Any]:
    """Ghi nhận đăng nhập Google; giữ nguyên role hiện có (hoặc 'admin' nếu là email admin gốc)."""
    init_db()
    em = email.strip().lower()
    now = datetime.now(timezone.utc).isoformat()
    default_role = "admin" if em == DEFAULT_ADMIN_EMAIL else "user"
    with _db_lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (em,)).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO users (email, name, picture, role, created_at, last_login_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (em, name or em.split("@")[0], picture or "", default_role, now, now),
                )
            else:
                role = "admin" if em == DEFAULT_ADMIN_EMAIL else row["role"]
                conn.execute(
                    "UPDATE users SET name = ?, picture = ?, role = ?, last_login_at = ? WHERE email = ?",
                    (name or row["name"], picture or row["picture"], role, now, em),
                )
            conn.commit()
            u = conn.execute("SELECT * FROM users WHERE email = ?", (em,)).fetchone()
            return dict(u)
        finally:
            conn.close()


def get_user_by_email(email: str | None) -> dict[str, Any] | None:
    if not email:
        return None
    init_db()
    em = email.strip().lower()
    with _db_lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (em,)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


def get_user_role(email: str | None) -> str:
    if not email:
        return "guest"
    em = email.strip().lower()
    if em == DEFAULT_ADMIN_EMAIL:
        return "admin"
    u = get_user_by_email(em)
    if u and u.get("role") in VALID_ROLES:
        return u["role"]
    return "user"


def list_users() -> list[dict[str, Any]]:
    init_db()
    with _db_lock:
        conn = _connect()
        try:
            rows = conn.execute(
                """
                SELECT u.*,
                       (SELECT COUNT(*) FROM analyses a WHERE a.owner_email = u.email) AS so_phien,
                       (SELECT COUNT(*) FROM forms f WHERE f.owner_email = u.email) AS so_form
                FROM users u
                ORDER BY CASE u.role WHEN 'admin' THEN 0 WHEN 'giang_vien' THEN 1 ELSE 2 END, u.last_login_at DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def set_user_role(email: str, role: str, name: str = "") -> dict[str, Any]:
    init_db()
    em = (email or "").strip().lower()
    if not em or "@" not in em:
        raise ValueError("Địa chỉ email không hợp lệ.")
    if role not in VALID_ROLES:
        raise ValueError(f"Vai trò không hợp lệ. Chỉ chấp nhận: {', '.join(VALID_ROLES)}.")
    if em == DEFAULT_ADMIN_EMAIL and role != "admin":
        raise ValueError("Không thể hạ quyền tài khoản Quản trị gốc (hwsmoew@gmail.com).")
    now = datetime.now(timezone.utc).isoformat()
    with _db_lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (em,)).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO users (email, name, picture, role, created_at, last_login_at) VALUES (?, ?, '', ?, ?, ?)",
                    (em, name or em.split("@")[0], role, now, now),
                )
            else:
                conn.execute("UPDATE users SET role = ? WHERE email = ?", (role, em))
            conn.commit()
            return dict(conn.execute("SELECT * FROM users WHERE email = ?", (em,)).fetchone())
        finally:
            conn.close()


# ==================== ANALYSES INDEX IN DB ====================

def upsert_analysis_record(meta: dict[str, Any]) -> None:
    init_db()
    with _db_lock:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO analyses (
                    id, owner_email, ten_tep, trang_thai, so_dong, so_dong_hop_le,
                    so_dong_bo_qua, thoi_gian_tao, thoi_gian_giay, la_du_lieu_demo, source_form_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    trang_thai = excluded.trang_thai,
                    so_dong = excluded.so_dong,
                    so_dong_hop_le = excluded.so_dong_hop_le,
                    so_dong_bo_qua = excluded.so_dong_bo_qua,
                    thoi_gian_giay = excluded.thoi_gian_giay
                """,
                (
                    meta["id"],
                    str(meta.get("owner_email") or "").strip().lower(),
                    str(meta.get("ten_tep") or ""),
                    str(meta.get("trang_thai") or "hoan_thanh"),
                    int(meta.get("so_dong") or 0),
                    int(meta.get("so_dong_hop_le") or 0),
                    int(meta.get("so_dong_bo_qua") or 0),
                    str(meta.get("thoi_gian_tao") or ""),
                    float(meta.get("thoi_gian_giay") or 0.0),
                    1 if meta.get("la_du_lieu_demo") else 0,
                    str(meta.get("source_form_id") or ""),
                ),
            )
            conn.commit()
        finally:
            conn.close()


def delete_analysis_record(aid: str) -> None:
    init_db()
    with _db_lock:
        conn = _connect()
        try:
            conn.execute("DELETE FROM analyses WHERE id = ?", (aid,))
            conn.commit()
        finally:
            conn.close()


def get_analysis_owner(aid: str) -> str | None:
    init_db()
    with _db_lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT owner_email FROM analyses WHERE id = ?", (aid,)).fetchone()
            return row["owner_email"] if row else None
        finally:
            conn.close()


# ==================== GOOGLE FORMS TOKENS & SYNCS ====================

def save_gforms_token(
    email: str,
    refresh_token_enc: str,
    access_token_enc: str,
    expires_at: int,
    scopes: str,
) -> None:
    init_db()
    em = email.strip().lower()
    now = datetime.now(timezone.utc).isoformat()
    with _db_lock:
        conn = _connect()
        try:
            existing = conn.execute("SELECT refresh_token_enc FROM gforms_tokens WHERE email = ?", (em,)).fetchone()
            final_refresh = refresh_token_enc or (existing["refresh_token_enc"] if existing else "")
            conn.execute(
                """
                INSERT INTO gforms_tokens (email, refresh_token_enc, access_token_enc, expires_at, scopes, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(email) DO UPDATE SET
                    refresh_token_enc = ?,
                    access_token_enc = excluded.access_token_enc,
                    expires_at = excluded.expires_at,
                    scopes = excluded.scopes,
                    updated_at = excluded.updated_at
                """,
                (em, final_refresh, access_token_enc, int(expires_at), scopes, now, final_refresh),
            )
            conn.commit()
        finally:
            conn.close()


def get_gforms_token(email: str | None) -> dict[str, Any] | None:
    if not email:
        return None
    init_db()
    em = email.strip().lower()
    with _db_lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT * FROM gforms_tokens WHERE email = ?", (em,)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


def delete_gforms_token(email: str) -> bool:
    init_db()
    em = email.strip().lower()
    with _db_lock:
        conn = _connect()
        try:
            cur = conn.execute("DELETE FROM gforms_tokens WHERE email = ?", (em,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def upsert_gforms_sync(record: dict[str, Any]) -> dict[str, Any]:
    init_db()
    with _db_lock:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO gforms_syncs (
                    id, owner_email, form_id, form_title, mapping_json,
                    last_submitted_time, last_analysis_id, auto_sync_hours,
                    last_sync_at, response_count, state_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_email, form_id) DO UPDATE SET
                    form_title = excluded.form_title,
                    mapping_json = excluded.mapping_json,
                    last_submitted_time = excluded.last_submitted_time,
                    last_analysis_id = excluded.last_analysis_id,
                    auto_sync_hours = excluded.auto_sync_hours,
                    last_sync_at = excluded.last_sync_at,
                    response_count = excluded.response_count,
                    state_json = excluded.state_json
                """,
                (
                    record["id"],
                    str(record["owner_email"]).strip().lower(),
                    str(record["form_id"]).strip(),
                    str(record.get("form_title") or ""),
                    json.dumps(record.get("mapping") or {}, ensure_ascii=False),
                    str(record.get("last_submitted_time") or ""),
                    str(record.get("last_analysis_id") or ""),
                    float(record.get("auto_sync_hours") or 0),
                    str(record.get("last_sync_at") or ""),
                    int(record.get("response_count") or 0),
                    json.dumps(record.get("state") or {}, ensure_ascii=False),
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM gforms_syncs WHERE owner_email = ? AND form_id = ?",
                (str(record["owner_email"]).strip().lower(), str(record["form_id"]).strip()),
            ).fetchone()
            return _decode_gforms_sync(dict(row))
        finally:
            conn.close()


def _decode_gforms_sync(row: dict[str, Any]) -> dict[str, Any]:
    row["mapping"] = json.loads(row.pop("mapping_json", "{}") or "{}")
    row["state"] = json.loads(row.pop("state_json", "{}") or "{}")
    return row


def list_gforms_syncs(owner_email: str | None = None) -> list[dict[str, Any]]:
    init_db()
    with _db_lock:
        conn = _connect()
        try:
            if owner_email:
                rows = conn.execute(
                    "SELECT * FROM gforms_syncs WHERE owner_email = ? ORDER BY last_sync_at DESC",
                    (owner_email.strip().lower(),),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM gforms_syncs ORDER BY last_sync_at DESC").fetchall()
            return [_decode_gforms_sync(dict(r)) for r in rows]
        finally:
            conn.close()


def get_gforms_sync(sync_id: str) -> dict[str, Any] | None:
    init_db()
    with _db_lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT * FROM gforms_syncs WHERE id = ?", (sync_id,)).fetchone()
            return _decode_gforms_sync(dict(row)) if row else None
        finally:
            conn.close()


def get_gforms_sync_by_form(owner_email: str, form_id: str) -> dict[str, Any] | None:
    init_db()
    with _db_lock:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT * FROM gforms_syncs WHERE owner_email = ? AND form_id = ?",
                (owner_email.strip().lower(), form_id.strip()),
            ).fetchone()
            return _decode_gforms_sync(dict(row)) if row else None
        finally:
            conn.close()


def delete_gforms_sync(sync_id: str, owner_email: str | None = None) -> bool:
    init_db()
    with _db_lock:
        conn = _connect()
        try:
            if owner_email:
                cur = conn.execute(
                    "DELETE FROM gforms_syncs WHERE id = ? AND owner_email = ?",
                    (sync_id, owner_email.strip().lower()),
                )
            else:
                cur = conn.execute("DELETE FROM gforms_syncs WHERE id = ?", (sync_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()
