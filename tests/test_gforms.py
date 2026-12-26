"""
Kiểm thử tính năng Đồng bộ Google Forms (dùng JSON giả của Forms API & Drive API, không gọi Google thật).
"""
import time

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.auth import (
    GFORMS_BASE_SCOPES,
    GFORMS_DRIVE_SCOPE,
    SESSION_COOKIE,
    build_gforms_auth_url,
    build_google_auth_url,
    decrypt_secret,
    encrypt_secret,
    sign_token,
)
from app.services.db import get_gforms_token, save_gforms_token
from app.services.gforms import (
    build_sync_payload,
    compute_gforms_post_stats,
    extract_form_id,
    hash_response_id,
    parse_form_schema,
    redact_pii,
    sanitize_response,
)

client = TestClient(app)
client.__enter__()

MOCK_FORM_JSON = {
    "formId": "1AbCdEfGhIjKlMnOpQrStUvWxYz123456",
    "info": {
        "title": "Khảo sát học phần CSDL - HK1 2026-2027",
        "description": "Khảo sát ý kiến sinh viên cuối học kỳ.",
    },
    "items": [
        {
            "itemId": "it1",
            "title": "Khoa / Bộ môn",
            "questionItem": {
                "question": {
                    "questionId": "q_khoa",
                    "choiceQuestion": {
                        "type": "DROP_DOWN",
                        "options": [{"value": "CNTT"}, {"value": "Kinh tế"}],
                    },
                }
            },
        },
        {
            "itemId": "it2",
            "title": "Giảng viên phụ trách",
            "questionItem": {
                "question": {
                    "questionId": "q_gv",
                    "choiceQuestion": {
                        "type": "RADIO",
                        "options": [{"value": "GV A01"}, {"value": "GV A02"}],
                    },
                }
            },
        },
        {
            "itemId": "it3",
            "title": "Bạn gặp khó khăn nào sau đây?",
            "questionItem": {
                "question": {
                    "questionId": "q_cb",
                    "choiceQuestion": {
                        "type": "CHECKBOX",
                        "options": [
                            {"value": "Thiếu tài liệu"},
                            {"value": "Phòng học nóng"},
                            {"isOther": True},
                        ],
                    },
                }
            },
        },
        {
            "itemId": "it4",
            "title": "Mức độ hài lòng chung (1–5)",
            "questionItem": {
                "question": {
                    "questionId": "q_scale",
                    "scaleQuestion": {"low": 1, "high": 5, "lowLabel": "Rất tệ", "highLabel": "Rất tốt"},
                }
            },
        },
        {
            "itemId": "it5",
            "title": "Nhận xét về giảng viên",
            "questionItem": {
                "question": {
                    "questionId": "q_text1",
                    "textQuestion": {"paragraph": True},
                }
            },
        },
        {
            "itemId": "it6",
            "title": "Góp ý về cơ sở vật chất",
            "questionItem": {
                "question": {
                    "questionId": "q_text2",
                    "textQuestion": {"paragraph": False},
                }
            },
        },
    ],
}

