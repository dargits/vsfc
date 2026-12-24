"""Kiểm thử F4 – Giải thích dự đoán (occlusion) và endpoint POST /api/predict."""
from fastapi.testclient import TestClient

from app.main import app, get_predictor
from app.services.explain import MAX_EXPLAIN_WORDS, explain_sentence, explain_task

client = TestClient(app)
client.__enter__()


def test_explain_tra_du_so_tu():
    pred = get_predictor()
    res = explain_sentence("thầy dạy rất nhiệt tình và dễ hiểu", pred)
    seg_words = pred.predict(["thầy dạy rất nhiệt tình và dễ hiểu"])[0]["sau_tien_xu_ly"].split()
    assert len(res["giai_thich"]) == len(seg_words)
    assert len(res["giai_thich_chu_de"]) == len(seg_words)
    assert res["da_cat"] is False
    for item in res["giai_thich"]:
        assert "tu" in item and isinstance(item["muc_do"], float)


def test_explain_cat_40_tu():
    pred = get_predictor()
    long_text = " ".join(["thầy dạy hay"] * 25)  # > 40 từ sau tách từ
    res = explain_sentence(long_text, pred)
    assert res["da_cat"] is True
    assert len(res["giai_thich"]) == MAX_EXPLAIN_WORDS
    assert res["canh_bao_cat"] is not None and "40" in res["canh_bao_cat"]


def test_explain_mot_tu_duy_nhat():
    pred = get_predictor()
    res = explain_task("tốt", pred, task="cam_xuc")
    assert len(res["giai_thich"]) == 1
    assert res["giai_thich"][0]["tu"] == "tốt"


def test_api_predict_explain_va_split():
    r = client.post(
        "/api/predict",
        json={"text": "thầy dạy rất nhiệt tình nhưng phòng học nóng máy chiếu hỏng", "explain": True, "split": True},
    )
    assert r.status_code == 200
    j = r.json()
    assert len(j["giai_thich"]) > 0
    assert "nhieu_y" in j and "cac_y" in j
    assert j["giai_thich_da_cat"] is False
    # Không bật explain thì giai_thich rỗng
    r2 = client.post("/api/predict", json={"text": "thầy dạy hay", "explain": False, "split": False})
    assert r2.status_code == 200 and r2.json()["giai_thich"] == []
