"""Kiểm thử Việc 2 – Bảo mật: RBAC mọi route /api/admin/*, rate limit 429, giới hạn độ dài, honeypot, cookie."""
import io

from fastapi.testclient import TestClient

from app.api import analyses as analyses_api
from app.api import auth as auth_api
from app.main import app
from app.services.analysis import AnalysisStore
from app.services.auth import SESSION_COOKIE, STATE_COOKIE, sign_token
from app.services.db import init_db
from app.services.forms import create_form
from app.services.ratelimit import reset_rate_limiter

client = TestClient(app)
client.__enter__()


def test_moi_route_admin_yeu_cau_vai_tro_admin(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "storage"))
    init_db()

    admin_routes = [
        ("GET", "/api/admin/overview", None),
        ("GET", "/api/admin/health", None),
        ("PUT", "/api/admin/config", {"min_n": 10}),
        ("GET", "/api/admin/users", None),
        ("PUT", "/api/admin/users/role", {"email": "x@gmail.com", "role": "giang_vien"}),
        ("DELETE", "/api/admin/analyses/khongtontai", None),
        ("DELETE", "/api/admin/analyses", None),
        ("DELETE", "/api/admin/corrections", None),
    ]

    # 1. Chưa đăng nhập -> tất cả trả 401
    client.cookies.clear()
    for method, url, payload in admin_routes:
        r = client.request(method, url, json=payload)
        assert r.status_code == 401, f"{method} {url} phải trả 401 khi chưa đăng nhập"

    # 2. User thường -> tất cả trả 403
    client.cookies.set(SESSION_COOKIE, sign_token({"email": "thuong@gmail.com", "name": "User", "picture": ""}))
    for method, url, payload in admin_routes:
        r = client.request(method, url, json=payload)
        assert r.status_code == 403, f"{method} {url} phải trả 403 với user thường"
    client.cookies.clear()


def test_rate_limit_predict_upload_va_form(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("RATE_LIMIT_DISABLED", "0")
    reset_rate_limiter()
    init_db()
    store = AnalysisStore(results_dir=tmp_path / "storage" / "analyses")
    monkeypatch.setattr(analyses_api, "_store", store)

    # 1. /api/predict giới hạn 30 lần/phút
    headers = {"X-Forwarded-For": "10.0.0.11"}
    for _ in range(30):
        r = client.post("/api/predict", json={"text": "thầy dạy hay"}, headers=headers)
        assert r.status_code == 200
    r31 = client.post("/api/predict", json={"text": "thầy dạy hay"}, headers=headers)
    assert r31.status_code == 429 and "quá nhiều yêu cầu" in r31.json()["detail"].lower()

    # 2. /api/analyses giới hạn 5 lần/phút
    headers_up = {"X-Forwarded-For": "10.0.0.22"}
    csv_b = "y_kien\nthầy dạy hay\n".encode("utf-8-sig")
    for _ in range(5):
        r = client.post("/api/analyses", files={"file": ("a.csv", io.BytesIO(csv_b), "text/csv")}, headers=headers_up)
        assert r.status_code == 200
    r6 = client.post("/api/analyses", files={"file": ("a.csv", io.BytesIO(csv_b), "text/csv")}, headers=headers_up)
    assert r6.status_code == 429

    # 3. /api/forms/public/{slug}/submit giới hạn 10 lần/phút
    form = create_form(
        owner_email="hwsmoew@gmail.com",
        title="Form test rate limit",
        questions=[{"qtype": "paragraph", "label": "Ý kiến", "required": True, "is_feedback": True}],
    )
    qid = form["questions"][0]["id"]
    headers_fm = {"X-Forwarded-For": "10.0.0.33"}
    for _ in range(10):
        r = client.post(
            f"/api/forms/public/{form['slug']}/submit",
            json={"answers": {qid: "thầy dạy tốt"}, "website": ""},
            headers=headers_fm,
        )
        assert r.status_code == 200
    r11 = client.post(
        f"/api/forms/public/{form['slug']}/submit",
        json={"answers": {qid: "thầy dạy tốt"}, "website": ""},
        headers=headers_fm,
    )
    assert r11.status_code == 429
    reset_rate_limiter()


def test_gioi_han_do_dai_va_honeypot(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "storage"))
    init_db()

    # Câu > 1000 ký tự trên /api/predict -> 400
    r = client.post("/api/predict", json={"text": "a" * 1005})
    assert r.status_code == 400 and "1000" in r.json()["detail"]

    # Honeypot điền sẵn -> bị từ chối 400
    form = create_form(
        owner_email="hwsmoew@gmail.com",
        title="Form honeypot",
        questions=[{"qtype": "paragraph", "label": "Ý kiến", "required": True, "is_feedback": True}],
    )
    qid = form["questions"][0]["id"]
    r_bot = client.post(
        f"/api/forms/public/{form['slug']}/submit",
        json={"answers": {qid: "spam"}, "website": "http://spam.example.com"},
    )
    assert r_bot.status_code == 400


def test_cookie_phien_co_co_bao_mat(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("COOKIE_SECURE", "1")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "csec")
    monkeypatch.setattr(
        auth_api,
        "exchange_code_for_userinfo",
        lambda code, redirect_uri: {"email": "hwsmoew@gmail.com", "name": "Admin", "picture": ""},
    )
    init_db()
    st = "state-cookie-test"
    client.cookies.set(STATE_COOKIE, sign_token({"state": st}, ttl_seconds=600))
    resp = client.get(f"/api/auth/google/callback?code=ok&state={st}", follow_redirects=False)
    assert resp.status_code == 302
    set_cookies = [v for k, v in resp.headers.multi_items() if k.lower() == "set-cookie" and SESSION_COOKIE in v]
    assert set_cookies
    sc = set_cookies[0].lower()
    assert "httponly" in sc and "samesite=lax" in sc and "secure" in sc
    client.cookies.clear()