MOCK_RESPONSES_BATCH_1 = [
    {
        "responseId": "resp_raw_001",
        "respondentEmail": "sinhvien1@university.edu.vn",
        "lastSubmittedTime": "2026-12-20T08:00:00Z",
        "answers": {
            "q_khoa": {"textAnswers": {"answers": [{"value": "CNTT"}]}},
            "q_gv": {"textAnswers": {"answers": [{"value": "GV A01"}]}},
            "q_cb": {"textAnswers": {"answers": [{"value": "Phòng học nóng"}, {"value": "Máy chiếu quá mờ"}]}},
            "q_scale": {"textAnswers": {"answers": [{"value": "1"}]}},
            "q_text1": {"textAnswers": {"answers": [{"value": "Thầy giảng khó hiểu, liên hệ em sv1@gmail.com hoặc 0912345678"}]}},
            "q_text2": {"textAnswers": {"answers": [{"value": "Phòng học rất nóng và ồn"}]}},
        },
    },
    {
        "responseId": "resp_raw_002",
        "respondentEmail": "sinhvien2@university.edu.vn",
        "lastSubmittedTime": "2026-12-20T09:00:00Z",
        "answers": {
            "q_khoa": {"textAnswers": {"answers": [{"value": "CNTT"}]}},
            "q_gv": {"textAnswers": {"answers": [{"value": "GV A01"}]}},
            "q_cb": {"textAnswers": {"answers": [{"value": "Thiếu tài liệu"}]}},
            "q_scale": {"textAnswers": {"answers": [{"value": "3"}]}},
            "q_text1": {"textAnswers": {"answers": [{"value": "Môn học bình thường"}]}},
        },
    },
    {
        "responseId": "resp_raw_003",
        "respondentEmail": "sinhvien3@university.edu.vn",
        "lastSubmittedTime": "2026-12-20T10:00:00Z",
        "answers": {
            "q_khoa": {"textAnswers": {"answers": [{"value": "Kinh tế"}]}},
            "q_gv": {"textAnswers": {"answers": [{"value": "GV A02"}]}},
            "q_cb": {"textAnswers": {"answers": [{"value": "Thiếu tài liệu"}]}},
            "q_scale": {"textAnswers": {"answers": [{"value": "5"}]}},
            "q_text1": {"textAnswers": {"answers": [{"value": "Thầy dạy rất hay và nhiệt tình"}]}},
            "q_text2": {"textAnswers": {"answers": [{"value": "Phòng học sạch đẹp"}]}},
        },
    },
]

MOCK_RESPONSES_BATCH_2 = [
    {
        "responseId": "resp_raw_004",
        "respondentEmail": "sinhvien4@university.edu.vn",
        "lastSubmittedTime": "2026-12-21T10:00:00Z",
        "answers": {
            "q_khoa": {"textAnswers": {"answers": [{"value": "CNTT"}]}},
            "q_gv": {"textAnswers": {"answers": [{"value": "GV A01"}]}},
            "q_scale": {"textAnswers": {"answers": [{"value": "5"}]}},
            "q_text1": {"textAnswers": {"answers": [{"value": "Bài giảng rất dễ hiểu và bổ ích"}]}},
        },
    }
]


def test_ma_hoa_token_va_oauth_tang_dan(monkeypatch):
    monkeypatch.setenv("GFORMS_TOKEN_KEY", "khoa-ma-hoa-thu-nghiem-123456")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client-id")

    enc = encrypt_secret("1//refresh-token-bi-mat")
    assert enc.startswith("v1:")
    assert "refresh-token-bi-mat" not in enc
    assert decrypt_secret(enc) == "1//refresh-token-bi-mat"

    # Đổi khóa -> không giải mã được
    monkeypatch.setenv("GFORMS_TOKEN_KEY", "khoa-khac")
    assert decrypt_secret(enc) == ""

    # Đăng nhập cơ bản KHÔNG xin scope Forms
    login_url = build_google_auth_url("https://example.com/cb", "st1")
    assert "forms.body.readonly" not in login_url
    assert "forms.responses.readonly" not in login_url

    # Incremental OAuth xin scope chỉ đọc Forms (+ Drive tùy chọn)
    gf_url = build_gforms_auth_url("https://example.com/cb", "st2", login_hint="u@gmail.com", include_drive=True)
    assert "include_granted_scopes=true" in gf_url
    assert "access_type=offline" in gf_url
    for sc in GFORMS_BASE_SCOPES:
        assert sc.split("/")[-1] in gf_url
    assert GFORMS_DRIVE_SCOPE.split("/")[-1] in gf_url

    gf_no_drive = build_gforms_auth_url("https://example.com/cb", "st3", include_drive=False)
    assert "drive.metadata.readonly" not in gf_no_drive


def test_trich_form_id_va_chan_link_viewform():
    fid = "1AbCdEfGhIjKlMnOpQrStUvWxYz123456"
    assert extract_form_id(f"https://docs.google.com/forms/d/{fid}/edit") == fid
    assert extract_form_id(f"https://docs.google.com/forms/d/{fid}/edit#responses") == fid
    assert extract_form_id(fid) == fid

    with pytest.raises(ValueError, match="viewform"):
        extract_form_id("https://docs.google.com/forms/d/e/1FAIpQLSeXYZ123/viewform")

    with pytest.raises(ValueError):
        extract_form_id("https://example.com/not-a-form")


