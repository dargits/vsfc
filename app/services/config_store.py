"""
Lưu và đọc cấu hình hệ thống động (`outputs/system_config.json`) để tài khoản Admin
có thể điều chỉnh ngưỡng phân tích, giới hạn tải tệp và danh sách email Admin ngay trên giao diện.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from app.services.storage import get_system_config_file

DEFAULT_ADMIN_EMAIL = "hwsmoew@gmail.com"
_lock = threading.Lock()


def get_config_path() -> Path:
    return get_system_config_file()


def is_demo_mode() -> bool:
    """Trả về True khi ứng dụng đang bật biến môi trường DEMO_MODE=1."""
    return os.environ.get("DEMO_MODE", "0").strip().lower() in ("1", "true", "yes")


def _env_defaults() -> dict[str, Any]:
    raw_admins = os.environ.get("ADMIN_EMAILS", DEFAULT_ADMIN_EMAIL)
    admins = [e.strip().lower() for e in raw_admins.split(",") if e.strip()]
    if DEFAULT_ADMIN_EMAIL not in admins:
        admins.insert(0, DEFAULT_ADMIN_EMAIL)
    return {
        "min_n": int(os.environ.get("MIN_N", 10)),
        "alert_neg_pct": float(os.environ.get("ALERT_NEG_PCT", 40.0)),
        "alert_delta_pp": float(os.environ.get("ALERT_DELTA_PP", 15.0)),
        "max_file_mb": float(os.environ.get("MAX_FILE_MB", 5.0)),
        "max_rows": int(os.environ.get("MAX_ROWS", 5000)),
        "max_analyses": int(os.environ.get("MAX_ANALYSES", 20)),
        "batch_size": int(os.environ.get("BATCH_SIZE", 48)),
        "review_low_conf": float(os.environ.get("NGUONG_TIN_CAY", os.environ.get("REVIEW_LOW_CONF", 0.6))),
        "review_strong_neg": float(os.environ.get("REVIEW_STRONG_NEG", 0.85)),
        "admin_emails": admins,
    }


def get_runtime_config() -> dict[str, Any]:
    """Đọc cấu hình hiện hành (ưu tiên tệp `system_config.json`, thiếu trường nào lấy từ biến môi trường)."""
    cfg = _env_defaults()
    p = get_config_path()
    if p.exists():
        try:
            saved = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                for k in cfg:
                    if k in saved and saved[k] is not None:
                        cfg[k] = saved[k]
        except Exception:
            pass
    # Luôn đảm bảo email admin gốc có trong danh sách
    admins = [str(e).strip().lower() for e in (cfg.get("admin_emails") or []) if str(e).strip()]
    if DEFAULT_ADMIN_EMAIL not in admins:
        admins.insert(0, DEFAULT_ADMIN_EMAIL)
    cfg["admin_emails"] = list(dict.fromkeys(admins))
    return cfg


def save_runtime_config(updates: dict[str, Any]) -> dict[str, Any]:
    """Kiểm tra hợp lệ và lưu cấu hình mới xuống `outputs/system_config.json`."""
    cur = get_runtime_config()
    cur.update({k: v for k, v in updates.items() if k in cur and v is not None})

    # Kiểm tra miền giá trị
    cur["min_n"] = max(1, min(500, int(cur["min_n"])))
    cur["alert_neg_pct"] = round(max(5.0, min(100.0, float(cur["alert_neg_pct"]))), 1)
    cur["alert_delta_pp"] = round(max(1.0, min(100.0, float(cur["alert_delta_pp"]))), 1)
    cur["max_file_mb"] = round(max(1.0, min(50.0, float(cur["max_file_mb"]))), 1)
    cur["max_rows"] = max(100, min(50000, int(cur["max_rows"])))
    cur["max_analyses"] = max(1, min(200, int(cur["max_analyses"])))
    cur["batch_size"] = max(8, min(128, int(cur["batch_size"])))
    cur["review_low_conf"] = round(max(0.1, min(0.95, float(cur["review_low_conf"]))), 2)
    cur["review_strong_neg"] = round(max(0.5, min(0.99, float(cur["review_strong_neg"]))), 2)

    raw_admins = cur.get("admin_emails") or []
    if isinstance(raw_admins, str):
        raw_admins = [x.strip() for x in raw_admins.split(",")]
    admins = [str(e).strip().lower() for e in raw_admins if "@" in str(e)]
    if DEFAULT_ADMIN_EMAIL not in admins:
        admins.insert(0, DEFAULT_ADMIN_EMAIL)
    cur["admin_emails"] = list(dict.fromkeys(admins))

    p = get_config_path()
    with _lock:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    return cur
