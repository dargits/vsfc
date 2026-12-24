"""Kiểm thử SQLite DB: phân quyền user (admin/giang_vien/user), lịch sử riêng theo tài khoản, và Biểu mẫu khảo sát."""
import io
import time

from fastapi.testclient import TestClient

from app.api import analyses as analyses_api
from app.main import app
from app.services.analysis import AnalysisStore
from app.services.auth import SESSION_COOKIE, sign_token
from app.services.db import init_db, set_user_role

client = TestClient(app)
client.__enter__()


def _login_as(email: str, name: str = "Test User"):
    tok = sign_token({"email": email, "name": name, "picture": ""})
    client.cookies.set(SESSION_COOKIE, tok)


def test_lich_su_rieng_theo_tai_khoan_va_xoa_lich_su(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "vsfc.db"))
    init_db()
    store = AnalysisStore(results_dir=tmp_path / "analyses", max_analyses=10, batch_size=4)
    monkeypatch.setattr(analyses_api, "_store", store)

    csv_bytes = "y_kien\nthầy dạy rất nhiệt tình\nphòng học nóng\n".encode("utf-8-sig")

    # User A tạo 1 phiên phân tích
    _login_as("user_a@gmail.com", "User A")
    r_a = client.post("/api/analyses", files={"file": ("a.csv", io.BytesIO(csv_bytes), "text/csv")})
    assert r_a.status_code == 200
    aid_a = r_a.json()["id"]
    deadline = time.time() + 15
    while time.time() < deadline:
        if client.get(f"/api/analyses/{aid_a}/status").json()["trang_thai"] == "hoan_thanh":
            break
        time.sleep(0.1)

    assert any(x["id"] == aid_a for x in client.get("/api/analyses").json()["danh_sach"])

    # User B không thấy lịch sử của User A và không xóa được của User A
    _login_as("user_b@gmail.com", "User B")
    assert not any(x["id"] == aid_a for x in client.get("/api/analyses").json()["danh_sach"])
    assert client.delete(f"/api/analyses/{aid_a}").status_code == 403

    # User A tự xóa được lịch sử của mình
    _login_as("user_a@gmail.com", "User A")
    assert client.delete(f"/api/analyses/{aid_a}").status_code == 200
    assert not any(x["id"] == aid_a for x in client.get("/api/analyses").json()["danh_sach"])
    client.cookies.clear()


def test_role_va_bieu_mau_khao_sat_day_du(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "vsfc.db"))
    monkeypatch.setenv("SYSTEM_CONFIG_PATH", str(tmp_path / "system_config.json"))
    init_db()
    store = AnalysisStore(results_dir=tmp_path / "analyses", max_analyses=10, batch_size=4)
    monkeypatch.setattr(analyses_api, "_store", store)

    # 1. User thường không được tạo Form (403)
    _login_as("sinhvien@gmail.com", "Sinh viên")
    me_sv = client.get("/api/auth/me").json()
    assert me_sv["role"] == "user" and me_sv["co_the_tao_form"] is False
    r_forbid = client.post("/api/forms", json={"title": "Test", "questions": [{"label": "Ý kiến", "qtype": "paragraph"}]})
    assert r_forbid.status_code == 403

    # 2. Admin (hwsmoew@gmail.com) cấp quyền giang_vien cho gv@gmail.com
    _login_as("hwsmoew@gmail.com", "Admin")
    r_role = client.put("/api/admin/users/role", json={"email": "gv@gmail.com", "role": "giang_vien"})
    assert r_role.status_code == 200 and r_role.json()["user"]["role"] == "giang_vien"

    # 3. Giảng viên tạo Form khảo sát
    _login_as("gv@gmail.com", "Giảng viên A")
    me_gv = client.get("/api/auth/me").json()
    assert me_gv["role"] == "giang_vien" and me_gv["co_the_tao_form"] is True and me_gv["la_admin"] is False

    r_create = client.post("/api/forms", json={
        "title": "Khảo sát học phần CSDL",
        "description": "Đánh giá cuối kỳ",
        "giang_vien": "GV A01",
        "hoc_phan": "CSDL",
        "khoa": "CNTT",
        "hoc_ky": "HK1 2026-2027",
        "questions": [
            {"qtype": "rating", "label": "Đánh giá chung", "required": True, "is_feedback": False},
            {"qtype": "paragraph", "label": "Ý kiến đóng góp", "required": True, "is_feedback": True},
        ],
    })
    assert r_create.status_code == 200
    form = r_create.json()
    fid, slug = form["id"], form["slug"]
    q_rate, q_fb = form["questions"][0]["id"], form["questions"][1]["id"]

    # 4. Sinh viên (không cần đăng nhập) mở trang form và gửi phản hồi
    client.cookies.clear()
    assert client.get(f"/form/{slug}").status_code == 200
    pub = client.get(f"/api/forms/public/{slug}")
    assert pub.status_code == 200 and pub.json()["title"] == "Khảo sát học phần CSDL"

    sub = client.post(f"/api/forms/public/{slug}/submit", json={"answers": {q_rate: 5, q_fb: "thầy dạy rất nhiệt tình dễ hiểu"}})
    assert sub.status_code == 200

    # 5. Giảng viên xuất CSV, nhập thêm file CSV vào Form và phân tích AI trực tiếp
    _login_as("gv@gmail.com", "Giảng viên A")
    exp = client.get(f"/api/forms/{fid}/export.csv")
    assert exp.status_code == 200 and "thầy dạy rất nhiệt tình dễ hiểu" in exp.content.decode("utf-8-sig")

    imp_csv = "Ý kiến đóng góp\nphòng học nóng máy chiếu hỏng\nmôn học rất hữu ích\n".encode("utf-8-sig")
    imp = client.post(f"/api/forms/{fid}/import", files={"file": ("import.csv", io.BytesIO(imp_csv), "text/csv")})
    assert imp.status_code == 200 and imp.json()["so_phan_hoi_da_them"] == 2

    an = client.post(f"/api/forms/{fid}/analyze")
    assert an.status_code == 200
    aid = an.json()["id"]
    deadline = time.time() + 15
    while time.time() < deadline:
        if client.get(f"/api/analyses/{aid}/status").json()["trang_thai"] == "hoan_thanh":
            break
        time.sleep(0.1)
    dash = client.get(f"/api/analyses/{aid}").json()
    assert dash["tong_quan"]["so_y_kien"] == 3
    client.cookies.clear()
