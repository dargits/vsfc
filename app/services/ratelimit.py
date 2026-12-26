"""
Giới hạn tần suất yêu cầu theo IP trong bộ nhớ (sliding window 60 giây, thread-safe,
không cần Redis hay dịch vụ ngoài).
"""
from __future__ import annotations

import os
import threading
import time
from collections import deque

from fastapi import HTTPException, Request

WINDOW_SECONDS = 60.0
_lock = threading.Lock()
_buckets: dict[tuple[str, str], deque[float]] = {}


def reset_rate_limiter() -> None:
    """Xóa toàn bộ bộ đếm (dùng trong kiểm thử)."""
    with _lock:
        _buckets.clear()


def get_client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "").strip()
    if xff:
        return xff.split(",")[0].strip()
    xri = request.headers.get("x-real-ip", "").strip()
    if xri:
        return xri
    return request.client.host if request.client else "unknown"


def enforce_rate_limit(request: Request, bucket: str, limit_per_min: int) -> None:
    """
    Kiểm tra giới hạn `limit_per_min` yêu cầu / 60 giây theo IP cho nhóm `bucket`.
    Ném HTTP 429 tiếng Việt nếu vượt ngưỡng.
    """
    if os.environ.get("RATE_LIMIT_DISABLED", "0").strip() in ("1", "true", "yes"):
        return
    ip = get_client_ip(request)
    now = time.monotonic()
    cutoff = now - WINDOW_SECONDS
    key = (bucket, ip)

    with _lock:
        dq = _buckets.get(key)
        if dq is None:
            dq = deque()
            _buckets[key] = dq
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= limit_per_min:
            retry_after = max(1, int(WINDOW_SECONDS - (now - dq[0])) + 1)
            raise HTTPException(
                status_code=429,
                detail=f"Bạn gửi quá nhiều yêu cầu (tối đa {limit_per_min} lần/phút). Vui lòng thử lại sau {retry_after} giây.",
                headers={"Retry-After": str(retry_after)},
            )
        dq.append(now)
