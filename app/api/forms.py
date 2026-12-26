"""
Router `/api/forms/*`: Tạo và quản lý Biểu mẫu khảo sát (chỉ `admin` và `giang_vien`),
điền công khai (`/api/forms/public/{slug}`), xuất CSV, nhập file vào Form,
và phân tích cảm xúc + chủ đề trực tiếp trên phản hồi của Form.
"""
from __future__ import annotations

import io
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.api.analyses import get_store
from app.api.auth import get_current_user
from app.services.config_store import get_runtime_config
from app.services.forms import (
    build_analysis_df_from_form,
    create_form,
    delete_form,
    export_form_responses_csv,
    get_form,
    get_form_by_slug,
    import_dataframe_into_form,
    list_form_responses,
    list_forms,
    submit_form_response,
    update_form,
)
from app.services.io_files import read_tabular_bytes
from app.services.ratelimit import enforce_rate_limit

router = APIRouter(prefix="/api/forms", tags=["Biểu mẫu khảo sát"])


def require_form_creator(request: Request) -> dict:
    user = get_current_user(request)
    if not user:
        raise HTTPException(401, "Vui lòng đăng nhập bằng Google để sử dụng tính năng Biểu mẫu.")
    if not user.get("co_the_tao_form"):
        raise HTTPException(
            403,
            "Chỉ tài khoản Quản trị hoặc Giảng viên mới được tạo và quản lý biểu mẫu khảo sát.",
        )
    return user


def _check_form_access(form: dict | None, user: dict) -> dict:
    if not form:
        raise HTTPException(404, "Không tìm thấy biểu mẫu khảo sát.")
    if not user["la_admin"] and form["owner_email"] != user["email"]:
        raise HTTPException(403, "Bạn không có quyền thao tác trên biểu mẫu của người khác.")
    return form


class QuestionIn(BaseModel):
    id: Optional[str] = None
    qtype: str = "paragraph"
    label: str
    required: bool = False
    options: list[str] = []
    is_feedback: bool = True


class FormCreateIn(BaseModel):
    title: str
    description: str = ""
    giang_vien: str = ""
    hoc_phan: str = ""
    khoa: str = ""
    hoc_ky: str = ""
    questions: list[QuestionIn]


