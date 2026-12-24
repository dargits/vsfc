"""Kiểm thử F5 – Xuất báo cáo Word (.docx) mở lại được bằng python-docx và export.csv."""
import io
import time

import pandas as pd
from docx import Document
from fastapi.testclient import TestClient

from app.api import analyses as analyses_api
from app.main import app
from app.services.analysis import AnalysisStore

client = TestClient(app)
client.__enter__()


def test_xuat_bao_cao_word_va_csv(tmp_path, monkeypatch):
    store = AnalysisStore(results_dir=tmp_path / "analyses", max_analyses=5, batch_size=4)
    monkeypatch.setattr(analyses_api, "_store", store)

    rows = [
        "y_kien,giang_vien,hoc_phan,khoa,hoc_ky",
        "thầy dạy rất nhiệt tình và dễ hiểu,GV A01,CSDL,CNTT,HK1",
        "cô giảng bài rất nhiệt tình tận tâm,GV A01,CSDL,CNTT,HK1",
        "giảng viên nhiệt tình hướng dẫn kỹ,GV A01,CSDL,CNTT,HK1",
        "máy chiếu phòng học quá mờ,GV A02,Mạng,CNTT,HK2",
        "máy chiếu mờ không nhìn thấy gì,GV A02,Mạng,CNTT,HK2",
        "máy chiếu hỏng phòng học nóng quá,GV A02,Mạng,CNTT,HK2",
        "thầy dạy hay nhưng phòng học nóng,GV A01,CSDL,CNTT,HK2",
    ]
    csv_bytes = ("\n".join(rows) + "\n").encode("utf-8-sig")
    r = client.post("/api/analyses", files={"file": ("khao_sat.csv", io.BytesIO(csv_bytes), "text/csv")})
    assert r.status_code == 200
    aid = r.json()["id"]

    deadline = time.time() + 15
    while time.time() < deadline:
        if client.get(f"/api/analyses/{aid}/status").json()["trang_thai"] == "hoan_thanh":
            break
        time.sleep(0.1)

    # Kiểm tra report.docx
    doc_resp = client.get(f"/api/analyses/{aid}/report.docx")
    assert doc_resp.status_code == 200
    assert "wordprocessingml" in doc_resp.headers["content-type"]

    doc = Document(io.BytesIO(doc_resp.content))
    full_text = "\n".join(p.text for p in doc.paragraphs)
    for section in (
        "1. Thông tin chung",
        "2. Tổng quan cảm xúc",
        "3. Vấn đề nổi bật",
        "4. Xếp hạng giảng viên",
        "5. Xu hướng theo học kỳ",
        "6. Ghi chú phương pháp",
    ):
        assert section in full_text
    # Có ít nhất 1 hình ảnh biểu đồ được chèn
    assert len(doc.inline_shapes) >= 1

    # Kiểm tra export.csv (UTF-8 BOM, đúng số dòng)
    csv_resp = client.get(f"/api/analyses/{aid}/export.csv")
    assert csv_resp.status_code == 200
    assert csv_resp.content.startswith(b"\xef\xbb\xbf")
    exported_df = pd.read_csv(io.BytesIO(csv_resp.content), encoding="utf-8-sig")
    assert len(exported_df) == 7
    assert "Nhiều ý" in exported_df.columns
    assert "Cảm xúc" in exported_df.columns
