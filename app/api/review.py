"""Router `/api/review/...` và `/api/analyses/{aid}/review-queue` (F8)."""
from __future__ import annotations

import io
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.api.analyses import get_store
from app.api.auth import get_current_user
from app.services.config_store import is_demo_mode
from app.services.review import (
    CORRECTIONS_COLUMNS,
    build_review_queue,
    get_corrections_path,
    list_corrections,
    load_corrections_map,
    save_correction,
)

router = APIRouter(prefix="/api", tags=["Hàng đợi duyệt"])


class CorrectionIn(BaseModel):
    y_kien: str
    cam_xuc_mo_hinh: str = ""
    chu_de_mo_hinh: str = ""
    cam_xuc_sua: str
    chu_de_sua: str
    id_phien: str = ""
    row_id: Optional[int] = None


@router.get("/analyses/{aid}/review-queue")
def get_review_queue(
    aid: str,
    mode: str = Query(default="tat_ca", pattern="^(tat_ca|chua_sua|da_sua|tin_cay_thap|tieu_cuc_manh)$"),
    low_conf: Optional[float] = Query(default=None, ge=0.1, le=0.99),
    strong_neg: Optional[float] = Query(default=None, ge=0.5, le=1.0),
    limit: int = Query(default=100, ge=1, le=500),
):
    data = get_store().get_data(aid)
    if not data:
        raise HTTPException(404, "Không tìm thấy phiên phân tích.")
    meta, rows_df, _ = data
    if meta["trang_thai"] != "hoan_thanh":
        raise HTTPException(409, "Phiên phân tích chưa hoàn thành.")
    corr_map = load_corrections_map()
    return build_review_queue(
        rows_df,
        corr_map,
        low_conf=low_conf,
        strong_neg=strong_neg,
        filter_mode=mode,
        limit=limit,
    )


@router.post("/review/corrections")
def create_correction(body: CorrectionIn, request: Request):
    user = get_current_user(request)
    if is_demo_mode() and not (user and user.get("la_admin")):
        raise HTTPException(403, "Hệ thống đang ở chế độ demo (chỉ đọc), không cho phép sửa nhãn.")
    try:
        rec = save_correction(
            y_kien=body.y_kien,
            cam_xuc_mo_hinh=body.cam_xuc_mo_hinh,
            chu_de_mo_hinh=body.chu_de_mo_hinh,
            cam_xuc_sua=body.cam_xuc_sua,
            chu_de_sua=body.chu_de_sua,
            id_phien=body.id_phien,
            row_id="" if body.row_id is None else body.row_id,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"trang_thai": "da_luu", "ban_sua": rec}


@router.get("/review/corrections")
def get_corrections(limit: int = Query(default=100, ge=1, le=500)):
    items = list_corrections()
    return {"tong": len(items), "danh_sach": items[:limit]}


@router.get("/review/corrections.csv")
def download_corrections_csv():
    p = get_corrections_path()
    if p.exists():
        raw = p.read_bytes()
    else:
        raw = (",".join(CORRECTIONS_COLUMNS) + "\n").encode("utf-8-sig")
    return StreamingResponse(
        io.BytesIO(raw),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="corrections.csv"'},
    )