def test_an_danh_pii_va_bam_response_id():
    cleaned = redact_pii("Liên hệ test.user@hcmut.edu.vn hoặc +84 912 345 678 nhé")
    assert "test.user@hcmut.edu.vn" not in cleaned
    assert "912 345 678" not in cleaned
    assert "[email đã ẩn]" in cleaned
    assert "[SĐT đã ẩn]" in cleaned

    san = sanitize_response(MOCK_RESPONSES_BATCH_1[0], "form1")
    assert "respondentEmail" not in san
    assert san["response_hash"] == hash_response_id("resp_raw_001", "form1")
    assert "resp_raw_001" not in str(san)
    assert "sv1@gmail.com" not in str(san)
    assert "0912345678" not in str(san)


def test_anh_xa_cau_hoi_checkbox_thang_do_va_spearman():
    schema = parse_form_schema(MOCK_FORM_JSON)
    m = schema["goi_y_anh_xa"]
    assert m["q_khoa"] == "khoa"
    assert m["q_gv"] == "giang_vien"
    assert m["q_cb"] == "checkbox_thong_ke"
    assert m["q_scale"] == "thang_do"
    assert m["q_text1"] == "van_ban"
    assert m["q_text2"] == "van_ban"

    sanitized = [sanitize_response(r, schema["form_id"]) for r in MOCK_RESPONSES_BATCH_1]
    df, ctx = build_sync_payload(schema, sanitized, mapping=m)

    # Checkbox phương án sẵn ("Phòng học nóng", "Thiếu tài liệu") KHÔNG đưa vào mô hình;
    # nhưng phần chữ của mục "Khác" ("Máy chiếu quá mờ") ĐƯỢC đưa vào mô hình!
    texts = df["y_kien"].tolist()
    assert "Thiếu tài liệu" not in texts
    assert "Phòng học nóng" not in texts
    assert "Máy chiếu quá mờ" in texts

    # Cho phép nhiều câu hỏi văn bản và giữ tên câu hỏi riêng
    assert set(df["cau_hoi"].tolist()) == {
        "Nhận xét về giảng viên",
        "Góp ý về cơ sở vật chất",
        "Bạn gặp khó khăn nào sau đây? (Khác)",
    }

    # Thống kê checkbox
    assert len(ctx["checkbox_stats"]) == 1
    cb_st = ctx["checkbox_stats"][0]
    assert cb_st["tong_tra_loi"] == 3
    by_lbl = {o["nhan"]: o["so_luot"] for o in cb_st["lua_chon"]}
    assert by_lbl["Thiếu tài liệu"] == 2
    assert by_lbl["Phòng học nóng"] == 1

    # Giả lập kết quả dự đoán hoàn hảo khớp thang đo (1->Tiêu cực, 3->Trung tính, 5->Tích cực) -> Spearman rho = 1.0
    rhash_to_sent = {
        sanitized[0]["response_hash"]: "Tiêu cực",
        sanitized[1]["response_hash"]: "Trung tính",
        sanitized[2]["response_hash"]: "Tích cực",
    }
    pred_rows = []
    for idx, r in enumerate(df.to_dict("records")):
        pred_rows.append({
            "row_id": idx,
            "hop_le": True,
            "cam_xuc": rhash_to_sent[r["response_hash"]],
        })
    post = compute_gforms_post_stats(pd.DataFrame(pred_rows), ctx)
    assert len(post["per_question_stats"]) == 3
    assert len(post["scale_vs_sentiment"]) == 1
    sp = post["scale_vs_sentiment"][0]
    assert sp["so_cap_ghep"] == 3
    assert sp["spearman_rho"] == pytest.approx(1.0, abs=1e-4)


