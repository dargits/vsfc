"""
Ứng dụng web hỗ trợ phân tích khảo sát – phân loại cảm xúc và chủ đề phản hồi sinh viên.
Chạy: uvicorn app.main:app --host 0.0.0.0 --port 8000
Biến môi trường: MODELS_DIR, MODEL_CAM_XUC / MODEL_CHU_DE (phobert|svm), MAX_FILE_MB, MAX_ROWS
"""
import io
import logging
import os
from contextlib import asynccontextmanager
import re
import time
import uuid
from collections import OrderedDict
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .predictor import LABELS, Predictor
from .api.admin import router as admin_router
from .api.analyses import router as analyses_router
from .api.auth import router as auth_router
from .api.forms import router as forms_router
from .api.gforms import router as gforms_router, start_gforms_auto_sync_loop
from .api.predict import router as predict_router
from .api.reports import router as reports_router
from .api.review import router as review_router
from .services.config_store import is_demo_mode
from .services.db import init_db
from .services.ratelimit import enforce_rate_limit

MAX_CHARS = 1000          # câu dài hơn vẫn xử lý nhưng có cảnh báo (mô hình chỉ đọc tối đa 96 token)
MAX_FILE_MB = float(os.environ.get("MAX_FILE_MB", 5))
MAX_ROWS = int(os.environ.get("MAX_ROWS", 5000))
VI_CHARS = re.compile(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]")
VI_WORDS = {"thầy", "cô", "em", "môn", "học", "dạy", "rất", "không", "ko", "gv", "sv", "lớp", "bài", "phòng", "trường"}

log = logging.getLogger("uvicorn.error")
STATIC = Path(__file__).resolve().parent / "static"
predictor = None
RESULTS = OrderedDict()   # lưu tạm kết quả tệp để tải về (giữ 20 lần gần nhất)


def get_predictor():
    global predictor
    if predictor is None:
        predictor = Predictor()
        log.info("Đã nạp mô hình: %s", predictor.info())
    return predictor


@asynccontextmanager
async def lifespan(_app):
    init_db()
    get_predictor()   # nạp mô hình một lần khi khởi động
    start_gforms_auto_sync_loop()
    yield


