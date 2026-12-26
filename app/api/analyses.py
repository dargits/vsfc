"""
Router `/api/analyses`: kiểm tra/ghép cột, khởi chạy tác vụ nền, theo dõi tiến độ,
lấy dữ liệu dashboard, lọc và danh sách dòng kết quả.
"""
from __future__ import annotations

import os
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app.api.auth import get_current_user
from app.services.analysis import AnalysisStore, LOW_CONF_LABEL, build_units_df, compare_analyses, compute_dashboard, is_unaccented_text
from app.services.config_store import get_runtime_config, is_demo_mode
from app.services.gsheets import fetch_google_sheet_csv
from app.services.io_files import ALL_ROLES, build_template_xlsx, guess_columns, read_tabular_bytes
from app.services.issues import mine_issues_and_strengths
from app.services.ratelimit import enforce_rate_limit
from app.services.review import apply_corrections_to_df, load_corrections_map

router = APIRouter(prefix="/api/analyses", tags=["Phân tích khảo sát"])

_store: AnalysisStore | None = None


def get_store() -> AnalysisStore:
    global _store
    if _store is None:
        _store = AnalysisStore()
    return _store


def _check_upload_limits(raw: bytes, df_len: int) -> None:
    cfg = get_runtime_config()
    max_mb = float(cfg["max_file_mb"])
    max_rows = int(cfg["max_rows"])
    if len(raw) > max_mb * 1024 * 1024:
        raise HTTPException(400, f"Tệp lớn hơn giới hạn {max_mb:g} MB.")
    if df_len > max_rows:
        raise HTTPException(400, f"Tệp có {df_len} dòng, vượt giới hạn {max_rows} dòng.")


@router.get("/template.xlsx")
def download_template_xlsx():
    """Tải tệp mẫu Excel (.xlsx) với 5 cột chuẩn và 5 dòng ví dụ."""
    data = build_template_xlsx()
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="mau_khao_sat.xlsx"'},
    )


@router.get("/compare")
def compare_two_analyses(
    id1: str = Query(..., min_length=1),
    id2: str = Query(..., min_length=1),
    min_count: int = Query(default=3, ge=1, le=50),
):
    """So sánh 2 phiên phân tích đã hoàn thành."""
    if id1 == id2:
        raise HTTPException(400, "Vui lòng chọn 2 phiên phân tích khác nhau để so sánh.")
    store = get_store()
    d1 = store.get_data(id1)
    d2 = store.get_data(id2)
    if not d1 or not d2:
        raise HTTPException(404, "Không tìm thấy một trong hai phiên phân tích đã chọn.")
    meta1, rows1, _ = d1
    meta2, rows2, _ = d2
    if meta1["trang_thai"] != "hoan_thanh" or meta2["trang_thai"] != "hoan_thanh":
        raise HTTPException(409, "Chỉ có thể so sánh các phiên phân tích đã hoàn thành.")
    return compare_analyses(meta1, rows1, meta2, rows2, min_count=min_count)


@router.get("")
def list_analyses(request: Request):
    store = get_store()
    user = get_current_user(request)
    owner = user["email"] if user else ""
    return {
        "danh_sach": store.list_analyses(owner_email=owner, include_all=False),
        "hang_doi": store.get_queue(include_all=True),
    }


@router.delete("/{aid}")
def delete_own_analysis(aid: str, request: Request):
    """Cho phép chủ sở hữu (hoặc Admin) xóa một phiên phân tích khỏi lịch sử của mình."""
    user = get_current_user(request)
    if is_demo_mode() and not (user and user.get("la_admin")):
        raise HTTPException(403, "Hệ thống đang ở chế độ demo (chỉ đọc), không cho phép xóa dữ liệu.")
    store = get_store()
    st = store.get_status(aid)
    if not st:
        raise HTTPException(404, "Không tìm thấy phiên phân tích.")
    owner = str(st.get("owner_email") or "").strip().lower()
    if owner:
        if not user or (user["email"] != owner and not user["la_admin"]):
            raise HTTPException(403, "Bạn không có quyền xóa phiên phân tích của tài khoản khác.")
    ok, msg = store.delete_analysis(aid)
    if not ok:
        raise HTTPException(400, msg)
    return {"trang_thai": "da_xoa", "id": aid}


