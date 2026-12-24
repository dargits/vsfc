"""
F7 – Chuyển liên kết Google Sheets đã chia sẻ công khai sang URL xuất CSV
và tải dữ liệu về để phân tích (ngoại lệ duy nhất cho phép gọi mạng ra ngoài).
"""
from __future__ import annotations

import os
import re
import urllib.error
import urllib.parse
import urllib.request

_SHEET_ID_RE = re.compile(r"^/spreadsheets/d/([a-zA-Z0-9_-]+)")
_GID_RE = re.compile(r"(?:^|[&#?])gid=(\d+)")


def to_gsheets_export_url(url: str) -> tuple[str, str]:
    """
    Chuyển đường dẫn Google Sheets bất kỳ (edit/view/export) sang đường dẫn xuất CSV.
    Chỉ chấp nhận tên miền `docs.google.com` để tránh truy cập trái phép máy chủ nội bộ.
    Trả về `(export_url, sheet_id)`.
    """
    raw = (url or "").strip()
    if not raw:
        raise ValueError("Vui lòng dán liên kết Google Sheets.")
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("http", "https") or parsed.netloc.lower() != "docs.google.com":
        raise ValueError("Liên kết không phải Google Sheets hợp lệ (phải thuộc docs.google.com).")

    m = _SHEET_ID_RE.match(parsed.path or "")
    if not m:
        raise ValueError("Không nhận diện được mã trang tính (spreadsheet ID) trong liên kết.")
    sheet_id = m.group(1)

    gid = "0"
    for part in (parsed.query, parsed.fragment):
        gm = _GID_RE.search(part or "")
        if gm:
            gid = gm.group(1)
            break

    export_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"
    return export_url, sheet_id


def _looks_like_html(data: bytes, content_type: str) -> bool:
    ct = (content_type or "").lower()
    if "text/html" in ct:
        return True
    head = data[:300].lstrip().lower()
    return head.startswith(b"<!doctype html") or head.startswith(b"<html")


def fetch_google_sheet_csv(
    url: str,
    timeout: float = 15.0,
    max_bytes: int | None = None,
) -> tuple[bytes, str]:
    """
    Tải nội dung CSV từ liên kết Google Sheets đã chia sẻ 'Bất kỳ ai có đường liên kết'.
    Ném `ValueError` tiếng Việt rõ ràng nếu trang tính chưa chia sẻ công khai hoặc quá lớn.
    """
    export_url, sheet_id = to_gsheets_export_url(url)
    limit = max_bytes if max_bytes is not None else int(float(os.environ.get("MAX_FILE_MB", 5)) * 1024 * 1024)
    req = urllib.request.Request(
        export_url,
        headers={"User-Agent": "PhanTichPhanHoiSinhVien/2.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            final_url = resp.geturl() or ""
            if "accounts.google.com" in final_url:
                raise ValueError(
                    "Google Sheet chưa được chia sẻ công khai. Hãy mở Chia sẻ → 'Bất kỳ ai có đường liên kết' (Người xem)."
                )
            content_type = resp.headers.get("Content-Type", "")
            raw = resp.read(limit + 1)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise ValueError(
                "Google Sheet chưa được chia sẻ công khai (HTTP 403). Hãy đặt quyền 'Bất kỳ ai có đường liên kết' (Người xem)."
            ) from e
        if e.code == 404:
            raise ValueError("Không tìm thấy Google Sheet (HTTP 404). Hãy kiểm tra lại đường liên kết.") from e
        raise ValueError(f"Không tải được Google Sheet (mã lỗi HTTP {e.code}).") from e
    except urllib.error.URLError as e:
        raise ValueError(f"Không kết nối được tới Google Sheets: {e.reason}") from e

    if len(raw) > limit:
        max_mb = round(limit / (1024 * 1024), 1)
        raise ValueError(f"Dữ liệu Google Sheet lớn hơn giới hạn {max_mb:g} MB.")
    if not raw.strip():
        raise ValueError("Google Sheet đang trống, không có dữ liệu.")
    if _looks_like_html(raw, content_type):
        raise ValueError(
            "Google Sheet chưa bật chia sẻ công khai (Google trả về trang đăng nhập). "
            "Hãy chọn Chia sẻ → 'Bất kỳ ai có đường liên kết' (Người xem)."
        )

    return raw, f"google_sheet_{sheet_id[:8]}.csv"