def test_api_gforms_dong_bo_tang_dan_va_ngat_ket_noi(monkeypatch):
    monkeypatch.setenv("GFORMS_TOKEN_KEY", "test-key-ci")
    email = "giangvien.test@gmail.com"
    tok_cookie = sign_token({"email": email, "name": "GV Test", "picture": ""})
    save_gforms_token(
        email=email,
        refresh_token_enc=encrypt_secret("refresh-fake"),
        access_token_enc=encrypt_secret("access-fake"),
        expires_at=int(time.time()) + 3600,
        scopes=" ".join([*GFORMS_BASE_SCOPES, GFORMS_DRIVE_SCOPE]),
    )

    monkeypatch.setattr("app.api.gforms.fetch_google_form", lambda fid, tok: MOCK_FORM_JSON)
    captured_after = []

    def fake_list_responses(fid, tok, after_time=""):
        captured_after.append(after_time)
        return MOCK_RESPONSES_BATCH_2 if after_time else MOCK_RESPONSES_BATCH_1

    monkeypatch.setattr("app.api.gforms.fetch_google_form_responses", fake_list_responses)
    monkeypatch.setattr(
        "app.api.gforms.list_drive_forms",
        lambda tok: [{"form_id": MOCK_FORM_JSON["formId"], "title": MOCK_FORM_JSON["info"]["title"], "modified_time": "2026-12-20T10:00:00Z", "edit_url": ""}],
    )

    cookies = {SESSION_COOKIE: tok_cookie}

    # 1. Status & Drive list
    r_st = client.get("/api/gforms/status", cookies=cookies)
    assert r_st.status_code == 200 and r_st.json()["da_ket_noi"] is True

    r_dr = client.get("/api/gforms/drive-forms", cookies=cookies)
    assert r_dr.status_code == 200 and len(r_dr.json()["danh_sach"]) == 1

    # 2. Inspect form
    r_in = client.post(
        "/api/gforms/inspect",
        json={"url_or_id": f"https://docs.google.com/forms/d/{MOCK_FORM_JSON['formId']}/edit"},
        cookies=cookies,
    )
    assert r_in.status_code == 200
    schema = r_in.json()
    assert len(schema["questions"]) == 6

    # 3. Đồng bộ lần 1
    r_s1 = client.post(
        "/api/gforms/sync",
        json={"form_id": MOCK_FORM_JSON["formId"], "mapping": schema["goi_y_anh_xa"], "auto_sync_hours": 6},
        cookies=cookies,
    )
    assert r_s1.status_code == 200
    j1 = r_s1.json()
    assert j1["tong_phan_hoi"] == 3
    assert j1["so_phan_hoi_moi"] == 3
    sync_id = j1["sync"]["id"]
    aid1 = j1["job"]["id"]

    # Chờ tác vụ nền phân tích xong và kiểm tra gforms_stats trên dashboard
    for _ in range(40):
        st = client.get(f"/api/analyses/{aid1}/status").json()
        if st["trang_thai"] == "hoan_thanh":
            break
        time.sleep(0.1)
    assert st["trang_thai"] == "hoan_thanh"
    dash = client.get(f"/api/analyses/{aid1}").json()
    assert "gforms_stats" in dash
    assert dash["gforms_stats"]["so_luot_tra_loi"] == 3
    assert len(dash["gforms_stats"]["checkbox_stats"]) == 1
    assert len(dash["gforms_stats"]["scale_vs_sentiment"]) == 1

    # 4. Đồng bộ lại (tăng dần theo lastSubmittedTime) -> chỉ lấy thêm 1 phản hồi mới, tổng 4
    r_s2 = client.post(f"/api/gforms/syncs/{sync_id}/resync", cookies=cookies)
    assert r_s2.status_code == 200
    j2 = r_s2.json()
    assert captured_after[-1] == "2026-12-20T10:00:00Z"
    assert j2["so_phan_hoi_moi"] == 1
    assert j2["tong_phan_hoi"] == 4

    # 5. Ngắt kết nối -> xóa token trong DB
    r_dc = client.post("/api/gforms/disconnect", cookies=cookies)
    assert r_dc.status_code == 200
    assert get_gforms_token(email) is None