@router.post("/inspect")
async def inspect_file(file: UploadFile = File(...)):
    """Đọc trước tệp CSV/XLSX để trả danh sách cột, gợi ý ghép cột và 5 dòng mẫu."""
    raw = await file.read()
    max_mb = float(os.environ.get("MAX_FILE_MB", 5))
    if len(raw) > max_mb * 1024 * 1024:
        raise HTTPException(400, f"Tệp lớn hơn giới hạn {max_mb:g} MB.")
    try:
        df = read_tabular_bytes(raw, file.filename or "")
    except ValueError as e:
        raise HTTPException(400, str(e))
    _check_upload_limits(raw, len(df))
    guessed = guess_columns(df)
    return {
        "ten_tep": file.filename or "khao_sat",
        "so_dong": int(len(df)),
        "cac_cot": list(df.columns),
        "goi_y_cot": guessed,
        "mau_dong": df.head(5).to_dict("records"),
    }


@router.post("")
async def create_analysis(
    request: Request,
    file: UploadFile = File(...),
    y_kien: str = Form(""),
    giang_vien: str = Form(""),
    hoc_phan: str = Form(""),
    khoa: str = Form(""),
    hoc_ky: str = Form(""),
):
    """Tải tệp CSV/XLSX kèm ánh xạ cột và khởi chạy tác vụ phân tích nền; trả về `id` ngay."""
    from app.main import get_predictor

    enforce_rate_limit(request, "upload", 5)
    raw = await file.read()
    max_mb = float(os.environ.get("MAX_FILE_MB", 5))
    if len(raw) > max_mb * 1024 * 1024:
        raise HTTPException(400, f"Tệp lớn hơn giới hạn {max_mb:g} MB.")
    try:
        df = read_tabular_bytes(raw, file.filename or "")
    except ValueError as e:
        raise HTTPException(400, str(e))
    _check_upload_limits(raw, len(df))

    guessed = guess_columns(df)
    col_map = {
        "y_kien": y_kien.strip() or guessed["y_kien"],
        "giang_vien": giang_vien.strip(),
        "hoc_phan": hoc_phan.strip(),
        "khoa": khoa.strip(),
        "hoc_ky": hoc_ky.strip(),
    }
    # Nếu người dùng không truyền cột tùy chọn nào và cũng không truyền y_kien -> dùng gợi ý tự động
    if not any([y_kien.strip(), giang_vien.strip(), hoc_phan.strip(), khoa.strip(), hoc_ky.strip()]):
        col_map = guessed

    if not col_map["y_kien"] or col_map["y_kien"] not in df.columns:
        raise HTTPException(
            400,
            f"Không tìm thấy cột phản hồi '{col_map['y_kien']}'. Các cột hiện có: {', '.join(df.columns)}",
        )
    for role in ALL_ROLES:
        cname = col_map[role]
        if cname and cname not in df.columns:
            raise HTTPException(400, f"Không tìm thấy cột '{cname}' cho trường '{role}'.")

    user = get_current_user(request)
    job = get_store().start_job(
        df=df,
        filename=file.filename or "khao_sat",
        column_map=col_map,
        predictor=get_predictor(),
        is_demo=False,
        owner_email=user["email"] if user else "",
    )
    return {
        "id": job["id"],
        "ten_tep": job["ten_tep"],
        "trang_thai": job["trang_thai"],
        "so_dong": job["so_dong"],
        "so_dong_hop_le": job["so_dong_hop_le"],
        "cot_anh_xa": job["cot_anh_xa"],
        "vi_tri_hang_doi": job.get("vi_tri_hang_doi", 0),
        "hang_doi": job.get("hang_doi", []),
    }


