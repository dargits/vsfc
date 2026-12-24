"""
F7 – Chuyển liên kết Google Sheets đã chia sẻ công khai sang URL xuất CSV/XLSX
và tải dữ liệu về để phân tích (ngoại lệ duy nhất cho phép gọi mạng ra ngoài).

Hỗ trợ các dạng đường dẫn phổ biến:
- https://docs.google.com/spreadsheets/d/<ID>/edit...
- https://docs.google.com/spreadsheets/u/0/d/<ID>/edit...
- https://docs.google.com/spreadsheets/d/e/<PUB_ID>/pubhtml...
- https://drive.google.com/file/d/<ID>/view...

Khi tệp trên Google Drive là tệp Excel (.xlsx) mở bằng Google Sheets, Google trả HTTP 400
cho `/export?format=csv`; hệ thống tự động thử sang `/gviz/tq?tqx=out:csv` và `/export?format=xlsx`.
"""
from __future__ import annotations

import os
import re
import urllib.error
import urllib.parse
import urllib.request

_SHEET_ID_RE = re.compile(r"^/spreadsheets(?:/u/\d+)?/d/([a-zA-Z0-9_-]+)")
_PUB_SHEET_RE = re.compile(r"^/spreadsheets(?:/u/\d+)?/d/e/([a-zA-Z0-9_-]+)")
_DRIVE_FILE_RE = re.compile(r"^/file(?:/u/\d+)?/d/([a-zA-Z0-9_-]+)")
_GID_RE = re.compile(r"(?:^|[&#?])gid=(\d+)")


def _extract_gid(parsed: urllib.parse.ParseResult) -> str:
    for part in (parsed.query, parsed.fragment):
        gm = _GID_RE.search(part or "")
        if gm:
            return gm.group(1)
    return ""


def to_gsheets_export_url(url: str) -> tuple[str, str]:
    """
    Chuyển đường dẫn Google Sheets bất kỳ (edit/view/u/0/pubhtml/export) sang đường dẫn xuất CSV.
    Chỉ chấp nhận tên miền `docs.google.com` hoặc `drive.google.com` để chống SSRF.
    Trả về `(export_url, sheet_id)`.
    """
    raw = (url or "").strip()
    if not raw:
        raise ValueError("Vui lòng dán liên kết Google Sheets.")
    parsed = urllib.parse.urlparse(raw)
    host = parsed.netloc.lower()
    if parsed.scheme not in ("http", "https") or host not in ("docs.google.com", "drive.google.com"):
        raise ValueError("Liên kết không phải Google Sheets hợp lệ (phải thuộc docs.google.com).")

    gid = _extract_gid(parsed)

    # Dạng "Xuất bản lên web" (/spreadsheets/d/e/2PACX-.../pubhtml)
    if host == "docs.google.com":
        pm = _PUB_SHEET_RE.match(parsed.path or "")
        if pm:
            pub_id = pm.group(1)
            q = f"output=csv&gid={gid}" if gid else "output=csv"
            return f"https://docs.google.com/spreadsheets/d/e/{pub_id}/pub?{q}", pub_id

        m = _SHEET_ID_RE.match(parsed.path or "")
        if m and m.group(1) != "e":
            sheet_id = m.group(1)
            q = f"format=csv&gid={gid}" if gid else "format=csv"
            return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?{q}", sheet_id
        raise ValueError("Không nhận diện được mã trang tính (spreadsheet ID) trong liên kết.")

    # Dạng Google Drive file share (/file/d/<ID>/view)
    dm = _DRIVE_FILE_RE.match(parsed.path or "")
    if dm:
        fid = dm.group(1)
        return f"https://drive.google.com/uc?export=download&id={fid}", fid
    raise ValueError("Không nhận diện được mã tệp trong liên kết Google Drive.")


