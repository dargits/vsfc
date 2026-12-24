"""
F4 – Giải thích dự đoán bằng phương pháp occlusion trên các từ đã tách.

- Lần lượt bỏ từng từ trong văn bản đã qua tiền xử lý (`preprocess`), đo mức thay đổi
  xác suất của lớp được dự đoán: `muc_do = P_gốc(lớp) - P_bỏ_từ(lớp)`.
  Giá trị dương nghĩa là từ đó đẩy dự đoán về nhãn hiện tại; giá trị âm nghĩa là chống lại.
- Chạy theo lô (batch) trên cả PhoBERT và SVM.
- Giới hạn tối đa 40 từ đầu tiên để đảm bảo thời gian phản hồi trên CPU; báo cờ `da_cat`
  khi câu dài hơn 40 từ.
"""
from __future__ import annotations

import numpy as np

from app import preprocess as P
from app.predictor import LABELS

MAX_EXPLAIN_WORDS = 40


def explain_task(
    seg_text: str,
    predictor,
    task: str = "cam_xuc",
    max_words: int = MAX_EXPLAIN_WORDS,
    batch_size: int = 32,
) -> dict:
    """
    Tính điểm occlusion cho từng từ đã tách đối với một bài toán (`cam_xuc` hoặc `chu_de`).
    Trả về:
        {
            "nhan": str,
            "xac_suat": float,
            "giai_thich": [{"tu": str, "muc_do": float}, ...],
            "da_cat": bool,
            "so_tu_goc": int,
        }
    """
    tokens_all = [t for t in (seg_text or "").split() if t]
    so_tu_goc = len(tokens_all)
    da_cat = so_tu_goc > max_words
    tokens = tokens_all[:max_words]

    if not tokens:
        return {
            "nhan": "",
            "xac_suat": 0.0,
            "giai_thich": [],
            "da_cat": False,
            "so_tu_goc": 0,
        }

    base_text = " ".join(tokens)
    variants = [
        " ".join(tokens[:i] + tokens[i + 1 :]) if len(tokens) > 1 else ""
        for i in range(len(tokens))
    ]
    probs = predictor.proba_segmented(task, [base_text] + variants, batch_size=batch_size)
    base_prob = probs[0]
    pred_idx = int(np.argmax(base_prob))
    base_score = float(base_prob[pred_idx])

    items = []
    for i, tok in enumerate(tokens):
        occ_score = float(probs[i + 1][pred_idx])
        delta = round(base_score - occ_score, 4)
        items.append({"tu": tok, "muc_do": delta})

    return {
        "nhan": LABELS[task][pred_idx],
        "xac_suat": round(base_score, 4),
        "giai_thich": items,
        "da_cat": da_cat,
        "so_tu_goc": so_tu_goc,
    }


def explain_sentence(
    text: str,
    predictor,
    seg_text: str | None = None,
    max_words: int = MAX_EXPLAIN_WORDS,
    batch_size: int = 32,
) -> dict:
    """
    Giải thích cả cảm xúc và chủ đề cho một câu phản hồi.
    Trả về dict gồm `giai_thich` (cảm xúc), `giai_thich_chu_de` (chủ đề),
    `da_cat`, `so_tu_goc`, và thông báo cắt (nếu có).
    """
    seg = seg_text if seg_text is not None else P.preprocess(text)
    cx = explain_task(seg, predictor, task="cam_xuc", max_words=max_words, batch_size=batch_size)
    cd = explain_task(seg, predictor, task="chu_de", max_words=max_words, batch_size=batch_size)
    canh_bao = None
    if cx["da_cat"]:
        canh_bao = (
            f"Giải thích chỉ xét {max_words} từ đầu tiên "
            f"(câu sau tách từ có {cx['so_tu_goc']} từ)."
        )
    return {
        "giai_thich": cx["giai_thich"],
        "giai_thich_chu_de": cd["giai_thich"],
        "da_cat": cx["da_cat"],
        "so_tu_goc": cx["so_tu_goc"],
        "canh_bao_cat": canh_bao,
    }
