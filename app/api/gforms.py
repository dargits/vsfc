"""
Router `/api/gforms/*`: kết nối Google Forms (incremental OAuth chỉ đọc),
liệt kê form qua Drive, đọc cấu trúc câu hỏi, ánh xạ theo kiểu, đồng bộ tăng dần
theo `lastSubmittedTime` và tự đồng bộ định kỳ bằng thread nền.
"""
from __future__ import annotations

import logging
import os
import secrets
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from app.api.analyses import get_store
from app.api.auth import _is_https, _resolve_redirect_uri, get_current_user
from app.services.auth import (
    GFORMS_DRIVE_SCOPE,
    STATE_COOKIE,
    STATE_TTL_SECONDS,
    build_gforms_auth_url,
    oauth_configured,
    sign_token,
)
from app.services.config_store import is_demo_mode
from app.services.db import (
    delete_gforms_sync,
    delete_gforms_token,
    get_gforms_sync,
    get_gforms_sync_by_form,
    get_gforms_token,
    list_gforms_syncs,
    upsert_gforms_sync,
)
from app.services.gforms import (
    build_sync_payload,
    extract_form_id,
    fetch_google_form,
    fetch_google_form_responses,
    get_valid_access_token,
    list_drive_forms,
    parse_form_schema,
    sanitize_response,
)

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/gforms", tags=["Google Forms"])

_autosync_started = False
_autosync_lock = threading.Lock()


def _require_user(request: Request) -> dict:
    user = get_current_user(request)
    if not user:
        raise HTTPException(401, "Vui lòng đăng nhập tài khoản Google để sử dụng tính năng Google Forms.")
    return user


def _public_sync_summary(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": rec["id"],
        "form_id": rec["form_id"],
        "form_title": rec.get("form_title", ""),
        "mapping": rec.get("mapping") or {},
        "last_submitted_time": rec.get("last_submitted_time", ""),
        "last_analysis_id": rec.get("last_analysis_id", ""),
        "auto_sync_hours": float(rec.get("auto_sync_hours") or 0),
        "last_sync_at": rec.get("last_sync_at", ""),
        "response_count": int(rec.get("response_count") or 0),
    }


def _run_sync_for_user(
    owner_email: str,
    form_id: str,
    mapping: dict[str, str] | None = None,
    auto_sync_hours: float | None = None,
    full_refresh: bool = False,
) -> dict[str, Any]:
    """Thực hiện đồng bộ một Google Form (tăng dần theo `lastSubmittedTime`) và đẩy vào `AnalysisStore`."""
    from app.main import get_predictor

    access_token, _ = get_valid_access_token(owner_email)
    form_json = fetch_google_form(form_id, access_token)
    schema = parse_form_schema(form_json)

    existing = get_gforms_sync_by_form(owner_email, form_id)
    prev_state = (existing.get("state") or {}) if (existing and not full_refresh) else {}
    cached_by_hash: dict[str, dict[str, Any]] = dict(prev_state.get("responses") or {})
    after_time = "" if full_refresh else (existing.get("last_submitted_time", "") if existing else "")

    raw_new = fetch_google_form_responses(form_id, access_token, after_time=after_time)
    new_count = 0
    latest_time = after_time
    for raw in raw_new:
        clean = sanitize_response(raw, form_id)
        rhash = clean["response_hash"]
        if rhash not in cached_by_hash:
            new_count += 1
        cached_by_hash[rhash] = clean
        ts = clean.get("last_submitted_time") or ""
        if ts and ts > latest_time:
            latest_time = ts

    all_sanitized = list(cached_by_hash.values())
    if not all_sanitized:
        raise ValueError("Biểu mẫu Google Form này chưa có câu trả lời nào để đồng bộ.")

    effective_mapping = mapping if mapping is not None else (existing.get("mapping") if existing else schema["goi_y_anh_xa"])
    df_rows, gforms_ctx = build_sync_payload(schema, all_sanitized, mapping=effective_mapping)
    if df_rows.empty:
        raise ValueError(
            "Không có câu trả lời văn bản nào từ các câu hỏi đã chọn. "
            "Hãy kiểm tra lại ánh xạ và chọn ít nhất 1 câu hỏi kiểu văn bản (đưa vào mô hình)."
        )

    col_map = {
        "y_kien": "y_kien",
        "giang_vien": "giang_vien",
        "hoc_phan": "hoc_phan",
        "khoa": "khoa",
        "hoc_ky": "hoc_ky",
    }
    job = get_store().start_job(
        df=df_rows,
        filename=f"[Google Form] {schema['title']}",
        column_map=col_map,
        predictor=get_predictor(),
        is_demo=False,
        owner_email=owner_email,
        source_form_id=f"gforms:{form_id}",
        gforms_context=gforms_ctx,
    )

    sync_id = existing["id"] if existing else f"gf_{uuid.uuid4().hex[:8]}"
    hours_val = (
        float(auto_sync_hours)
        if auto_sync_hours is not None
        else float((existing or {}).get("auto_sync_hours") or 0)
    )
    saved = upsert_gforms_sync({
        "id": sync_id,
        "owner_email": owner_email,
        "form_id": form_id,
        "form_title": schema["title"],
        "mapping": gforms_ctx["mapping"],
        "last_submitted_time": latest_time,
        "last_analysis_id": job["id"],
        "auto_sync_hours": hours_val,
        "last_sync_at": datetime.now(timezone.utc).isoformat(),
        "response_count": len(all_sanitized),
        "state": {"responses": cached_by_hash},
    })
    return {
        "sync": _public_sync_summary(saved),
        "so_phan_hoi_moi": new_count,
        "tong_phan_hoi": len(all_sanitized),
        "so_dong_van_ban": int(len(df_rows)),
        "job": {
            "id": job["id"],
            "ten_tep": job["ten_tep"],
            "trang_thai": job["trang_thai"],
            "so_dong": job["so_dong"],
            "so_dong_hop_le": job["so_dong_hop_le"],
            "vi_tri_hang_doi": job.get("vi_tri_hang_doi", 0),
            "hang_doi": job.get("hang_doi", []),
        },
    }