def _build_candidate_urls(url: str) -> list[tuple[str, str]]:
    """Trả danh sách các cặp `(download_url, filename)` để thử lần lượt khi tải."""
    primary_url, sheet_id = to_gsheets_export_url(url)
    short_id = sheet_id[:8]
    candidates: list[tuple[str, str]] = [(primary_url, f"google_sheet_{short_id}.csv")]

    parsed = urllib.parse.urlparse(url.strip())
    host = parsed.netloc.lower()
    if host == "docs.google.com" and not _PUB_SHEET_RE.match(parsed.path or ""):
        gid = _extract_gid(parsed)
        # Nếu URL có gid mà gid không hợp lệ -> thử bỏ gid
        if gid:
            candidates.append(
                (f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv", f"google_sheet_{short_id}.csv")
            )
        # Dự phòng qua Google Visualization CSV endpoint
        gviz_q = f"tqx=out:csv&gid={gid}" if gid else "tqx=out:csv"
        candidates.append(
            (f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?{gviz_q}", f"google_sheet_{short_id}.csv")
        )
        # Dự phòng xuất .xlsx (khi tệp trên Drive là Excel .xlsx mở bằng Google Sheets -> format=csv báo HTTP 400)
        candidates.append(
            (f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=xlsx", f"google_sheet_{short_id}.xlsx")
        )
    return candidates


def _looks_like_html(data: bytes, content_type: str) -> bool:
    ct = (content_type or "").lower()
    if "text/html" in ct:
        return True
    head = data[:300].lstrip().lower()
    return head.startswith(b"<!doctype html") or head.startswith(b"<html")


def _detect_filename(raw: bytes, default_name: str, content_type: str) -> str:
    # Tệp .xlsx (ZIP) luôn bắt đầu bằng chữ ký PK\x03\x04
    if raw[:4] == b"PK\x03\x04" or "spreadsheetml" in (content_type or "").lower():
        base = default_name.rsplit(".", 1)[0]
        return f"{base}.xlsx"
    return default_name


def fetch_google_sheet_csv(
    url: str,
    timeout: float = 15.0,
    max_bytes: int | None = None,
) -> tuple[bytes, str]:
    """
    Tải nội dung CSV/XLSX từ liên kết Google Sheets đã chia sẻ 'Bất kỳ ai có đường liên kết'.
    Ném `ValueError` tiếng Việt rõ ràng nếu trang tính chưa chia sẻ công khai hoặc quá lớn.
    """
    candidates = _build_candidate_urls(url)
    limit = max_bytes if max_bytes is not None else int(float(os.environ.get("MAX_FILE_MB", 5)) * 1024 * 1024)
    last_http_err: int | None = None

    for dl_url, fname in candidates:
        req = urllib.request.Request(
            dl_url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; PhanTichPhanHoiSinhVien/2.0)"},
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
            last_http_err = e.code
            # Với HTTP 400/500 thử tiếp URL dự phòng (ví dụ gviz hoặc format=xlsx)
            continue
        except urllib.error.URLError as e:
            raise ValueError(f"Không kết nối được tới Google Sheets: {e.reason}") from e

        if len(raw) > limit:
            max_mb = round(limit / (1024 * 1024), 1)
            raise ValueError(f"Dữ liệu Google Sheet lớn hơn giới hạn {max_mb:g} MB.")
        if not raw.strip():
            continue
        if _looks_like_html(raw, content_type):
            raise ValueError(
                "Google Sheet chưa bật chia sẻ công khai (Google trả về trang đăng nhập). "
                "Hãy chọn Chia sẻ → 'Bất kỳ ai có đường liên kết' (Người xem)."
            )
        return raw, _detect_filename(raw, fname, content_type)

    if last_http_err is not None:
        raise ValueError(
            f"Google Sheets từ chối xuất dữ liệu (HTTP {last_http_err}). "
            "Nếu đây là tệp Excel (.xlsx) trên Drive, hãy mở bằng Google Trang tính → Tệp → Lưu dưới dạng Google Trang tính, hoặc tải tệp .xlsx lên trực tiếp."
        )
    raise ValueError("Google Sheet đang trống, không có dữ liệu.")
