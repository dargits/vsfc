"""
Kiểm thử Web API theo yêu cầu chức năng (CN1–CN4) và xử lý lỗi đầu vào (PCN4).
Chạy:  pytest -v tests/test_api.py
"""
import io

from fastapi.testclient import TestClient

from app.main import app  # noqa: E402

client = TestClient(app)
client.__enter__()  # chạy lifespan: nạp mô hình
CX = {"Tiêu cực", "Trung tính", "Tích cực"}
CD = {"Giảng viên", "Chương trình đào tạo", "Cơ sở vật chất", "Khác"}


def test_health():
    r = client.get("/health")
    assert r.status_code == 200 and set(r.json()["mo_hinh"]) == {"cam_xuc", "chu_de"}


def test_giao_dien():
    r = client.get("/")
    assert r.status_code == 200 and "Phân tích" in r.text


# CN1 – phân tích một câu
def test_mot_cau_hop_le():
    r = client.post("/predict", json={"text": "thầy dạy rất nhiệt tình, dễ hiểu"})
    j = r.json()
    assert r.status_code == 200
    assert j["cam_xuc"] in CX and j["chu_de"] in CD
    assert abs(sum(j["cam_xuc_xac_suat"].values()) - 1) < 1e-3
    assert j["canh_bao"] == []


def test_viet_tat_duoc_chuan_hoa():
    j = client.post("/predict", json={"text": "gv ko sửa bài cho sv"}).json()
    assert "giảng_viên" in j["sau_tien_xu_ly"] and "không" in j["sau_tien_xu_ly"]


# PCN3 – cùng đầu vào cho cùng kết quả
def test_on_dinh():
    a = client.post("/predict", json={"text": "phòng học nóng quá"}).json()
    b = client.post("/predict", json={"text": "phòng học nóng quá"}).json()
    assert a["cam_xuc_xac_suat"] == b["cam_xuc_xac_suat"]


# PCN4 – lỗi đầu vào
def test_cau_rong():
    r = client.post("/predict", json={"text": "   "})
    assert r.status_code == 400 and "trống" in r.json()["detail"]


def test_chi_ky_tu_dac_biet():
    r = client.post("/predict", json={"text": "!!! ??? :))"})
    assert r.status_code == 400


def test_thieu_truong_text():
    assert client.post("/predict", json={}).status_code == 422


def test_cau_qua_dai_co_canh_bao():
    j = client.post("/predict", json={"text": "thầy dạy hay " * 200}).json()
    assert any("dài" in w for w in j["canh_bao"])


def test_khong_phai_tieng_viet_co_canh_bao():
    j = client.post("/predict", json={"text": "the lecturer explains everything very clearly"}).json()
    assert any("tiếng Việt" in w for w in j["canh_bao"])


# CN2, CN3, CN4 – phân tích tệp, thống kê, tải kết quả
def _csv(text, enc="utf-8-sig"):
    return {"file": ("phan_hoi.csv", io.BytesIO(text.encode(enc)), "text/csv")}


def test_tep_hop_le_va_tai_ve():
    data = "stt,y_kien\n1,thầy dạy hay\n2,phòng học nóng\n3,\n4,môn này khó\n"
    r = client.post("/predict-file", files=_csv(data), data={"column": "y_kien"})
    j = r.json()
    assert r.status_code == 200
    assert j["so_dong"] == 4 and j["so_dong_hop_le"] == 3 and j["so_dong_bo_qua"] == 1
    assert sum(j["tong_cam_xuc"].values()) == 3
    d = client.get(f"/download/{j['id']}")
    assert d.status_code == 200 and "cam_xuc" in d.content.decode("utf-8-sig")


def test_tep_tu_nhan_cot():
    data = "stt,y_kien\n1,thầy dạy rất nhiệt tình và dễ hiểu\n2,phòng máy nhiều máy hỏng\n"
    j = client.post("/predict-file", files=_csv(data)).json()
    assert j["cot_phan_hoi"] == "y_kien"


def test_tep_bang_ma_windows():
    import unicodedata
    data = unicodedata.normalize("NFD", "y_kien\nphòng máy\n")   # Windows-1258 lưu dấu thanh dạng tổ hợp
    r = client.post("/predict-file", files=_csv(data, "cp1258"), data={"column": "y_kien"})
    assert r.status_code == 200 and r.json()["so_dong_hop_le"] == 1


def test_tep_sai_dinh_dang():
    r = client.post("/predict-file", files={"file": ("a.xlsx", io.BytesIO(b"abc"), "application/octet-stream")})
    assert r.status_code == 400 and ".csv" in r.json()["detail"]


def test_tep_sai_ten_cot():
    r = client.post("/predict-file", files=_csv("a,b\n1,2\n"), data={"column": "y_kien"})
    assert r.status_code == 400 and "Không có cột" in r.json()["detail"]


def test_tep_rong():
    r = client.post("/predict-file", files=_csv("y_kien\n"), data={"column": "y_kien"})
    assert r.status_code == 400


def test_tai_ket_qua_het_han():
    assert client.get("/download/khongtontai").status_code == 404
