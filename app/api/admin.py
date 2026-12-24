"""Router `/api/admin/*`: trang quản lý và cấu hình hệ thống (chỉ dành cho tài khoản Admin)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.api.analyses import get_store
from app.api.auth import get_current_user
from app.services.auth import oauth_configured
from app.services.config_store import get_runtime_config, save_runtime_config
from app.services.db import list_users, set_user_role
from app.services.health import get_server_health
from app.services.review import get_corrections_path, list_corrections

router = APIRouter(prefix="/api/admin", tags=["Quản trị hệ thống"])


def require_admin(request: Request) -> dict:
    user = get_current_user(request)
    if not user:
        raise HTTPException(401, "Vui lòng đăng nhập bằng tài khoản Google để truy cập trang quản trị.")
    if not user.get("la_admin"):
        raise HTTPException(403, f"Tài khoản {user['email']} không có quyền quản trị hệ thống.")
    return user


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for f in path.rglob("*"):
        if f.is_file():
            try:
                total += f.stat().st_size
            except OSError:
                pass
    return total


class SystemConfigIn(BaseModel):
    min_n: Optional[int] = None
    alert_neg_pct: Optional[float] = None
    alert_delta_pp: Optional[float] = None
    max_file_mb: Optional[float] = None
    max_rows: Optional[int] = None
    max_analyses: Optional[int] = None
    batch_size: Optional[int] = None
    review_low_conf: Optional[float] = None
    review_strong_neg: Optional[float] = None
    admin_emails: Optional[Any] = None


class UserRoleIn(BaseModel):
    email: str
    role: str
    name: str = ""


@router.get("/overview")
def admin_overview(admin: dict = Depends(require_admin)):
    from app.main import get_predictor

    store = get_store()
    analyses = store.list_analyses(include_all=True)
    queue = store.get_queue(include_all=True)
    corrections = list_corrections()
    users = list_users()
    disk_bytes = _dir_size_bytes(store.results_dir)

    for item in analyses:
        folder = store.results_dir / item["id"]
        item["dung_luong_kb"] = round(_dir_size_bytes(folder) / 1024.0, 1)

    return {
        "admin": admin,
        "oauth_san_sang": oauth_configured(),
        "mo_hinh": get_predictor().info(),
        "thong_ke_he_thong": {
            "so_phien_luu": len(analyses),
            "so_dang_xu_ly": len(queue),
            "so_ban_sua_nhan": len(corrections),
            "so_nguoi_dung": len(users),
            "dung_luong_mb": round(disk_bytes / (1024 * 1024), 2),
        },
        "cau_hinh": get_runtime_config(),
        "suc_khoe_may_chu": get_server_health(store.results_dir),
        "danh_sach_phien": analyses,
        "danh_sach_nguoi_dung": users,
    }


@router.get("/health")
def admin_server_health(_admin: dict = Depends(require_admin)):
    """Trả thông số sức khỏe máy chủ theo thời gian thực (CPU, RAM, Swap, Ổ đĩa, Uptime)."""
    return get_server_health(get_store().results_dir)


@router.get("/users")
def admin_list_users(_admin: dict = Depends(require_admin)):
    return {"danh_sach": list_users()}


@router.put("/users/role")
def admin_set_user_role(body: UserRoleIn, _admin: dict = Depends(require_admin)):
    try:
        user = set_user_role(body.email, body.role, name=body.name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"trang_thai": "da_cap_nhat", "user": user}


@router.put("/config")
def admin_update_config(body: SystemConfigIn, _admin: dict = Depends(require_admin)):
    try:
        cfg = save_runtime_config(body.model_dump(exclude_none=True))
    except (ValueError, TypeError) as e:
        raise HTTPException(400, f"Giá trị cấu hình không hợp lệ: {e}")
    get_store().apply_runtime_config(cfg)
    return {"trang_thai": "da_luu", "cau_hinh": cfg}


@router.delete("/analyses/{aid}")
def admin_delete_analysis(aid: str, _admin: dict = Depends(require_admin)):
    ok, msg = get_store().delete_analysis(aid)
    if not ok:
        raise HTTPException(400, msg)
    return {"trang_thai": "da_xoa", "id": aid}


@router.delete("/analyses")
def admin_clear_analyses(_admin: dict = Depends(require_admin)):
    removed = get_store().clear_completed_analyses()
    return {"trang_thai": "da_don_dep", "so_phien_da_xoa": removed}


@router.delete("/corrections")
def admin_clear_corrections(_admin: dict = Depends(require_admin)):
    p = get_corrections_path()
    if p.exists():
        p.unlink(missing_ok=True)
    return {"trang_thai": "da_xoa_ban_sua"}