@router.get("/status")
def gforms_status(request: Request):
    user = get_current_user(request)
    if not user:
        return {
            "da_dang_nhap": False,
            "da_ket_noi": False,
            "co_quyen_drive": False,
            "oauth_san_sang": oauth_configured(),
            "danh_sach_dong_bo": [],
        }
    tok = get_gforms_token(user["email"])
    scopes = (tok.get("scopes") or "") if tok else ""
    connected = bool(tok and (tok.get("refresh_token_enc") or tok.get("access_token_enc")))
    syncs = [_public_sync_summary(s) for s in list_gforms_syncs(owner_email=user["email"])]
    return {
        "da_dang_nhap": True,
        "da_ket_noi": connected,
        "co_quyen_drive": GFORMS_DRIVE_SCOPE in scopes,
        "scopes": scopes,
        "oauth_san_sang": oauth_configured(),
        "danh_sach_dong_bo": syncs,
    }


@router.get("/oauth/connect")
def gforms_oauth_connect(request: Request, include_drive: bool = Query(default=True)):
    """Xin quyền tăng dần (incremental OAuth) chỉ đọc Google Forms (+ Drive metadata tùy chọn)."""
    user = _require_user(request)
    if not oauth_configured():
        return RedirectResponse("/?auth_err=chua_cau_hinh_oauth", status_code=302)
    state = secrets.token_urlsafe(24)
    redirect_uri = _resolve_redirect_uri(request)
    auth_url = build_gforms_auth_url(
        redirect_uri=redirect_uri,
        state=state,
        login_hint=user["email"],
        include_drive=include_drive,
    )
    resp = RedirectResponse(auth_url, status_code=302)
    resp.set_cookie(
        STATE_COOKIE,
        sign_token({"state": state, "mode": "gforms"}, ttl_seconds=STATE_TTL_SECONDS),
        max_age=STATE_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
    )
    return resp


@router.post("/disconnect")
def gforms_disconnect(request: Request):
    """Xóa token Google Forms đã lưu của người dùng hiện tại."""
    user = _require_user(request)
    if is_demo_mode() and not user["la_admin"]:
        raise HTTPException(403, "Hệ thống đang ở chế độ demo (chỉ đọc).")
    delete_gforms_token(user["email"])
    return {"trang_thai": "da_ngat_ket_noi"}


@router.get("/drive-forms")
def gforms_drive_list(request: Request):
    """Liệt kê các Google Form của tài khoản qua Drive API (`mimeType=application/vnd.google-apps.form`)."""
    user = _require_user(request)
    try:
        access_token, scopes = get_valid_access_token(user["email"])
        if scopes and GFORMS_DRIVE_SCOPE not in scopes:
            raise ValueError(
                "Tài khoản chưa cấp quyền đọc danh sách tệp Google Drive (drive.metadata.readonly). "
                "Bạn vẫn có thể dán trực tiếp link sửa form (/forms/d/<id>/edit) ở ô bên dưới."
            )
        forms = list_drive_forms(access_token)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"danh_sach": forms}


class InspectFormIn(BaseModel):
    url_or_id: str


@router.post("/inspect")
def gforms_inspect(body: InspectFormIn, request: Request):
    """Đọc cấu trúc câu hỏi của một Google Form và tự đề xuất ánh xạ theo kiểu câu hỏi."""
    user = _require_user(request)
    try:
        form_id = extract_form_id(body.url_or_id)
        access_token, _ = get_valid_access_token(user["email"])
        form_json = fetch_google_form(form_id, access_token)
        schema = parse_form_schema(form_json)
    except ValueError as e:
        raise HTTPException(400, str(e))

    existing = get_gforms_sync_by_form(user["email"], form_id)
    return {
        **schema,
        "dong_bo_truoc_do": _public_sync_summary(existing) if existing else None,
    }


class SyncFormIn(BaseModel):
    form_id: str
    mapping: dict[str, str] | None = None
    auto_sync_hours: float = 0.0
    full_refresh: bool = False


