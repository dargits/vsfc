"""Kiểm thử Google OAuth2 (mocked, không gọi mạng), phân quyền Admin (hwsmoew@gmail.com) và cấu hình động."""
from fastapi.testclient import TestClient

from app.api import auth as auth_api
from app.main import app
from app.services.auth import SESSION_COOKIE, STATE_COOKIE, sign_token

client = TestClient(app)
client.__enter__()


def test_admin_chan_khi_chua_dang_nhap_va_user_thuong(tmp_path, monkeypatch):
    monkeypatch.setenv("SYSTEM_CONFIG_PATH", str(tmp_path / "system_config.json"))
    client.cookies.clear()

    # Chưa đăng nhập -> 401
    assert client.get("/api/admin/overview").status_code == 401
    assert client.put("/api/admin/config", json={"min_n": 15}).status_code == 401

    # Đăng nhập bằng email thường -> 403
    user_tok = sign_token({"email": "sinhvien@example.com", "name": "Sinh viên", "picture": ""})
    client.cookies.set(SESSION_COOKIE, user_tok)
    me = client.get("/api/auth/me").json()
    assert me["da_dang_nhap"] is True and me["la_admin"] is False
    assert client.get("/api/admin/overview").status_code == 403
    client.cookies.clear()


def test_admin_hwsmoew_duoc_truy_cap_va_luu_cau_hinh(tmp_path, monkeypatch):
    cfg_file = tmp_path / "system_config.json"
    monkeypatch.setenv("SYSTEM_CONFIG_PATH", str(cfg_file))

    admin_tok = sign_token({"email": "hwsmoew@gmail.com", "name": "Admin", "picture": ""})
    client.cookies.set(SESSION_COOKIE, admin_tok)

    me = client.get("/api/auth/me").json()
    assert me["da_dang_nhap"] is True and me["la_admin"] is True

    ov = client.get("/api/admin/overview")
    assert ov.status_code == 200
    assert ov.json()["admin"]["email"] == "hwsmoew@gmail.com"
    assert "suc_khoe_may_chu" in ov.json()

    hl = client.get("/api/admin/health")
    assert hl.status_code == 200
    hj = hl.json()
    assert hj["muc_do"] in ("tot", "canh_bao", "nguy_hiem")
    assert "cpu" in hj and "ram" in hj and "o_dia" in hj and "uptime_chu" in hj

    upd = client.put("/api/admin/config", json={"min_n": 12, "alert_neg_pct": 45.0, "max_rows": 6000})
    assert upd.status_code == 200
    assert upd.json()["cau_hinh"]["min_n"] == 12
    assert "hwsmoew@gmail.com" in upd.json()["cau_hinh"]["admin_emails"]
    assert cfg_file.exists()

    # Đăng xuất
    lo = client.post("/api/auth/logout")
    assert lo.status_code == 200
    client.cookies.clear()


def test_oauth_callback_thanh_cong_mock(monkeypatch, tmp_path):
    monkeypatch.setenv("SYSTEM_CONFIG_PATH", str(tmp_path / "system_config.json"))
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setattr(
        auth_api,
        "exchange_code_for_userinfo",
        lambda code, redirect_uri: {
            "email": "hwsmoew@gmail.com",
            "name": "Hữu Sự Admin",
            "picture": "",
        },
    )

    state_val = "test-state-123"
    client.cookies.set(STATE_COOKIE, sign_token({"state": state_val}, ttl_seconds=600))
    resp = client.get(f"/api/auth/google/callback?code=fake_code&state={state_val}", follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["location"] == "/"
    assert SESSION_COOKIE in resp.cookies
    client.cookies.clear()
