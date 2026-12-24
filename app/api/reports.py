"""Router `/api/analyses/{id}/report.docx` và `/api/analyses/{id}/export.csv` (F5)."""
from __future__ import annotations

import io
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.api.analyses import get_store
from app.services.analysis import build_units_df, compute_dashboard
from app.services.issues import mine_issues_and_strengths
from app.services.report_docx import build_export_csv, build_report_docx
from app.services.review import apply_corrections_to_df, load_corrections_map

router = APIRouter(prefix="/api/analyses", tags=["Báo cáo"])


def _load_ready(aid: str):
    data = get_store().get_data(aid)
    if not data:
        raise HTTPException(404, "Không tìm thấy phiên phân tích.")
    meta, rows_df, clauses = data
    if meta["trang_thai"] != "hoan_thanh":
        raise HTTPException(409, "Phiên phân tích chưa hoàn thành.")
    return meta, rows_df, clauses


@router.get("/{aid}/report.docx")
def download_report_docx(
    aid: str,
    khoa: Optional[str] = Query(default=""),
    hoc_ky: Optional[str] = Query(default=""),
    giang_vien: Optional[str] = Query(default=""),
    hoc_phan: Optional[str] = Query(default=""),
    chu_de: Optional[str] = Query(default=""),
    cam_xuc: Optional[str] = Query(default=""),
    che_do: str = Query(default="cau", pattern="^(cau|y)$"),
    dung_nhan_da_sua: bool = Query(default=False),
):
    meta, rows_df, clauses = _load_ready(aid)
    if dung_nhan_da_sua:
        rows_df, _ = apply_corrections_to_df(rows_df, load_corrections_map())
    filters = {
        "khoa": khoa or "",
        "hoc_ky": hoc_ky or "",
        "giang_vien": giang_vien or "",
        "hoc_phan": hoc_phan or "",
        "chu_de": chu_de or "",
        "cam_xuc": cam_xuc or "",
        "che_do": che_do,
    }
    dash = compute_dashboard(rows_df, clauses, meta, filters=filters)
    units = build_units_df(rows_df, clauses, filters=filters)
    issues = mine_issues_and_strengths(units)
    docx_bytes = build_report_docx(dash, issues)
    return StreamingResponse(
        io.BytesIO(docx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="bao_cao_khao_sat_{aid}.docx"'},
    )


@router.get("/{aid}/export.csv")
def download_export_csv(
    aid: str,
    khoa: Optional[str] = Query(default=""),
    hoc_ky: Optional[str] = Query(default=""),
    giang_vien: Optional[str] = Query(default=""),
    hoc_phan: Optional[str] = Query(default=""),
    chu_de: Optional[str] = Query(default=""),
    cam_xuc: Optional[str] = Query(default=""),
    che_do: str = Query(default="cau", pattern="^(cau|y)$"),
    dung_nhan_da_sua: bool = Query(default=False),
):
    meta, rows_df, clauses = _load_ready(aid)
    if dung_nhan_da_sua:
        rows_df, _ = apply_corrections_to_df(rows_df, load_corrections_map())
    filters = {
        "khoa": khoa or "",
        "hoc_ky": hoc_ky or "",
        "giang_vien": giang_vien or "",
        "hoc_phan": hoc_phan or "",
        "chu_de": chu_de or "",
        "cam_xuc": cam_xuc or "",
        "che_do": che_do,
    }
    units = build_units_df(rows_df, clauses, filters=filters)
    csv_bytes = build_export_csv(units)
    return StreamingResponse(
        io.BytesIO(csv_bytes),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="ket_qua_phan_tich_{aid}.csv"'},
    )
