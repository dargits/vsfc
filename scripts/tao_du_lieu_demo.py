"""
F6 – Sinh dữ liệu minh họa (~1.500 dòng) phục vụ buổi bảo vệ đồ án.

- Nếu có `data/test_clean.csv` (UIT-VSFC) thì lấy câu từ đó; nếu không có thì dùng
  `data/tu_soan_100_chot.csv` kèm biến đổi nhẹ.
- Cố định seed để tái lập hoàn toàn.
- Cố ý tạo các xu hướng rõ ràng cho dashboard:
  1. Học phần "Học phần Mạng máy tính" (GV A04) có tỉ lệ tiêu cực tăng mạnh ở HK1 2025-2026
     (kích hoạt cả cảnh báo tỉ lệ tiêu cực cao và cảnh báo tăng đột biến theo học kỳ).
  2. GV A01 (Học phần CSDL) được sinh viên khen nhiều (tỉ lệ tích cực cao).
  3. Nhóm Cơ sở vật chất lặp lại rõ các vấn đề (máy chiếu mờ, phòng học nóng, wifi chậm).
  4. Có ~12% câu nhiều ý (F3) và 1 giảng viên (GV A10) chỉ có 6 ý kiến để minh họa ngưỡng MIN_N.
- Ghi rõ "Dữ liệu minh họa – không phải khảo sát thật" trong tệp.

Chạy:
    python scripts/tao_du_lieu_demo.py
"""
from __future__ import annotations

import random
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
UIT_TEST_CLEAN = ROOT / "data" / "test_clean.csv"
TU_SOAN_PATH = ROOT / "data" / "tu_soan_100_chot.csv"
DEFAULT_OUT = ROOT / "outputs" / "du_lieu_minh_hoa.csv"
DEMO_NOTE = "Dữ liệu minh họa – không phải khảo sát thật"

SEMESTERS = ["HK1 2024-2025", "HK2 2024-2025", "HK1 2025-2026"]

# (giang_vien, hoc_phan, khoa, base_neg_prob, base_pos_prob)
PROFILES = [
    ("GV A01", "Học phần CSDL", "Khoa Hệ thống Thông tin", 0.08, 0.84),
    ("GV A02", "Học phần Lập trình Web", "Khoa Kỹ thuật Phần mềm", 0.22, 0.62),
    ("GV A03", "Học phần Trí tuệ nhân tạo", "Khoa CNTT", 0.25, 0.58),
    ("GV A04", "Học phần Mạng máy tính", "Khoa CNTT", 0.22, 0.60),  # tăng mạnh ở HK1 2025-2026
    ("GV A05", "Học phần Hệ điều hành", "Khoa CNTT", 0.35, 0.45),
    ("GV A06", "Học phần Kỹ thuật phần mềm", "Khoa Kỹ thuật Phần mềm", 0.18, 0.68),
    ("GV A07", "Học phần CSDL", "Khoa Hệ thống Thông tin", 0.28, 0.55),
    ("GV A08", "Học phần Lập trình Web", "Khoa Kỹ thuật Phần mềm", 0.46, 0.38),  # tiêu cực cao
    ("GV A09", "Học phần Hệ điều hành", "Khoa Hệ thống Thông tin", 0.24, 0.56),
]

SUFFIX_VARIANTS = [
    "",
    ", mong nhà trường lưu ý",
    " trong học kỳ này",
    " nói chung là vậy",
    ", em xin góp ý thêm",
]

MULTI_IDEA_POOL = [
    "thầy dạy rất nhiệt tình nhưng phòng học nóng quá",
    "môn học hay, tuy nhiên đề thi quá dài làm không kịp",
    "cô giảng bài dễ hiểu nhưng máy chiếu mờ không nhìn rõ",
    "nội dung thực hành bổ ích, còn wifi phòng máy rất chậm",
    "giảng viên tận tâm hỗ trợ sinh viên; phòng học lại hơi chật và nóng",
    "tuy bài tập khá nặng nhưng thầy sửa bài rất kỹ và dễ hiểu",
]

FALLBACK_POOL = {
    0: [  # Tiêu cực
        "máy chiếu phòng học quá mờ không nhìn thấy chữ",
        "phòng học rất nóng điều hòa hỏng suốt cả buổi",
        "wifi phòng máy quá chậm không tải được bài tập",
        "đề thi quá dài và khó so với thời gian làm bài",
        "giảng viên giảng hơi nhanh em theo không kịp",
        "slide bài giảng sơ sài toàn chữ đọc rất chán",
        "máy chiếu bị mờ và âm thanh loa bị rè",
        "phòng thực hành nhiều máy hỏng không chạy được",
    ],
    1: [  # Trung tính
        "môn học có ba tín chỉ học vào sáng thứ hai",
        "lớp điểm danh bằng ứng dụng mỗi buổi học",
        "tuần sau lớp học bù vào chiều thứ bảy",
        "không có ý kiến gì thêm về học phần này",
        "phòng học nằm ở tầng hai nhà giảng đường",
    ],
    2: [  # Tích cực
        "thầy dạy rất nhiệt tình và giải thích dễ hiểu",
        "cô giảng bài tận tâm luôn lấy ví dụ thực tế",
        "giảng viên nhiệt tình hỗ trợ giải đáp thắc mắc cho sinh viên",
        "chương trình học cập nhật hữu ích sát với thực tế đi làm",
        "thư viện mới sửa rất đẹp sạch sẽ và yên tĩnh",
        "thầy chấm bài nhanh có nhận xét chi tiết từng bài",
    ],
}


