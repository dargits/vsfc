"""
Nạp mô hình và dự đoán cảm xúc, chủ đề cho câu phản hồi.

Thứ tự ưu tiên cho mỗi bài toán (có thể ép bằng biến môi trường MODEL_CAM_XUC / MODEL_CHU_DE = phobert | svm):
  1. PhoBERT đã tinh chỉnh: models/phobert_<bai_toan>/
  2. SVM + TF-IDF:          models/svm_<bai_toan>.joblib
"""
import os
from pathlib import Path

import numpy as np

from . import preprocess as P

LABELS = {
    "cam_xuc": ["Tiêu cực", "Trung tính", "Tích cực"],
    "chu_de": ["Giảng viên", "Chương trình đào tạo", "Cơ sở vật chất", "Khác"],
}
MAX_LEN = 96


def _softmax(z):
    z = np.asarray(z, dtype=float)
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


class _PhoBERT:
    kind = "PhoBERT"

    def __init__(self, path: Path):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.torch = torch
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        torch.set_num_threads(max(1, os.cpu_count() or 1))
        self.tok = AutoTokenizer.from_pretrained(path)
        self.model = AutoModelForSequenceClassification.from_pretrained(path).to(self.device).eval()

    def proba(self, texts, batch_size=32):
        out = []
        for i in range(0, len(texts), batch_size):
            enc = self.tok(texts[i:i + batch_size], truncation=True, max_length=MAX_LEN,
                           padding=True, return_tensors="pt").to(self.device)
            with self.torch.no_grad():
                out.append(self.model(**enc).logits.float().softmax(-1).cpu().numpy())
        return np.concatenate(out) if out else np.zeros((0, 1))


class _SVM:
    kind = "SVM + TF-IDF"

    def __init__(self, path: Path):
        import joblib

        self.model = joblib.load(path)

    def proba(self, texts, batch_size=None):
        # LinearSVC không có xác suất: dùng softmax của điểm quyết định làm độ tin cậy ước lượng
        return _softmax(self.model.decision_function(texts))


class Predictor:
    def __init__(self, models_dir=None):
        self.dir = Path(models_dir or os.environ.get("MODELS_DIR", Path(__file__).resolve().parent.parent / "models"))
        self.models = {}
        for task in LABELS:
            self.models[task] = self._load(task)

    def _load(self, task):
        want = os.environ.get(f"MODEL_{task.upper()}", "").lower()
        pho, svm = self.dir / f"phobert_{task}", self.dir / f"svm_{task}.joblib"
        order = [("phobert", pho), ("svm", svm)]
        if want == "svm":
            order.reverse()
        for kind, path in order:
            if path.exists():
                return _PhoBERT(path) if kind == "phobert" else _SVM(path)
        raise FileNotFoundError(f"Không tìm thấy mô hình cho '{task}' trong {self.dir} "
                                f"(cần thư mục phobert_{task}/ hoặc tệp svm_{task}.joblib)")

    def info(self):
        return {t: m.kind for t, m in self.models.items()}

    def predict(self, sentences):
        """Trả về danh sách kết quả, mỗi phần tử ứng với một câu đầu vào."""
        segs = [P.preprocess(s) for s in sentences]
        result = [{"cau": s, "sau_tien_xu_ly": g} for s, g in zip(sentences, segs)]
        for task, model in self.models.items():
            pr = model.proba(segs)
            for r, p in zip(result, pr):
                k = int(np.argmax(p))
                r[task] = LABELS[task][k]
                r[f"{task}_xac_suat"] = {LABELS[task][j]: round(float(v), 4) for j, v in enumerate(p)}
        return result
