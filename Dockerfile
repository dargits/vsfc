FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MODELS_DIR=/srv/models \
    DATA_DIR=/srv/storage \
    MPLCONFIGDIR=/tmp/matplotlib \
    OMP_NUM_THREADS=2

WORKDIR /srv
# PyTorch bản CPU (nhẹ hơn nhiều so với bản có CUDA)
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY scripts/do_thoi_gian.py scripts/tao_du_lieu_demo.py ./scripts/
COPY data/tu_soan_100_chot.csv ./data/
COPY models/thong_tin_mo_hinh.json ./app/resources/thong_tin_mo_hinh.json
RUN useradd --create-home appuser \
    && mkdir -p /srv/models /srv/storage/analyses /tmp/matplotlib \
    && chown -R appuser /srv /tmp/matplotlib
USER appuser

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status==200 else 1)"
# 1 worker: mỗi worker nạp một bản mô hình vào RAM
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers"]
