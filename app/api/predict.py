"""Router `/api/predict`: phân tích một câu kèm tùy chọn tách nhiều ý (F3) và giải thích (F4)."""
from __future__ import annotations

import time
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.services.analysis import LOW_CONF_LABEL, is_unaccented_text
from app.services.config_store import get_runtime_config
from app.services.explain import explain_sentence
from app.services.ratelimit import enforce_rate_limit
from app.services.splitting import analyze_clauses

router = APIRouter(prefix="/api", tags=["Dự đoán"])
MAX_API_CHARS = 1000


class PredictRequest(BaseModel):
    text: str
    explain: bool = False
    split: bool = False


@router.post("/predict")
def api_predict(body: PredictRequest, request: Request):
    from app.main import check_text, get_predictor

    enforce_rate_limit(request, "predict", 30)
    if len((body.text or "").strip()) > MAX_API_CHARS:
        raise HTTPException(
            400,
            f"Câu phản hồi vượt quá giới hạn {MAX_API_CHARS} ký tự. Vui lòng rút gọn trước khi phân tích.",
        )
    text, warn = check_text(body.text)
    pred = get_predictor()
    t0 = time.perf_counter()
    res = pred.predict([text])[0]
    warn_list = list(warn)

    if body.split:
        sp = analyze_clauses(text, pred.predict)
        res["nhieu_y"] = sp["nhieu_y"]
        res["cac_y"] = sp["cac_y"]
    else:
        res["nhieu_y"] = False
        res["cac_y"] = []

    if body.explain:
        ex = explain_sentence(text, pred, seg_text=res["sau_tien_xu_ly"])
        res["giai_thich"] = ex["giai_thich"]
        res["giai_thich_chu_de"] = ex["giai_thich_chu_de"]
        res["giai_thich_da_cat"] = ex["da_cat"]
        if ex["canh_bao_cat"]:
            warn_list.append(ex["canh_bao_cat"])
    else:
        res["giai_thich"] = []
        res["giai_thich_chu_de"] = []
        res["giai_thich_da_cat"] = False

    nguong = float(get_runtime_config()["review_low_conf"])
    cx_conf = max((res.get("cam_xuc_xac_suat") or {}).values(), default=1.0)
    cd_conf = max((res.get("chu_de_xac_suat") or {}).values(), default=1.0)
    can_xem_lai = (cx_conf < nguong) or (cd_conf < nguong)
    res["can_xem_lai"] = can_xem_lai
    res["nhan_kiem_tra"] = LOW_CONF_LABEL if can_xem_lai else ""
    res["khong_dau"] = is_unaccented_text(text)
    res["nguong_tin_cay"] = nguong
    res["canh_bao"] = warn_list
    res["thoi_gian_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return res