class FormUpdateIn(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    giang_vien: Optional[str] = None
    hoc_phan: Optional[str] = None
    khoa: Optional[str] = None
    hoc_ky: Optional[str] = None
    status: Optional[str] = None
    questions: Optional[list[QuestionIn]] = None


class FormSubmitIn(BaseModel):
    answers: dict[str, Any]
    website: str = ""  # trường honeypot chống bot (người thật để trống)


# ==================== QUẢN LÝ FORM (ADMIN / GIẢNG VIÊN) ====================

@router.get("")
def api_list_forms(user: dict = Depends(require_form_creator)):
    items = list_forms(owner_email=user["email"], include_all=user["la_admin"])
    return {"danh_sach": items}


@router.post("")
def api_create_form(body: FormCreateIn, user: dict = Depends(require_form_creator)):
    try:
        form = create_form(
            owner_email=user["email"],
            title=body.title,
            description=body.description,
            giang_vien=body.giang_vien,
            hoc_phan=body.hoc_phan,
            khoa=body.khoa,
            hoc_ky=body.hoc_ky,
            questions=[q.model_dump() for q in body.questions],
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    return form


@router.get("/{form_id}")
def api_get_form(form_id: str, user: dict = Depends(require_form_creator)):
    form = _check_form_access(get_form(form_id), user)
    responses = list_form_responses(form_id, limit=200)
    return {**form, "phan_hoi": responses}


@router.put("/{form_id}")
def api_update_form(form_id: str, body: FormUpdateIn, user: dict = Depends(require_form_creator)):
    _check_form_access(get_form(form_id), user)
    try:
        updated = update_form(
            form_id=form_id,
            title=body.title,
            description=body.description,
            giang_vien=body.giang_vien,
            hoc_phan=body.hoc_phan,
            khoa=body.khoa,
            hoc_ky=body.hoc_ky,
            status=body.status,
            questions=[q.model_dump() for q in body.questions] if body.questions is not None else None,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    return updated


@router.delete("/{form_id}")
def api_delete_form(form_id: str, user: dict = Depends(require_form_creator)):
    _check_form_access(get_form(form_id), user)
    delete_form(form_id)
    return {"trang_thai": "da_xoa", "id": form_id}


@router.get("/{form_id}/export.csv")
def api_export_form_csv(form_id: str, user: dict = Depends(require_form_creator)):
    _check_form_access(get_form(form_id), user)
    try:
        raw, fname = export_form_responses_csv(form_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return StreamingResponse(
        io.BytesIO(raw),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.post("/{form_id}/import")
async def api_import_form_file(
    form_id: str,
    file: UploadFile = File(...),
    user: dict = Depends(require_form_creator),
):
    _check_form_access(get_form(form_id), user)
    raw = await file.read()
    cfg = get_runtime_config()
    if len(raw) > float(cfg["max_file_mb"]) * 1024 * 1024:
        raise HTTPException(400, f"Tệp lớn hơn giới hạn {cfg['max_file_mb']} MB.")
    try:
        df = read_tabular_bytes(raw, file.filename or "")
        if len(df) > int(cfg["max_rows"]):
            raise HTTPException(400, f"Tệp có {len(df)} dòng, vượt giới hạn {cfg['max_rows']} dòng.")
        count = import_dataframe_into_form(form_id, df)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"trang_thai": "da_nhap", "so_phan_hoi_da_them": count}


@router.post("/{form_id}/analyze")
def api_analyze_form(form_id: str, user: dict = Depends(require_form_creator)):
    """Phân tích cảm xúc & chủ đề trực tiếp trên toàn bộ phản hồi đã thu được của Form."""
    from app.main import get_predictor

    _check_form_access(get_form(form_id), user)
    try:
        form, df = build_analysis_df_from_form(form_id)
    except ValueError as e:
        raise HTTPException(400, str(e))

    col_map = {
        "y_kien": "y_kien",
        "giang_vien": "giang_vien",
        "hoc_phan": "hoc_phan",
        "khoa": "khoa",
        "hoc_ky": "hoc_ky",
    }
    job = get_store().start_job(
        df=df,
        filename=f"[Form] {form['title']}",
        column_map=col_map,
        predictor=get_predictor(),
        is_demo=False,
        owner_email=user["email"],
        source_form_id=form["id"],
    )
    return {
        "id": job["id"],
        "ten_tep": job["ten_tep"],
        "trang_thai": job["trang_thai"],
        "so_dong": job["so_dong"],
        "so_dong_hop_le": job["so_dong_hop_le"],
        "vi_tri_hang_doi": job.get("vi_tri_hang_doi", 0),
        "hang_doi": job.get("hang_doi", []),
    }


# ==================== ĐIỀN FORM CÔNG KHAI ====================

@router.get("/public/{slug}")
def api_get_public_form(slug: str):
    form = get_form_by_slug(slug)
    if not form:
        raise HTTPException(404, "Không tìm thấy biểu mẫu khảo sát.")
    return {
        "id": form["id"],
        "slug": form["slug"],
        "title": form["title"],
        "description": form["description"],
        "giang_vien": form["giang_vien"],
        "hoc_phan": form["hoc_phan"],
        "khoa": form["khoa"],
        "hoc_ky": form["hoc_ky"],
        "status": form["status"],
        "questions": form["questions"],
    }


@router.post("/public/{slug}/submit")
def api_submit_public_form(slug: str, body: FormSubmitIn, request: Request):
    enforce_rate_limit(request, "form_submit", 10)
    if (body.website or "").strip():
        raise HTTPException(400, "Yêu cầu không hợp lệ.")
    user = get_current_user(request)
    try:
        res = submit_form_response(
            slug=slug,
            answers=body.answers,
            respondent_email=user["email"] if user else "",
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"trang_thai": "da_gui", **res}
