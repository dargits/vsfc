"""Kiểm thử Việc 1 – Lưu trữ bền vững: mọi vị trí ghi dữ liệu đều nằm dưới DATA_DIR."""
from pathlib import Path

from app.services.analysis import AnalysisStore
from app.services.config_store import save_runtime_config
from app.services.db import init_db
from app.services.review import save_correction
from app.services.storage import (
    get_corrections_file,
    get_db_file,
    get_results_dir,
    get_system_config_file,
    storage_inventory,
)


def test_tat_ca_duong_dan_nam_duoi_data_dir(tmp_path, monkeypatch):
    base = tmp_path / "storage_test"
    monkeypatch.setenv("DATA_DIR", str(base))
    for k in ("RESULTS_DIR", "DB_PATH", "CORRECTIONS_PATH", "SYSTEM_CONFIG_PATH"):
        monkeypatch.delenv(k, raising=False)

    assert get_results_dir() == base / "analyses"
    assert get_db_file() == base / "vsfc.db"
    assert get_corrections_file() == base / "corrections.csv"
    assert get_system_config_file() == base / "system_config.json"

    # Kiểm tra ghi thực tế đều rơi vào trong DATA_DIR
    init_db()
    assert (base / "vsfc.db").exists()

    save_runtime_config({"min_n": 11})
    assert (base / "system_config.json").exists()

    save_correction(
        y_kien="phòng học nóng",
        cam_xuc_mo_hinh="Trung tính",
        chu_de_mo_hinh="Khác",
        cam_xuc_sua="Tiêu cực",
        chu_de_sua="Cơ sở vật chất",
    )
    assert (base / "corrections.csv").exists()

    store = AnalysisStore()
    assert store.results_dir == base / "analyses"

    inv = storage_inventory()
    for key in ("analyses_dir", "database_sqlite", "corrections_csv", "system_config_json"):
        assert str(base) in inv[key]

    # Script sao lưu tồn tại
    assert Path("scripts/sao_luu.sh").exists()