class GSheetInspectIn(BaseModel):
    url: str


class GSheetAnalysisIn(BaseModel):
    url: str
    y_kien: str = ""
    giang_vien: str = ""
    hoc_phan: str = ""
    khoa: str = ""
    hoc_ky: str = ""


@router.post("/gsheet/inspect")
def inspect_gsheet(body: GSheetInspectIn):
    """F7 – Đọc trước Google Sheet đã chia sẻ công khai để gợi ý ghép cột."""
    try:
        raw, fname = fetch_google_sheet_csv(body.url)
        df = read_tabular_bytes(raw, fname)
    except ValueError as e:
        raise HTTPException(400, str(e))
    _check_upload_limits(raw, len(df))
    guessed = guess_columns(df)
    return {
        "ten_tep": fname,
        "so_dong": int(len(df)),
        "cac_cot": list(df.columns),
        "goi_y_cot": guessed,
        "mau_dong": df.head(5).to_dict("records"),
    }


@router.post("/gsheet")
def create_gsheet_analysis(body: GSheetAnalysisIn, request: Request):
    """F7 – Tải CSV từ Google Sheet công khai và khởi chạy tác vụ phân tích nền."""
    from app.main import get_predictor

    enforce_rate_limit(request, "upload", 5)
    try:
        raw, fname = fetch_google_sheet_csv(body.url)
        df = read_tabular_bytes(raw, fname)
    except ValueError as e:
        raise HTTPException(400, str(e))
    _check_upload_limits(raw, len(df))

    guessed = guess_columns(df)
    col_map = {
        "y_kien": body.y_kien.strip() or guessed["y_kien"],
        "giang_vien": body.giang_vien.strip(),
        "hoc_phan": body.hoc_phan.strip(),
        "khoa": body.khoa.strip(),
        "hoc_ky": body.hoc_ky.strip(),
    }
    if not any([body.y_kien.strip(), body.giang_vien.strip(), body.hoc_phan.strip(), body.khoa.strip(), body.hoc_ky.strip()]):
        col_map = guessed

    if not col_map["y_kien"] or col_map["y_kien"] not in df.columns:
        raise HTTPException(400, f"Không tìm thấy cột phản hồi '{col_map['y_kien']}'.")
    for role in ALL_ROLES:
        cname = col_map[role]
        if cname and cname not in df.columns:
            raise HTTPException(400, f"Không tìm thấy cột '{cname}' cho trường '{role}'.")

    user = get_current_user(request)
    job = get_store().start_job(
        df=df,
        filename=fname,
        column_map=col_map,
        predictor=get_predictor(),
        is_demo=False,
        owner_email=user["email"] if user else "",
    )
    return {
        "id": job["id"],
        "ten_tep": job["ten_tep"],
        "trang_thai": job["trang_thai"],
        "so_dong": job["so_dong"],
        "so_dong_hop_le": job["so_dong_hop_le"],
        "cot_anh_xa": job["cot_anh_xa"],
        "vi_tri_hang_doi": job.get("vi_tri_hang_doi", 0),
        "hang_doi": job.get("hang_doi", []),
    }


