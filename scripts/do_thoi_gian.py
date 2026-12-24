"""
Đo thời gian xử lý theo yêu cầu PCN2: ≤ 3 giây/câu; tệp 1.000 câu ≤ 5 phút (chạy CPU).
Chạy:  python scripts/do_thoi_gian.py
"""
import io
import os
import platform
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

CAU = ["thầy dạy rất nhiệt tình, dễ hiểu", "phòng học nóng quá, máy chiếu thì mờ", "môn này có 3 tín chỉ",
       "cô dạy không nhiệt tình lắm", "gv ko sửa bài tập cho sv", "chương trình học nặng quá so với thời lượng",
       "wifi trường lag kinh khủng", "thư viện mới sửa xịn xò, ngồi học rất thích", "lịch thi thông báo muộn",
       "thầy hướng dẫn đồ án rất kỹ"]

with TestClient(app) as c:
    info = c.get("/health").json()["mo_hinh"]
    c.post("/predict", json={"text": "khởi động"})          # lần đầu chậm hơn do nạp thư viện
    t = []
    for k in range(30):
        t0 = time.perf_counter(); c.post("/predict", json={"text": CAU[k % len(CAU)]}); t.append(time.perf_counter() - t0)
    import random
    random.seed(42)
    A = ["thầy", "cô", "giảng viên", "môn học", "phòng học", "máy chiếu", "chương trình", "thư viện", "wifi", "bài tập"]
    B = ["rất", "khá", "hơi", "không", "chưa", "quá"]
    C_ = ["nhiệt tình", "dễ hiểu", "nóng", "cũ", "nặng", "hay", "chậm", "tận tâm", "khó", "hữu ích", "lag", "sạch sẽ"]
    D = ["", ", em mong được cải thiện", " nên sinh viên rất thích", " trong học kỳ này", ", cần xem lại", " so với năm trước"]
    rows = [f"{random.choice(A)} {random.choice(B)} {random.choice(C_)}{random.choice(D)}" for _ in range(1000)]
    csv = "stt,y_kien\n" + "\n".join(f"{i},\"{t}\"" for i, t in enumerate(rows))
    t0 = time.perf_counter()
    r = c.post("/predict-file", files={"file": ("1000.csv", io.BytesIO(csv.encode("utf-8")), "text/csv")}, data={"column": "y_kien"})
    t_file = time.perf_counter() - t0

print("=" * 60)
print(f"Máy: {platform.processor() or platform.machine()} | {os.cpu_count()} luồng CPU | Python {platform.python_version()}")
print(f"Mô hình: cảm xúc = {info['cam_xuc']}, chủ đề = {info['chu_de']}")
print(f"Một câu (30 lần): trung bình {statistics.mean(t)*1000:.0f} ms, chậm nhất {max(t)*1000:.0f} ms  → chỉ tiêu ≤ 3000 ms: {'ĐẠT' if max(t) <= 3 else 'CHƯA ĐẠT'}")
print(f"Tệp 1.000 câu: {t_file:.1f} giây (máy chủ báo {r.json()['thoi_gian_giay']} giây) → chỉ tiêu ≤ 300 giây: {'ĐẠT' if t_file <= 300 else 'CHƯA ĐẠT'}")
print("=" * 60)
