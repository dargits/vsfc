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

GFORMS_BASE_SCOPES = [
    "https://www.googleapis.com/auth/forms.body.readonly",
    "https://www.googleapis.com/auth/forms.responses.readonly",
]
GFORMS_DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.metadata.readonly"

_FALLBACK_SECRET = secrets.token_hex(32)


def _get_secret() -> bytes:
    s = os.environ.get("SESSION_SECRET", "").strip()
    return (s or _FALLBACK_SECRET).encode("utf-8")


def _get_token_master_key() -> bytes:
    k = os.environ.get("GFORMS_TOKEN_KEY", "").strip()
    return (k.encode("utf-8") if k else _get_secret())


def encrypt_secret(plaintext: str) -> str:
    """Mã hóa chuỗi bí mật (refresh_token/access_token) bằng Encrypt-then-MAC (HMAC-SHA256)."""
    if not plaintext:
        return ""
    master = _get_token_master_key()
    enc_key = hmac.new(master, b"gforms-enc-v1", hashlib.sha256).digest()
    mac_key = hmac.new(master, b"gforms-mac-v1", hashlib.sha256).digest()
    nonce = secrets.token_bytes(16)
    pt = plaintext.encode("utf-8")
    ct = bytearray(len(pt))
    idx = 0
    block_num = 0
    while idx < len(pt):
        ks = hmac.new(enc_key, nonce + block_num.to_bytes(4, "big"), hashlib.sha256).digest()
        chunk = min(len(ks), len(pt) - idx)
        for i in range(chunk):
            ct[idx + i] = pt[idx + i] ^ ks[i]
        idx += chunk
        block_num += 1
    ct_bytes = bytes(ct)
    tag = hmac.new(mac_key, nonce + ct_bytes, hashlib.sha256).digest()
    return "v1:" + _b64e(nonce + tag + ct_bytes)


def decrypt_secret(token_enc: str) -> str:
    """Giải mã chuỗi đã mã hóa bởi `encrypt_secret`; trả về chuỗi rỗng nếu sai khóa hoặc bị sửa."""
    if not token_enc or not token_enc.startswith("v1:"):
        return ""
    try:
        raw = _b64d(token_enc[3:])
        if len(raw) < 48:
            return ""
        nonce, tag, ct = raw[:16], raw[16:48], raw[48:]
        master = _get_token_master_key()
        enc_key = hmac.new(master, b"gforms-enc-v1", hashlib.sha256).digest()
        mac_key = hmac.new(master, b"gforms-mac-v1", hashlib.sha256).digest()
        expected = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, expected):
            return ""
        pt = bytearray(len(ct))
        idx = 0
        block_num = 0
        while idx < len(ct):
            ks = hmac.new(enc_key, nonce + block_num.to_bytes(4, "big"), hashlib.sha256).digest()
            chunk = min(len(ks), len(ct) - idx)
            for i in range(chunk):
                pt[idx + i] = ct[idx + i] ^ ks[i]
            idx += chunk
            block_num += 1
        return bytes(pt).decode("utf-8")
    except Exception:
        return ""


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


def build_gforms_auth_url(
    redirect_uri: str,
    state: str,
    login_hint: str = "",
    include_drive: bool = True,
) -> str:
    """Xin quyền tăng dần (incremental OAuth) chỉ đọc Google Forms (+ tùy chọn Drive metadata)."""
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    scopes = ["openid", "email", "profile", *GFORMS_BASE_SCOPES]
    if include_drive:
        scopes.append(GFORMS_DRIVE_SCOPE)
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes),
        "state": state,
        "include_granted_scopes": "true",
        "access_type": "offline",
        "prompt": "consent",
    }
    if login_hint:
        params["login_hint"] = login_hint
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)


def exchange_code_for_tokens(code: str, redirect_uri: str, timeout: float = 15.0) -> dict[str, Any]:
    """Đổi `code` lấy full token payload (`access_token`, `refresh_token`, `expires_in`, `scope`) + userinfo."""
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
        "access_token": access_token,
        "refresh_token": str(tok.get("refresh_token") or ""),
        "expires_in": int(tok.get("expires_in") or 3600),
        "scope": str(tok.get("scope") or ""),
    }


def refresh_google_access_token(refresh_token: str, timeout: float = 15.0) -> dict[str, Any]:
    """Dùng refresh_token để xin access_token mới từ Google OAuth2."""
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise ValueError("Chưa cấu hình GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET trên máy chủ.")
    if not refresh_token:
        raise ValueError("Phiên kết nối Google Forms đã hết hạn. Vui lòng bấm 'Kết nối Google Forms' lại.")

    body = urllib.parse.urlencode({
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            tok = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise ValueError(
            "Quyền truy cập Google Forms đã hết hạn hoặc bị thu hồi (trong chế độ Testing, token chỉ có hiệu lực 7 ngày). "
            "Vui lòng bấm 'Kết nối Google Forms' lại."
        ) from e
    except Exception as e:
        raise ValueError(f"Không làm mới được mã truy cập Google: {e}") from e

    if not tok.get("access_token"):
        raise ValueError("Google không trả về access_token mới.")
    return {
        "access_token": tok["access_token"],
        "expires_in": int(tok.get("expires_in") or 3600),
        "scope": str(tok.get("scope") or ""),
    }


def exchange_code_for_userinfo(code: str, redirect_uri: str, timeout: float = 15.0) -> dict[str, Any]:
    """Đổi `code` lấy thông tin hồ sơ người dùng từ Google (đăng nhập cơ bản)."""
    full = exchange_code_for_tokens(code, redirect_uri, timeout=timeout)
    return {"email": full["email"], "name": full["name"], "picture": full["picture"]}