@router.post("/demo")
def create_demo_analysis(request: Request, n_rows: int = Query(default=1500, ge=20, le=3000)):
    """F6 – Khởi chạy phân tích trên dữ liệu minh họa (seed cố định, đánh dấu rõ không phải khảo sát thật)."""
    from app.main import get_predictor
    from scripts.tao_du_lieu_demo import tao_du_lieu_demo

    df = tao_du_lieu_demo(n_rows=n_rows, seed=2025)
    col_map = {
        "y_kien": "y_kien",
        "giang_vien": "giang_vien",
        "hoc_phan": "hoc_phan",
        "khoa": "khoa",
        "hoc_ky": "hoc_ky",
    }
    user = get_current_user(request)
    job = get_store().start_job(
        df=df,
        filename="du_lieu_minh_hoa.csv",
        column_map=col_map,
        predictor=get_predictor(),
        is_demo=True,
        owner_email=user["email"] if user else "",
    )
    return {
        "id": job["id"],
        "ten_tep": job["ten_tep"],
        "trang_thai": job["trang_thai"],
        "so_dong": job["so_dong"],
        "so_dong_hop_le": job["so_dong_hop_le"],
        "la_du_lieu_demo": True,
        "vi_tri_hang_doi": job.get("vi_tri_hang_doi", 0),
        "hang_doi": job.get("hang_doi", []),
    }


@router.get("/{aid}/status")
def analysis_status(aid: str):
    st = get_store().get_status(aid)
    if not st:
        raise HTTPException(404, "Không tìm thấy phiên phân tích.")
    return {
        "id": st["id"],
        "ten_tep": st.get("ten_tep", ""),
        "trang_thai": st["trang_thai"],
        "tien_do": st["tien_do"],
        "so_dong": st["so_dong"],
        "so_dong_hop_le": st["so_dong_hop_le"],
        "so_dong_da_xu_ly": st["so_dong_da_xu_ly"],
        "so_dong_bo_qua": st["so_dong_bo_qua"],
        "thoi_gian_giay": st.get("thoi_gian_giay", 0.0),
        "da_chay_giay": st.get("da_chay_giay", 0.0),
        "vi_tri_hang_doi": st.get("vi_tri_hang_doi", 0),
        "hang_doi": st.get("hang_doi", []),
        "loi": st.get("loi", ""),
        "la_du_lieu_demo": bool(st.get("la_du_lieu_demo", False)),
    }


@router.get("/{aid}")
def get_analysis_dashboard(
    aid: str,
    khoa: Optional[str] = Query(default=""),
    hoc_ky: Optional[str] = Query(default=""),
    giang_vien: Optional[str] = Query(default=""),
    hoc_phan: Optional[str] = Query(default=""),
    chu_de: Optional[str] = Query(default=""),
    cam_xuc: Optional[str] = Query(default=""),
    che_do: str = Query(default="cau", pattern="^(cau|y)$"),
    min_n: Optional[int] = Query(default=None, ge=1, le=500),
    dung_nhan_da_sua: bool = Query(default=False),
):
    data = get_store().get_data(aid)
    if not data:
        raise HTTPException(404, "Không tìm thấy phiên phân tích.")
    meta, rows_df, clauses = data
    if meta["trang_thai"] != "hoan_thanh":
        raise HTTPException(409, f"Phiên phân tích chưa hoàn thành (trạng thái: {meta['trang_thai']}).")
    so_dong_da_sua = 0
    if dung_nhan_da_sua:
        rows_df, so_dong_da_sua = apply_corrections_to_df(rows_df, load_corrections_map())
    filters = {
        "khoa": khoa or "",
        "hoc_ky": hoc_ky or "",
        "giang_vien": giang_vien or "",
        "hoc_phan": hoc_phan or "",
        "chu_de": chu_de or "",
        "cam_xuc": cam_xuc or "",
        "che_do": che_do,
    }
    dash = compute_dashboard(rows_df, clauses, meta, filters=filters, min_n=min_n)
    dash["dung_nhan_da_sua"] = bool(dung_nhan_da_sua)
    dash["tong_quan"]["so_dong_da_sua"] = so_dong_da_sua
    gf_stats = get_store().get_gforms_stats(aid)
    if gf_stats:
        dash["gforms_stats"] = gf_stats
    return dash


