"""
Thu thập chỉ số sức khỏe máy chủ theo thời gian thực cho trang Quản trị (Admin):
CPU, RAM hệ thống, Swap, RAM tiến trình ứng dụng, ổ đĩa, load average và uptime.
"""
from __future__ import annotations

import os
import platform
import shutil
import time
from pathlib import Path
from typing import Any

from app.services.db import get_db_path

_START_TS = time.time()


def _format_uptime(seconds: float) -> str:
    sec = max(0, int(seconds))
    days, rem = divmod(sec, 86400)
    hours, rem = divmod(rem, 3600)
    mins, secs = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days} ngày")
    if hours:
        parts.append(f"{hours} giờ")
    if mins or not parts:
        parts.append(f"{mins} phút")
    if not days and not hours:
        parts.append(f"{secs} giây")
    return " ".join(parts)


def get_server_health(check_path: Path | None = None) -> dict[str, Any]:
    """Trả về thông số sức khỏe máy chủ (CPU, RAM, Swap, Disk, Process RSS, Uptime)."""
    target = check_path or get_db_path().parent
    try:
        target.mkdir(parents=True, exist_ok=True)
    except Exception:
        target = Path(".")

    cpu_pct = 0.0
    cpu_count = os.cpu_count() or 1
    ram_total_mb = ram_used_mb = ram_avail_mb = 0.0
    ram_pct = 0.0
    swap_total_mb = swap_used_mb = swap_pct = 0.0
    proc_rss_mb = 0.0

    try:
        import psutil

        cpu_pct = round(float(psutil.cpu_percent(interval=0.1)), 1)
        vm = psutil.virtual_memory()
        ram_total_mb = round(vm.total / (1024 * 1024), 1)
        ram_used_mb = round(vm.used / (1024 * 1024), 1)
        ram_avail_mb = round(vm.available / (1024 * 1024), 1)
        ram_pct = round(float(vm.percent), 1)

        sw = psutil.swap_memory()
        swap_total_mb = round(sw.total / (1024 * 1024), 1)
        swap_used_mb = round(sw.used / (1024 * 1024), 1)
        swap_pct = round(float(sw.percent), 1)

        proc = psutil.Process(os.getpid())
        proc_rss_mb = round(proc.memory_info().rss / (1024 * 1024), 1)
    except Exception:
        pass

    du = shutil.disk_usage(str(target))
    disk_total_gb = round(du.total / (1024 ** 3), 2)
    disk_used_gb = round(du.used / (1024 ** 3), 2)
    disk_free_gb = round(du.free / (1024 ** 3), 2)
    disk_pct = round((du.used / du.total) * 100.0, 1) if du.total > 0 else 0.0

    load_avg = None
    if hasattr(os, "getloadavg"):
        try:
            la = os.getloadavg()
            load_avg = [round(x, 2) for x in la]
        except OSError:
            load_avg = None

    db_p = get_db_path()
    db_size_kb = round(db_p.stat().st_size / 1024.0, 1) if db_p.exists() else 0.0

    uptime_sec = round(time.time() - _START_TS, 1)
    if ram_pct >= 90.0 or disk_pct >= 90.0 or cpu_pct >= 95.0:
        level, label = "nguy_hiem", "Cảnh báo tải rất cao"
    elif ram_pct >= 75.0 or disk_pct >= 80.0 or cpu_pct >= 80.0:
        level, label = "canh_bao", "Tải khá cao"
    else:
        level, label = "tot", "Hoạt động ổn định"

    return {
        "muc_do": level,
        "nhan_trang_thai": label,
        "uptime_giay": uptime_sec,
        "uptime_chu": _format_uptime(uptime_sec),
        "he_dieu_hanh": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "cpu": {
            "phan_tram": cpu_pct,
            "so_luong": cpu_count,
            "load_avg": load_avg,
        },
        "ram": {
            "da_dung_mb": ram_used_mb,
            "tong_mb": ram_total_mb,
            "con_trong_mb": ram_avail_mb,
            "phan_tram": ram_pct,
            "tien_trinh_app_mb": proc_rss_mb,
        },
        "swap": {
            "da_dung_mb": swap_used_mb,
            "tong_mb": swap_total_mb,
            "phan_tram": swap_pct,
        },
        "o_dia": {
            "da_dung_gb": disk_used_gb,
            "tong_gb": disk_total_gb,
            "con_trong_gb": disk_free_gb,
            "phan_tram": disk_pct,
        },
        "db_kb": db_size_kb,
    }
