"""Router `/api/auth/*`: đăng nhập Google OAuth2, kiểm tra phiên và đăng xuất."""
from __future__ import annotations

import os
import secrets
import time
import urllib.parse

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app.services.auth import (
    SESSION_COOKIE,
    SESSION_TTL_SECONDS,
    STATE_COOKIE,
    STATE_TTL_SECONDS,
    build_google_auth_url,
    encrypt_secret,
    exchange_code_for_tokens,
    exchange_code_for_userinfo,
    get_effective_role,
    oauth_configured,
    sign_token,
    verify_token,
)
from app.services.config_store import is_demo_mode
from app.services.db import get_gforms_token, save_gforms_token, upsert_user_login

router = APIRouter(prefix="/api/auth", tags=["Xác thực"])


def _resolve_redirect_uri(request: Request) -> str:
    explicit = os.environ.get("GOOGLE_REDIRECT_URI", "").strip()
    if explicit:
        return explicit
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme or "http"
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}/api/auth/google/callback"


def _is_https(request: Request) -> bool:
    force = os.environ.get("COOKIE_SECURE", "").strip().lower()
    if force in ("1", "true", "yes"):
        return True
    if force in ("0", "false", "no"):
        return False
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").lower()
    return proto == "https"


def get_current_user(request: Request) -> dict | None:
    tok = request.cookies.get(SESSION_COOKIE)
    data = verify_token(tok)
    if not data or not data.get("email"):
        return None
    role = get_effective_role(data["email"])
    return {
        "email": data["email"],
        "name": data.get("name") or data["email"],
        "picture": data.get("picture") or "",
        "role": role,
        "la_admin": role == "admin",
        "co_the_tao_form": role in ("admin", "giang_vien"),
    }


@router.get("/me")
def auth_me(request: Request):
    user = get_current_user(request)
    role = user["role"] if user else "guest"
    gf_tok = get_gforms_token(user["email"]) if user else None
    return {
        "da_dang_nhap": user is not None,
        "role": role,
        "la_admin": role == "admin",
        "co_the_tao_form": role in ("admin", "giang_vien"),
        "gforms_da_ket_noi": bool(gf_tok and (gf_tok.get("refresh_token_enc") or gf_tok.get("access_token_enc"))),
        "gforms_scopes": (gf_tok.get("scopes") or "") if gf_tok else "",
        "demo_mode": is_demo_mode(),
        "oauth_san_sang": oauth_configured(),
        "redirect_uri_goi_y": _resolve_redirect_uri(request),
        "user": user,
    }


@router.get("/google/login")
def google_login(request: Request):
    if not oauth_configured():
        return RedirectResponse("/?auth_err=chua_cau_hinh_oauth", status_code=302)
    state = secrets.token_urlsafe(24)
    redirect_uri = _resolve_redirect_uri(request)
    auth_url = build_google_auth_url(redirect_uri, state)
    resp = RedirectResponse(auth_url, status_code=302)
    resp.set_cookie(
        STATE_COOKIE,
        sign_token({"state": state}, ttl_seconds=STATE_TTL_SECONDS),
        max_age=STATE_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
    )
    return resp


@router.get("/google/callback")
def google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    if error:
        return RedirectResponse(f"/?auth_err={urllib.parse.quote(error)}", status_code=302)

    state_cookie = verify_token(request.cookies.get(STATE_COOKIE))
    if not state_cookie or not state or state_cookie.get("state") != state:
        return RedirectResponse("/?auth_err=sai_trang_thai_oauth", status_code=302)
    if not code:
        return RedirectResponse("/?auth_err=thieu_ma_xac_thuc", status_code=302)

    mode = state_cookie.get("mode") or "login"
    try:
        redirect_uri = _resolve_redirect_uri(request)
        if mode == "gforms":
            full = exchange_code_for_tokens(code, redirect_uri)
            user = {"email": full["email"], "name": full["name"], "picture": full["picture"]}
            upsert_user_login(user["email"], user["name"], user["picture"])
            save_gforms_token(
                email=user["email"],
                refresh_token_enc=encrypt_secret(full.get("refresh_token") or ""),
                access_token_enc=encrypt_secret(full.get("access_token") or ""),
                expires_at=int(time.time()) + int(full.get("expires_in") or 3600),
                scopes=full.get("scope") or "",
            )
        else:
            user = exchange_code_for_userinfo(code, redirect_uri)
            upsert_user_login(user["email"], user["name"], user["picture"])
    except ValueError as e:
        return RedirectResponse(f"/?auth_err={urllib.parse.quote(str(e))}", status_code=302)

    session_tok = sign_token(
        {"email": user["email"], "name": user["name"], "picture": user["picture"]},
        ttl_seconds=SESSION_TTL_SECONDS,
    )
    target = "/?view=gforms&gforms_connected=1" if mode == "gforms" else "/"
    resp = RedirectResponse(target, status_code=302)
    resp.delete_cookie(STATE_COOKIE)
    resp.set_cookie(
        SESSION_COOKIE,
        session_tok,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
    )
    return resp


@router.post("/logout")
def logout():
    resp = JSONResponse({"trang_thai": "da_dang_xuat"})
    resp.delete_cookie(SESSION_COOKIE)
    resp.delete_cookie(STATE_COOKIE)
    return resp