app = FastAPI(title="Phân tích phản hồi sinh viên", version="2.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.include_router(predict_router)
app.include_router(analyses_router)
app.include_router(reports_router)
app.include_router(review_router)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(forms_router)
app.include_router(gforms_router)


def check_text(text: str):
    """Kiểm tra một câu; trả về (văn bản đã cắt khoảng trắng, danh sách cảnh báo) hoặc báo lỗi 400."""
    t = (text or "").strip()
    if not t:
        raise HTTPException(400, "Câu phản hồi đang để trống.")
    if not re.search(r"[0-9A-Za-zÀ-ỹđĐ]", t):
        raise HTTPException(400, "Câu phản hồi chỉ gồm ký tự đặc biệt, không có nội dung để phân tích.")
    warn = []
    if len(t) > MAX_CHARS:
        warn.append(f"Câu dài {len(t)} ký tự; mô hình chỉ xét phần đầu câu.")
    words = t.lower().split()
    if len(words) >= 3 and not VI_CHARS.search(t.lower()) and not (set(words) & VI_WORDS):
        warn.append("Văn bản có vẻ không phải tiếng Việt có dấu; kết quả có thể không chính xác.")
    return t, warn


class TextIn(BaseModel):
    text: str


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(STATIC / "favicon.svg", media_type="image/svg+xml")


@app.get("/form/{slug}", include_in_schema=False)
def public_form_page(slug: str):
    return FileResponse(STATIC / "form.html")


@app.get("/health")
def health():
    return {"trang_thai": "sẵn sàng", "mo_hinh": get_predictor().info(), "demo_mode": is_demo_mode()}


@app.post("/predict")
def predict(body: TextIn, request: Request):
    enforce_rate_limit(request, "predict", 30)
    text, warn = check_text(body.text)
    t0 = time.perf_counter()
    r = get_predictor().predict([text])[0]
    r["canh_bao"] = warn
    r["thoi_gian_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return r


def read_csv_any(raw: bytes) -> pd.DataFrame:
    for enc in ("utf-8-sig", "cp1258", "cp1252"):
        try:
            return pd.read_csv(io.BytesIO(raw), encoding=enc, dtype=str, keep_default_na=False)
        except UnicodeDecodeError:
            continue
        except pd.errors.ParserError as e:
            raise HTTPException(400, f"Tệp CSV bị lỗi định dạng: {e}")
    raise HTTPException(400, "Không đọc được bảng mã của tệp. Hãy lưu lại dưới dạng 'CSV UTF-8'.")


@app.post("/predict-file")
async def predict_file(request: Request, file: UploadFile = File(...), column: str = Form("")):
    enforce_rate_limit(request, "upload", 5)
    name = (file.filename or "").lower()
    if not name.endswith(".csv"):
        raise HTTPException(400, "Chỉ nhận tệp .csv. Trong Excel chọn Lưu dưới dạng → CSV UTF-8.")
    raw = await file.read()
    if len(raw) > MAX_FILE_MB * 1024 * 1024:
        raise HTTPException(400, f"Tệp lớn hơn {MAX_FILE_MB} MB.")
    df = read_csv_any(raw)
    if df.empty or len(df.columns) == 0:
        raise HTTPException(400, "Tệp không có dữ liệu.")
    if len(df) > MAX_ROWS:
        raise HTTPException(400, f"Tệp có {len(df)} dòng, vượt giới hạn {MAX_ROWS} dòng.")
    if not column:
        # đoán cột phản hồi: cột chữ có độ dài trung bình lớn nhất
        column = max(df.columns, key=lambda c: df[c].astype(str).str.len().mean())
    if column not in df.columns:
        raise HTTPException(400, f"Không có cột '{column}'. Các cột trong tệp: {', '.join(map(str, df.columns))}")

    t0 = time.perf_counter()
    texts = df[column].astype(str).str.strip()
    ok = texts.str.contains(r"[0-9A-Za-zÀ-ỹđĐ]", regex=True)
    out = df.astype(object).copy()
    cols = {task: [""] * len(df) for task in LABELS}
    conf = {task: [""] * len(df) for task in LABELS}
    idx = [i for i, v in enumerate(ok.tolist()) if v]
    if idx:
        preds = get_predictor().predict([texts.iloc[i] for i in idx])
        for task in LABELS:
            for i, p in zip(idx, preds):
                cols[task][i] = p[task]
                conf[task][i] = f"{max(p[task + '_xac_suat'].values()):.3f}"
    for i, v in enumerate(ok.tolist()):
        if not v:
            cols["cam_xuc"][i] = "(dòng trống – bỏ qua)"
    for task in LABELS:
        out[task] = cols[task]
        out[f"{task}_do_tin_cay"] = conf[task]
    elapsed = time.perf_counter() - t0

    valid = out[ok]
    stats = (pd.crosstab(valid["chu_de"], valid["cam_xuc"]).reindex(index=LABELS["chu_de"], columns=LABELS["cam_xuc"], fill_value=0)
             if len(valid) else pd.DataFrame(0, index=LABELS["chu_de"], columns=LABELS["cam_xuc"]))
    rid = uuid.uuid4().hex[:12]
    RESULTS[rid] = out
    while len(RESULTS) > 20:
        RESULTS.popitem(last=False)
    return {
        "id": rid, "cot_phan_hoi": column, "so_dong": int(len(df)), "so_dong_hop_le": int(ok.sum()),
        "so_dong_bo_qua": int((~ok).sum()), "thoi_gian_giay": round(elapsed, 2),
        "thong_ke": {cd: {cx: int(stats.loc[cd, cx]) for cx in LABELS["cam_xuc"]} for cd in LABELS["chu_de"]},
        "tong_cam_xuc": {cx: int((valid["cam_xuc"] == cx).sum()) for cx in LABELS["cam_xuc"]},
        "mau": out.head(200).to_dict("records"),
    }


@app.get("/download/{rid}")
def download(rid: str):
    if rid not in RESULTS:
        raise HTTPException(404, "Kết quả đã hết hạn, hãy phân tích lại tệp.")
    buf = io.StringIO()
    RESULTS[rid].to_csv(buf, index=False)
    data = buf.getvalue().encode("utf-8-sig")
    return StreamingResponse(io.BytesIO(data), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="ket_qua_phan_tich_{rid}.csv"'})
