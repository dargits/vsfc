"""
F2 – Trích vấn đề nổi bật (tiêu cực) và điểm mạnh được khen (tích cực) theo từng chủ đề.

Thuật toán:
- Tách unigram và bigram trên cột `sau_tien_xu_ly` (`text_seg`), bỏ từ dừng tiếng Việt
  (`app/resources/stopwords_vi.txt`), bỏ `tên_riêng`, yêu cầu xuất hiện tối thiểu `min_count` câu (mặc định 3).
- Chấm điểm bằng **log-odds có làm trơn** (Dirichlet prior, chuẩn hóa z-score) so sánh nhóm
  (chủ đề + cảm xúc đích) với phần còn lại của tập dữ liệu đang lọc.
- Gộp các cụm trùng lặp / gần nhau (ví dụ `máy_chiếu` và `máy_chiếu mờ`) khi tập câu trùng nhau cao.
- Trả về top `top_k` (mặc định 5) cho mỗi chủ đề kèm số lượt nhắc, % trên số câu cùng cảm xúc của chủ đề,
  và 3 câu tiêu biểu có xác suất cảm xúc đích cao nhất.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

import pandas as pd

from app.predictor import LABELS
from app.preprocess import NAME_TOKEN

STOPWORDS_PATH = Path(__file__).resolve().parent.parent / "resources" / "stopwords_vi.txt"
NEG_LABEL = LABELS["cam_xuc"][0]
POS_LABEL = LABELS["cam_xuc"][2]

_VALID_TOKEN_RE = re.compile(r"[a-zA-ZÀ-ỹđĐ]")


@lru_cache(maxsize=1)
def load_stopwords(path: str = str(STOPWORDS_PATH)) -> frozenset[str]:
    p = Path(path)
    words = {NAME_TOKEN}
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            w = line.strip().lower()
            if w and not w.startswith("#"):
                words.add(w)
    return frozenset(words)


def _extract_doc_terms(seg_text: str, stopwords: frozenset[str]) -> set[str]:
    """Trích tập unigram và bigram hợp lệ (theo cấp độ câu, mỗi câu tính tối đa 1 lần/cụm)."""
    raw_tokens = [t.strip().lower() for t in str(seg_text or "").split() if t.strip()]
    clean_tokens = [
        t for t in raw_tokens
        if t != NAME_TOKEN and len(t) >= 2 and _VALID_TOKEN_RE.search(t)
    ]
    terms: set[str] = set()
    for t in clean_tokens:
        if t not in stopwords:
            terms.add(t)
    for a, b in zip(clean_tokens, clean_tokens[1:]):
        if a in stopwords and b in stopwords:
            continue
        if a == b:
            continue
        terms.add(f"{a} {b}")
    return terms


def _is_subset_phrase(a: str, b: str) -> bool:
    """Kiểm tra cụm `a` có nằm gọn trong cụm `b` hoặc ngược lại (theo từ)."""
    sa = set(a.split())
    sb = set(b.split())
    return sa.issubset(sb) or sb.issubset(sa)


def _merge_similar_candidates(
    candidates: list[dict],
    term_docs: dict[str, set[int]],
    top_k: int,
) -> list[dict]:
    """
    Gộp các cụm gần nhau (ví dụ `máy_chiếu` và `máy_chiếu mờ`) để tránh lặp nội dung.
    Nếu một cụm đã chọn và cụm mới có quan hệ chứa nhau theo từ và độ phủ câu >= 60%
    (trên tập câu nhỏ hơn), giữ cụm có điểm nổi bật cao hơn (hoặc cụm bigram nếu độ phủ >= 65%).
    """
    selected: list[dict] = []
    for cand in candidates:
        c_term = cand["cum_tu"]
        c_docs = term_docs[c_term]
        merged = False
        for idx, prev in enumerate(selected):
            p_term = prev["cum_tu"]
            if not _is_subset_phrase(c_term, p_term):
                continue
            p_docs = term_docs[p_term]
            inter = len(c_docs & p_docs)
            smaller = min(len(c_docs), len(p_docs))
            if smaller > 0 and (inter / smaller) >= 0.6:
                # Nếu cụm mới là bigram cụ thể hơn và phủ >= 65% cụm unigram đã chọn -> thay bằng bigram
                if len(c_term.split()) > len(p_term.split()) and len(p_docs) > 0 and (inter / len(p_docs)) >= 0.65:
                    selected[idx] = cand
                merged = True
                break
        if not merged:
            selected.append(cand)
            if len(selected) >= top_k:
                break
    return selected


def _mine_for_sentiment(
    units: pd.DataFrame,
    sentiment_label: str,
    prob_col: str,
    stopwords: frozenset[str],
    min_count: int = 3,
    top_k: int = 5,
    max_examples: int = 3,
) -> dict[str, list[dict]]:
    """Trích top vấn đề hoặc điểm mạnh cho từng chủ đề trong `LABELS['chu_de']`."""
    results: dict[str, list[dict]] = {cd: [] for cd in LABELS["chu_de"]}
    if units.empty:
        return results

    records = units.to_dict("records")
    doc_terms_list = [_extract_doc_terms(r.get("sau_tien_xu_ly", ""), stopwords) for r in records]
    total_counts: Counter[str] = Counter()
    for ts in doc_terms_list:
        total_counts.update(ts)
    total_all = sum(total_counts.values())

    for topic in LABELS["chu_de"]:
        target_indices = [
            i for i, r in enumerate(records)
            if r.get("chu_de") == topic and r.get("cam_xuc") == sentiment_label
        ]
        n_target_docs = len(target_indices)
        if n_target_docs < min_count:
            results[topic] = []
            continue

        target_counts: Counter[str] = Counter()
        term_docs: dict[str, set[int]] = {}
        for i in target_indices:
            for t in doc_terms_list[i]:
                target_counts[t] += 1
                term_docs.setdefault(t, set()).add(i)

        bg_counts: Counter[str] = Counter()
        for t, tot in total_counts.items():
            rem = tot - target_counts.get(t, 0)
            if rem > 0:
                bg_counts[t] = rem

        n_i = sum(target_counts.values())
        n_j = sum(bg_counts.values())
        vocab_size = max(1, len(total_counts))
        alpha_0 = float(vocab_size) + 0.05 * float(total_all)

        candidates: list[dict] = []
        for term, y_i in target_counts.items():
            if y_i < min_count:
                continue
            y_j = bg_counts.get(term, 0)
            alpha_w = 1.0 + 0.05 * float(total_counts[term])

            if n_j > 0:
                p_i = (y_i + alpha_w) / max(1e-9, (n_i + alpha_0 - y_i - alpha_w))
                p_j = (y_j + alpha_w) / max(1e-9, (n_j + alpha_0 - y_j - alpha_w))
                delta = math.log(p_i) - math.log(p_j)
                var = (1.0 / (y_i + alpha_w)) + (1.0 / (y_j + alpha_w))
                z_score = delta / math.sqrt(var)
            else:
                # Khi bộ lọc chỉ còn đúng 1 nhóm (không có nền đối chứng), xếp theo tần suất
                z_score = float(y_i)

            candidates.append({
                "cum_tu": term,
                "hien_thi": term.replace("_", " "),
                "so_luot_nhac": int(y_i),
                "ti_le_phan_tram": round((y_i / n_target_docs) * 100.0, 1),
                "diem_noi_bat": round(float(z_score), 3),
            })

        candidates.sort(key=lambda c: (-c["diem_noi_bat"], -c["so_luot_nhac"], c["cum_tu"]))
        merged = _merge_similar_candidates(candidates, term_docs, top_k=top_k)

        # Gắn tối đa 3 câu tiêu biểu (xác suất cảm xúc đích cao nhất, không trùng lặp câu)
        for item in merged:
            doc_ids = sorted(
                term_docs[item["cum_tu"]],
                key=lambda idx: (
                    -float(records[idx].get(prob_col, records[idx].get("cam_xuc_do_tin_cay", 0.0))),
                    records[idx].get("y_kien", ""),
                ),
            )
            examples: list[dict] = []
            seen_texts: set[str] = set()
            for idx in doc_ids:
                txt = str(records[idx].get("y_kien", "")).strip()
                if not txt or txt in seen_texts:
                    continue
                seen_texts.add(txt)
                examples.append({
                    "y_kien": txt,
                    "xac_suat": round(float(records[idx].get(prob_col, records[idx].get("cam_xuc_do_tin_cay", 0.0))), 4),
                    "giang_vien": records[idx].get("giang_vien", ""),
                    "hoc_phan": records[idx].get("hoc_phan", ""),
                    "hoc_ky": records[idx].get("hoc_ky", ""),
                })
                if len(examples) >= max_examples:
                    break
            item["cau_tieu_bieu"] = examples

        results[topic] = merged

    return results


def mine_issues_and_strengths(
    units: pd.DataFrame,
    min_count: int = 3,
    top_k: int = 5,
    max_examples: int = 3,
    stopwords: frozenset[str] | None = None,
) -> dict:
    """
    Trích top vấn đề nổi bật (từ câu Tiêu cực) và điểm mạnh được khen (từ câu Tích cực)
    theo từng chủ đề trên tập dữ liệu đã lọc `units`.
    """
    sw = stopwords if stopwords is not None else load_stopwords()
    van_de = _mine_for_sentiment(
        units,
        sentiment_label=NEG_LABEL,
        prob_col="cam_xuc_tieu_cuc",
        stopwords=sw,
        min_count=min_count,
        top_k=top_k,
        max_examples=max_examples,
    )
    diem_manh = _mine_for_sentiment(
        units,
        sentiment_label=POS_LABEL,
        prob_col="cam_xuc_tich_cuc",
        stopwords=sw,
        min_count=min_count,
        top_k=top_k,
        max_examples=max_examples,
    )
    return {
        "van_de_noi_bat": van_de,
        "diem_manh": diem_manh,
        "nguong_toi_thieu": min_count,
        "so_y_kien_xet": int(len(units)),
    }
