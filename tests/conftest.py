"""
Nếu biến MODELS_DIR chưa trỏ tới mô hình thật, tạo nhanh hai mô hình SVM nhỏ
(huấn luyện trên vài câu mẫu) để kiểm thử API mà không cần tải mô hình 1 GB.
Kiểm thử ở đây kiểm tra hành vi của API, không kiểm tra độ chính xác của mô hình.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# Tắt rate limit mặc định cho các test chức năng (test_security.py sẽ bật lại để kiểm tra 429)
os.environ.setdefault("RATE_LIMIT_DISABLED", "1")
os.environ.setdefault("GFORMS_AUTOSYNC_DISABLED", "1")


def _has_models(d):
    d = Path(d)
    return all((d / f"svm_{t}.joblib").exists() or (d / f"phobert_{t}" / "config.json").exists()
               for t in ("cam_xuc", "chu_de"))


if not _has_models(os.environ.get("MODELS_DIR", ROOT / "models")):
    import joblib
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.pipeline import Pipeline
    from sklearn.svm import LinearSVC

    from app.preprocess import preprocess

    mau = [  # (câu, cảm xúc, chủ đề)
        ("thầy dạy rất nhiệt tình dễ hiểu", 2, 0), ("cô giảng hay tận tâm", 2, 0), ("giảng viên dạy chán", 0, 0),
        ("thầy hay đi muộn", 0, 0), ("cô dạy thay hai buổi", 1, 0), ("môn học quá nặng", 0, 1),
        ("chương trình cập nhật hữu ích", 2, 1), ("môn này có ba tín chỉ", 1, 1), ("đề thi quá dài", 0, 1),
        ("phòng học nóng máy chiếu hỏng", 0, 2), ("thư viện mới đẹp", 2, 2), ("wifi trường rất chậm", 0, 2),
        ("phòng học ở tầng hai", 1, 2), ("không có ý kiến gì thêm", 1, 3), ("câu lạc bộ sôi nổi", 2, 3),
        ("thủ tục rườm rà", 0, 3),
    ]
    X = [preprocess(c) for c, _, _ in mau]
    tmp = Path(tempfile.mkdtemp(prefix="models_test_"))
    for k, task in ((1, "cam_xuc"), (2, "chu_de")):
        m = Pipeline([("tfidf", TfidfVectorizer(token_pattern=r"\S+")), ("svm", LinearSVC())])
        m.fit(X, [row[k] for row in mau])
        joblib.dump(m, tmp / f"svm_{task}.joblib")
    os.environ["MODELS_DIR"] = str(tmp)