@router.post("/sync")
def gforms_sync(body: SyncFormIn, request: Request):
    """Đồng bộ câu trả lời Google Form (tăng dần theo `lastSubmittedTime`) và khởi chạy phân tích AI."""
    user = _require_user(request)
    if is_demo_mode() and not user["la_admin"]:
        raise HTTPException(403, "Hệ thống đang ở chế độ demo (chỉ đọc).")
    try:
        form_id = extract_form_id(body.form_id)
        return _run_sync_for_user(
            owner_email=user["email"],
            form_id=form_id,
            mapping=body.mapping,
            auto_sync_hours=max(0.0, min(168.0, float(body.auto_sync_hours or 0.0))),
            full_refresh=bool(body.full_refresh),
        )
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/syncs/{sync_id}/resync")
def gforms_resync(sync_id: str, request: Request):
    """Bấm 'Đồng bộ lại' để chỉ lấy các câu trả lời mới sau `lastSubmittedTime` và phân tích lại."""
    user = _require_user(request)
    if is_demo_mode() and not user["la_admin"]:
        raise HTTPException(403, "Hệ thống đang ở chế độ demo (chỉ đọc).")
    rec = get_gforms_sync(sync_id)
    if not rec:
        raise HTTPException(404, "Không tìm thấy cấu hình đồng bộ Google Form.")
    if rec["owner_email"] != user["email"] and not user["la_admin"]:
        raise HTTPException(403, "Bạn không có quyền đồng bộ biểu mẫu của tài khoản khác.")
    try:
        return _run_sync_for_user(
            owner_email=rec["owner_email"],
            form_id=rec["form_id"],
            mapping=rec.get("mapping"),
            auto_sync_hours=rec.get("auto_sync_hours"),
            full_refresh=False,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))


class ScheduleIn(BaseModel):
    auto_sync_hours: float = 0.0


@router.put("/syncs/{sync_id}/schedule")
def gforms_update_schedule(sync_id: str, body: ScheduleIn, request: Request):
    """Cập nhật chu kỳ tự đồng bộ định kỳ (0 = tắt, 1–168 giờ)."""
    user = _require_user(request)
    rec = get_gforms_sync(sync_id)
    if not rec:
        raise HTTPException(404, "Không tìm thấy cấu hình đồng bộ Google Form.")
    if rec["owner_email"] != user["email"] and not user["la_admin"]:
        raise HTTPException(403, "Bạn không có quyền sửa cấu hình của tài khoản khác.")
    hours = max(0.0, min(168.0, float(body.auto_sync_hours or 0.0)))
    rec["auto_sync_hours"] = hours
    saved = upsert_gforms_sync(rec)
    return _public_sync_summary(saved)


@router.delete("/syncs/{sync_id}")
def gforms_delete_sync(sync_id: str, request: Request):
    user = _require_user(request)
    ok = delete_gforms_sync(sync_id, owner_email=None if user["la_admin"] else user["email"])
    if not ok:
        raise HTTPException(404, "Không tìm thấy cấu hình đồng bộ.")
    return {"trang_thai": "da_xoa", "id": sync_id}


# ==================== THREAD NỀN TỰ ĐỘNG ĐỒNG BỘ MỖI N GIỜ ====================

def run_due_auto_syncs_once() -> int:
    """Kiểm tra và chạy đồng bộ cho các form có `auto_sync_hours > 0` đã đến hạn. Trả số form đã kích hoạt."""
    now_ts = time.time()
    triggered = 0
    for rec in list_gforms_syncs(owner_email=None):
        hours = float(rec.get("auto_sync_hours") or 0)
        if hours <= 0:
            continue
        last_iso = rec.get("last_sync_at") or ""
        try:
            last_ts = datetime.fromisoformat(last_iso.replace("Z", "+00:00")).timestamp() if last_iso else 0.0
        except Exception:
            last_ts = 0.0
        if now_ts - last_ts < hours * 3600.0:
            continue
        try:
            _run_sync_for_user(
                owner_email=rec["owner_email"],
                form_id=rec["form_id"],
                mapping=rec.get("mapping"),
                auto_sync_hours=hours,
                full_refresh=False,
            )
            triggered += 1
        except Exception as exc:
            log.warning("Tự đồng bộ Google Form %s thất bại: %s", rec.get("form_id"), exc)
    return triggered


def start_gforms_auto_sync_loop() -> None:
    """Khởi chạy 1 luồng nền nhẹ kiểm tra định kỳ mỗi 60 giây cho tính năng tự đồng bộ Google Forms."""
    global _autosync_started
    if os.environ.get("GFORMS_AUTOSYNC_DISABLED", "").strip() in ("1", "true", "yes"):
        return
    with _autosync_lock:
        if _autosync_started:
            return
        _autosync_started = True

    def _loop():
        while True:
            time.sleep(60)
            try:
                run_due_auto_syncs_once()
            except Exception as exc:
                log.warning("Lỗi vòng lặp tự đồng bộ Google Forms: %s", exc)

    t = threading.Thread(target=_loop, name="gforms-autosync", daemon=True)
    t.start()