@router.get("/{aid}/rows")
def get_analysis_rows(
    aid: str,
    khoa: Optional[str] = Query(default=""),
    hoc_ky: Optional[str] = Query(default=""),
    giang_vien: Optional[str] = Query(default=""),
    hoc_phan: Optional[str] = Query(default=""),
    chu_de: Optional[str] = Query(default=""),
    cam_xuc: Optional[str] = Query(default=""),
    che_do: str = Query(default="cau", pattern="^(cau|y)$"),
    dung_nhan_da_sua: bool = Query(default=False),
    q: Optional[str] = Query(default=""),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
):
    """Trả danh sách dòng kết quả có phân trang và lọc để hiển thị bảng chi tiết."""
    data = get_store().get_data(aid)
    if not data:
        raise HTTPException(404, "Không tìm thấy phiên phân tích.")
    meta, rows_df, clauses = data
    if meta["trang_thai"] != "hoan_thanh":
        raise HTTPException(409, "Phiên phân tích chưa hoàn thành.")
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
    if q and q.strip() and not units.empty:
        units = units[units["y_kien"].astype(str).str.contains(q.strip(), case=False, na=False, regex=False)]

    total = int(len(units))
    page = units.iloc[offset : offset + limit]
    clauses_by_row: dict[int, list[dict]] = {}
    for cl in clauses:
        clauses_by_row.setdefault(int(cl["row_id"]), []).append(cl)

    low_conf_thr = float(get_runtime_config()["review_low_conf"])
    items = []
    for rec in page.to_dict("records"):
        rid = int(rec["row_id"])
        is_multi = str(rec.get("nhieu_y", "")).lower() in ("true", "1", "yes")
        cx_c = float(rec.get("cam_xuc_do_tin_cay", 0.0))
        cd_c = float(rec.get("chu_de_do_tin_cay", 0.0))
        can_xem_lai = (cx_c < low_conf_thr) or (cd_c < low_conf_thr)
        items.append({
            "row_id": rid,
            "y_kien": rec["y_kien"],
            "giang_vien": rec.get("giang_vien", ""),
            "hoc_phan": rec.get("hoc_phan", ""),
            "khoa": rec.get("khoa", ""),
            "hoc_ky": rec.get("hoc_ky", ""),
            "cam_xuc": rec["cam_xuc"],
            "cam_xuc_do_tin_cay": cx_c,
            "chu_de": rec["chu_de"],
            "chu_de_do_tin_cay": cd_c,
            "can_xem_lai": can_xem_lai,
            "nhan_kiem_tra": LOW_CONF_LABEL if can_xem_lai else "",
            "khong_dau": is_unaccented_text(rec["y_kien"]),
            "nhieu_y": is_multi,
            "cac_y": clauses_by_row.get(rid, []) if (is_multi and che_do == "cau") else [],
        })

    return {"tong": total, "offset": offset, "limit": limit, "dong": items}


@router.get("/{aid}/issues")
def get_analysis_issues(
    aid: str,
    khoa: Optional[str] = Query(default=""),
    hoc_ky: Optional[str] = Query(default=""),
    giang_vien: Optional[str] = Query(default=""),
    hoc_phan: Optional[str] = Query(default=""),
    chu_de: Optional[str] = Query(default=""),
    cam_xuc: Optional[str] = Query(default=""),
    che_do: str = Query(default="cau", pattern="^(cau|y)$"),
    dung_nhan_da_sua: bool = Query(default=False),
    min_count: int = Query(default=3, ge=1, le=50),
    top_k: int = Query(default=5, ge=1, le=20),
):
    """F2 – Trích top vấn đề nổi bật (tiêu cực) và điểm mạnh (tích cực) theo bộ lọc dashboard."""
    data = get_store().get_data(aid)
    if not data:
        raise HTTPException(404, "Không tìm thấy phiên phân tích.")
    meta, rows_df, clauses = data
    if meta["trang_thai"] != "hoan_thanh":
        raise HTTPException(409, "Phiên phân tích chưa hoàn thành.")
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
    return mine_issues_and_strengths(units, min_count=min_count, top_k=top_k)