def _load_sentence_pools() -> dict[int, list[str]]:
    pools: dict[int, list[str]] = {0: list(FALLBACK_POOL[0]), 1: list(FALLBACK_POOL[1]), 2: list(FALLBACK_POOL[2])}

    if UIT_TEST_CLEAN.exists():
        try:
            df = pd.read_csv(UIT_TEST_CLEAN, encoding="utf-8-sig")
            text_col = next((c for c in ("sentence", "text", "y_kien", "cau_phan_hoi") if c in df.columns), None)
            sent_col = next((c for c in ("sentiment", "cam_xuc", "label") if c in df.columns), None)
            if text_col and sent_col:
                for _, row in df.iterrows():
                    try:
                        s = int(row[sent_col])
                    except Exception:
                        continue
                    txt = str(row[text_col]).strip()
                    if s in pools and len(txt) >= 8:
                        pools[s].append(txt)
                return pools
        except Exception:
            pass

    if TU_SOAN_PATH.exists():
        try:
            df = pd.read_csv(TU_SOAN_PATH, encoding="utf-8-sig")
            text_col = "cau_phan_hoi"
            sent_col = next((c for c in df.columns if c.startswith("cam_xuc_chot")), None)
            if text_col in df.columns and sent_col:
                for _, row in df.iterrows():
                    try:
                        s = int(row[sent_col])
                    except Exception:
                        continue
                    txt = str(row[text_col]).strip()
                    if s in pools and len(txt) >= 5:
                        pools[s].append(txt)
        except Exception:
            pass
    return pools


def tao_du_lieu_demo(n_rows: int = 1500, seed: int = 2025) -> pd.DataFrame:
    """Tạo DataFrame dữ liệu minh họa ~1.500 dòng với seed cố định."""
    rng = random.Random(seed)
    pools = _load_sentence_pools()
    records: list[dict] = []

    # 6 dòng cho GV A10 (< MIN_N = 10) để minh họa quy tắc "Chưa đủ dữ liệu"
    n_small = min(6, n_rows)
    for i in range(n_small):
        txt = rng.choice(pools[0 if i < 4 else 2])
        records.append({
            "stt": len(records) + 1,
            "y_kien": txt,
            "giang_vien": "GV A10",
            "hoc_phan": "Học phần Chuyên đề mới",
            "khoa": "Khoa CNTT",
            "hoc_ky": SEMESTERS[-1],
            "ghi_chu": DEMO_NOTE,
        })

    remaining = n_rows - len(records)
    for _ in range(remaining):
        gv, hp, khoa, neg_p, pos_p = rng.choice(PROFILES)
        sem = rng.choice(SEMESTERS)

        # Xu hướng cố ý: Học phần Mạng máy tính (GV A04) tiêu cực tăng mạnh ở HK1 2025-2026
        if gv == "GV A04" and sem == "HK1 2025-2026":
            neg_p, pos_p = 0.66, 0.22
        elif gv == "GV A04" and sem == "HK2 2024-2025":
            neg_p, pos_p = 0.20, 0.65

        # ~12% câu nhiều ý
        if rng.random() < 0.12:
            txt = rng.choice(MULTI_IDEA_POOL)
        else:
            u = rng.random()
            if u < neg_p:
                sent = 0
            elif u < neg_p + pos_p:
                sent = 2
            else:
                sent = 1
            base = rng.choice(pools[sent])
            # Biến đổi nhẹ khi lấy từ tập nhỏ
            suffix = rng.choice(SUFFIX_VARIANTS) if rng.random() < 0.35 else ""
            txt = f"{base}{suffix}".strip()

        records.append({
            "stt": len(records) + 1,
            "y_kien": txt,
            "giang_vien": gv,
            "hoc_phan": hp,
            "khoa": khoa,
            "hoc_ky": sem,
            "ghi_chu": DEMO_NOTE,
        })

    return pd.DataFrame(records)


def main() -> None:
    DEFAULT_OUT.parent.mkdir(parents=True, exist_ok=True)
    df = tao_du_lieu_demo(n_rows=1500, seed=2025)
    df.to_csv(DEFAULT_OUT, index=False, encoding="utf-8-sig")
    print(f"Đã tạo {len(df)} dòng dữ liệu minh họa tại: {DEFAULT_OUT}")
    print(f"Ghi chú: {DEMO_NOTE}")


if __name__ == "__main__":
    main()
