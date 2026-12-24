"""
Xác thực Google OAuth2 và quản lý cookie phiên đăng nhập ký bằng HMAC-SHA256
(dùng hoàn toàn thư viện chuẩn Python, không cần thêm gói ngoài).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from app.services.config_store import get_runtime_config
from app.services.db import get_user_role

SESSION_COOKIE = "vsfc_session"
STATE_COOKIE = "vsfc_oauth_state"
SESSION_TTL_SECONDS = 7 * 24 * 3600  # 7 ngày
STATE_TTL_SECONDS = 600              # 10 phút

_FALLBACK_SECRET = secrets.token_hex(32)


def _get_secret() -> bytes:
    s = os.environ.get("SESSION_SECRET", "").strip()
    return (s or _FALLBACK_SECRET).encode("utf-8")


def oauth_configured() -> bool:
    return bool(
        os.environ.get("GOOGLE_CLIENT_ID", "").strip()
        and os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    )


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(txt: str) -> bytes:
    pad = "=" * (-len(txt) % 4)
    return base64.urlsafe_b64decode(txt + pad)


def sign_token(payload: dict[str, Any], ttl_seconds: int = SESSION_TTL_SECONDS) -> str:
    data = dict(payload)
    data["exp"] = int(time.time()) + ttl_seconds
    body = _b64e(json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    sig = _b64e(hmac.new(_get_secret(), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}"


def verify_token(token: str | None) -> dict[str, Any] | None:
    if not token or "." not in token:
        return None
    try:
        body, sig = token.split(".", 1)
        expected = _b64e(hmac.new(_get_secret(), body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        data = json.loads(_b64d(body).decode("utf-8"))
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        return data
    except Exception:
        return None


def is_admin_email(email: str | None) -> bool:
    if not email:
        return False
    em = email.strip().lower()
    if get_user_role(em) == "admin":
        return True
    admins = get_runtime_config().get("admin_emails") or []
    return em in {a.lower() for a in admins}


def get_effective_role(email: str | None) -> str:
    if not email:
        return "guest"
    if is_admin_email(email):
        return "admin"
    return get_user_role(email)


def build_google_auth_url(redirect_uri: str, state: str) -> str:
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
        "access_type": "online",
    }
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)


def exchange_code_for_userinfo(code: str, redirect_uri: str, timeout: float = 15.0) -> dict[str, Any]:
    """Đổi `code` lấy `access_token` và truy vấn thông tin hồ sơ người dùng từ Google."""
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise ValueError("Chưa cấu hình GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET trên máy chủ.")

    token_body = urllib.parse.urlencode({
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        data=token_body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            tok = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise ValueError(f"Google OAuth từ chối mã xác thực (HTTP {e.code}).") from e
    except Exception as e:
        raise ValueError(f"Không kết nối được tới máy chủ Google OAuth: {e}") from e

    access_token = tok.get("access_token")
    if not access_token:
        raise ValueError("Không nhận được access_token từ Google.")

    ureq = urllib.request.Request(
        "https://openidconnect.googleapis.com/v1/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    try:
        with urllib.request.urlopen(ureq, timeout=timeout) as resp:
            info = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        raise ValueError(f"Không đọc được thông tin tài khoản Google: {e}") from e

    email = str(info.get("email") or "").strip().lower()
    if not email:
        raise ValueError("Tài khoản Google không trả về địa chỉ email.")
    if info.get("email_verified") is False:
        raise ValueError("Email Google chưa được xác minh.")

    return {
        "email": email,
        "name": str(info.get("name") or email.split("@")[0]),
        "picture": str(info.get("picture") or ""),
    }
