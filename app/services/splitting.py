"""
F3 – Tách câu nhiều ý theo quy tắc ngôn ngữ tiếng Việt và phân loại từng vế.

Quy tắc:
- Tách theo dấu `;` và các liên từ tương phản: `nhưng mà`, `tuy nhiên`, `nhưng`, `song`, `tuy ... nhưng`, `còn`.
- Với dấu phẩy `,`, chỉ tách khi cả hai vế đều có ít nhất 3 từ.
- Không tách khi một trong hai vế quá ngắn (< 2 từ đối với liên từ / `;`, < 3 từ đối với `,`).
- Nếu câu tách được từ 2 vế trở lên và các vế khác nhau về cảm xúc hoặc chủ đề,
  đánh dấu câu là `nhieu_y = True` và trả về danh sách các ý.
"""
from __future__ import annotations

import re
from typing import Callable, Sequence

_WORD_RE = re.compile(r"[0-9A-Za-zÀ-ỹđĐ]+")
_SPACE_RE = re.compile(r"\s+")

# Liên từ tương phản (ưu tiên cụm dài trước)
_CONTRAST_RE = re.compile(
    r"(?:[,;\-–—]\s*)?"
    r"\b(?:nhưng\s+mà|tuy\s+nhiên|nhưng|song|"
    r"(?<!không\s)(?<!vẫn\s)(?<!chưa\s)(?<!đang\s)(?<!chỉ\s)còn(?!\s+(?:lại|nữa)\b))"
    r"\b(?:\s*[,;:\-–—])?",
    flags=re.IGNORECASE,
)

_LEADING_TUY_RE = re.compile(r"^(?:tuy\s+rằng|tuy\s+là|tuy|mặc\s+dù|dù\s+cho|dù)\s+", flags=re.IGNORECASE)
_TRIM_PUNCT_RE = re.compile(r"^[\s,;:.\-–—]+|[\s,;:.\-–—]+$")

MIN_WORDS_CONJ = 2
MIN_WORDS_COMMA = 3


def word_count(text: str) -> int:
    """Đếm số từ (chữ cái hoặc chữ số) trong một đoạn văn bản."""
    return len(_WORD_RE.findall(text or ""))


def _clean_clause(text: str) -> str:
    text = _SPACE_RE.sub(" ", (text or "").strip())
    return _TRIM_PUNCT_RE.sub("", text).strip()


def _split_by_pattern(clause: str, pattern: re.Pattern, min_words: int, strip_tuy: bool = False) -> list[str]:
    """Tách đệ quy theo mẫu regex, chỉ tách khi cả hai vế đủ số từ tối thiểu."""
    for m in pattern.finditer(clause):
        left = _clean_clause(clause[: m.start()])
        right = _clean_clause(clause[m.end() :])
        if strip_tuy and left:
            left_stripped = _clean_clause(_LEADING_TUY_RE.sub("", left))
            if word_count(left_stripped) >= min_words:
                left = left_stripped
        if word_count(left) >= min_words and word_count(right) >= min_words:
            return [left] + _split_by_pattern(right, pattern, min_words, strip_tuy=strip_tuy)
    return [clause]


def _split_by_semicolon(text: str) -> list[str]:
    return _split_by_pattern(text, re.compile(r"\s*;\s*"), MIN_WORDS_CONJ, strip_tuy=False)


def _split_by_contrast(text: str) -> list[str]:
    return _split_by_pattern(text, _CONTRAST_RE, MIN_WORDS_CONJ, strip_tuy=True)


def _split_by_comma(text: str) -> list[str]:
    return _split_by_pattern(text, re.compile(r"\s*,\s*"), MIN_WORDS_COMMA, strip_tuy=False)


def split_clauses(text: str) -> list[str]:
    """
    Tách câu phản hồi tiếng Việt thành danh sách các vế.
    Trả về danh sách gồm 1 phần tử nếu câu không cần tách (hoặc danh sách rỗng nếu đầu vào rỗng).
    """
    cleaned = _SPACE_RE.sub(" ", (text or "").strip())
    if not cleaned:
        return []
    if word_count(cleaned) < MIN_WORDS_CONJ * 2:
        return [cleaned]

    parts: list[str] = []
    for s1 in _split_by_semicolon(cleaned):
        for s2 in _split_by_contrast(s1):
            for s3 in _split_by_comma(s2):
                c = _clean_clause(s3)
                if c:
                    parts.append(c)

    if len(parts) <= 1:
        return [cleaned]
    return parts


def _is_multi_idea(preds: Sequence[dict]) -> bool:
    if len(preds) < 2:
        return False
    sentiments = {p["cam_xuc"] for p in preds}
    topics = {p["chu_de"] for p in preds}
    return len(sentiments) > 1 or len(topics) > 1


def _format_clause_pred(clause: str, pred: dict) -> dict:
    return {
        "van_ban": clause,
        "sau_tien_xu_ly": pred.get("sau_tien_xu_ly", ""),
        "cam_xuc": pred["cam_xuc"],
        "cam_xuc_xac_suat": pred.get("cam_xuc_xac_suat", {}),
        "chu_de": pred["chu_de"],
        "chu_de_xac_suat": pred.get("chu_de_xac_suat", {}),
    }


def analyze_clauses(text: str, predict_fn: Callable[[list[str]], list[dict]]) -> dict:
    """
    Tách câu và phân loại từng vế bằng `predict_fn`.
    Trả về `{"nhieu_y": bool, "cac_y": list[dict]}`.
    """
    clauses = split_clauses(text)
    if len(clauses) <= 1:
        return {"nhieu_y": False, "cac_y": []}
    preds = predict_fn(clauses)
    if not _is_multi_idea(preds):
        return {"nhieu_y": False, "cac_y": []}
    return {
        "nhieu_y": True,
        "cac_y": [_format_clause_pred(c, p) for c, p in zip(clauses, preds)],
    }


def analyze_clauses_batch(
    texts: Sequence[str],
    predict_fn: Callable[[list[str]], list[dict]],
) -> list[dict]:
    """
    Tách và phân loại nhiều câu theo lô để giảm số lần gọi mô hình.
    Trả về danh sách cùng độ dài với `texts`, mỗi phần tử là `{"nhieu_y": bool, "cac_y": list[dict]}`.
    """
    results = [{"nhieu_y": False, "cac_y": []} for _ in texts]
    all_clauses: list[str] = []
    spans: list[tuple[int, int, int]] = []  # (row_idx, start, end)

    for idx, text in enumerate(texts):
        clauses = split_clauses(text)
        if len(clauses) > 1:
            start = len(all_clauses)
            all_clauses.extend(clauses)
            spans.append((idx, start, len(all_clauses)))

    if not all_clauses:
        return results

    all_preds = predict_fn(all_clauses)
    for row_idx, start, end in spans:
        sub_clauses = all_clauses[start:end]
        sub_preds = all_preds[start:end]
        if _is_multi_idea(sub_preds):
            results[row_idx] = {
                "nhieu_y": True,
                "cac_y": [_format_clause_pred(c, p) for c, p in zip(sub_clauses, sub_preds)],
            }
    return results
