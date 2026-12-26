"""
Quản lý tập trung mọi đường dẫn lưu trữ bền vững dưới một thư mục gốc `DATA_DIR`
(mặc định `./storage`, trong Docker mount `./storage:/srv/storage`).

Mọi nơi ứng dụng ghi dữ liệu:
1. `<DATA_DIR>/analyses/<id>/` : phiên phân tích (`meta.json`, `rows.csv`, `clauses.json`).
2. `<DATA_DIR>/vsfc.db`        : CSDL SQLite (người dùng, vai trò, biểu mẫu, câu hỏi, câu trả lời, lịch sử).
3. `<DATA_DIR>/corrections.csv`: bản sửa nhãn từ hàng đợi duyệt.
4. `<DATA_DIR>/system_config.json`: cấu hình hệ thống do Admin lưu.
"""
from __future__ import annotations

import os
from pathlib import Path


def get_data_dir() -> Path:
    return Path(os.environ.get("DATA_DIR", "./storage"))


def get_results_dir() -> Path:
    explicit = os.environ.get("RESULTS_DIR", "").strip()
    if explicit:
        return Path(explicit)
    return get_data_dir() / "analyses"


def get_db_file() -> Path:
    explicit = os.environ.get("DB_PATH", "").strip()
    if explicit:
        return Path(explicit)
    return get_data_dir() / "vsfc.db"


def get_corrections_file() -> Path:
    explicit = os.environ.get("CORRECTIONS_PATH", "").strip()
    if explicit:
        return Path(explicit)
    return get_data_dir() / "corrections.csv"


def get_system_config_file() -> Path:
    explicit = os.environ.get("SYSTEM_CONFIG_PATH", "").strip()
    if explicit:
        return Path(explicit)
    return get_data_dir() / "system_config.json"


def storage_inventory() -> dict[str, str]:
    """Liệt kê toàn bộ vị trí lưu trữ bền vững của ứng dụng."""
    return {
        "data_dir": str(get_data_dir()),
        "analyses_dir": str(get_results_dir()),
        "database_sqlite": str(get_db_file()),
        "corrections_csv": str(get_corrections_file()),
        "system_config_json": str(get_system_config_file()),
    }
