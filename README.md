# Phân tích cảm xúc và chủ đề phản hồi tiếng Việt của sinh viên

Đồ án tốt nghiệp – **Bàn Hữu Sự** (DTC235200658, CNTT K22K) – GVHD: **TS. Trần Thị Xuân**
Trường Đại học Công nghệ Thông tin và Truyền thông – Đại học Thái Nguyên

Hệ thống phân loại mỗi câu phản hồi của sinh viên theo hai nhãn:

- **Cảm xúc**: tiêu cực · trung tính · tích cực
- **Chủ đề**: giảng viên · chương trình đào tạo · cơ sở vật chất · khác

So sánh ba hướng tiếp cận trên bộ dữ liệu UIT-VSFC (16.175 câu): **SVM + TF-IDF**, **BiLSTM** và **PhoBERT**, kèm **ứng dụng web** (FastAPI) cho phép phân tích một câu hoặc cả tệp khảo sát CSV.

## Kết quả chính (tập test UIT-VSFC, bài toán cảm xúc)

| Mô hình | Accuracy | macro-F1 | F1 lớp trung tính |
|---|---|---|---|
| SVM + TF-IDF | 88,69% | 0,7223 | 0,34 |
| BiLSTM (3 seed) | 89,48 ± 0,97% | 0,7623 ± 0,0039 | 0,44 |
| PhoBERT-base (lần chạy 1) | **93,90%** | **0,8460** | **0,63** |

Chi tiết thực nghiệm, bài toán chủ đề và phân tích lỗi: xem báo cáo đồ án và các notebook.

## Cấu trúc thư mục

```
├── app/                    # Ứng dụng web
│   ├── main.py             #   Web API: /predict, /predict-file, /download/{id}, /health
│   ├── predictor.py        #   nạp mô hình (PhoBERT hoặc SVM) và dự đoán
│   ├── preprocess.py       #   tiền xử lý 7 bước – dùng chung cho huấn luyện và ứng dụng
│   └── static/index.html   #   giao diện
├── notebooks/              # 01→08: khảo sát dữ liệu, tiền xử lý, SVM, BiLSTM, PhoBERT,
│                           #        tinh chỉnh, đánh giá tập tự soạn, đóng gói mô hình (Google Colab)
├── tests/                  # 17 ca kiểm thử API (tự tạo mô hình nhỏ nếu chưa có mô hình thật)
├── scripts/
│   ├── do_thoi_gian.py     #   đo thời gian xử lý (chỉ tiêu ≤ 3 s/câu, ≤ 5 phút/1.000 câu)
│   ├── tai_mo_hinh.sh      #   giải nén models_ung_dung.zip vào models/ (Linux/EC2)
│   └── windows/            #   chay_ung_dung.bat, cai_mo_hinh.bat/.ps1 cho Windows
├── models/                 # mô hình đã huấn luyện – KHÔNG đưa lên git (xem models/README.md)
├── data/                   # tập 100 câu tự soạn; UIT-VSFC tải bằng notebook 01
├── deploy/                 # nginx.conf, ec2_setup.sh
├── docs/TRIEN_KHAI_EC2.md  # hướng dẫn triển khai lên AWS EC2
├── Dockerfile, docker-compose.yml, .env.example
└── .github/workflows/ci.yml  # GitHub Actions: chạy kiểm thử + build Docker mỗi lần push
```

## Chạy trên máy cá nhân

Cần Python 3.10+ và thư mục `models/` đã có mô hình (xem [models/README.md](models/README.md)).

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/macOS: source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-dev.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Mở http://127.0.0.1:8000 (tài liệu API: http://127.0.0.1:8000/docs).
Trên Windows có thể bấm đúp `scripts\windows\chay_ung_dung.bat`.

Kiểm thử và đo thời gian:

```bash
pytest -v tests
python scripts/do_thoi_gian.py
```

## Chạy bằng Docker

```bash
cp .env.example .env
docker compose up -d --build      # app (FastAPI) + nginx, mở cổng 80
docker compose logs -f app        # xem nhật ký
```

Mở http://localhost. Thư mục `models/` được gắn vào container ở chế độ chỉ đọc.

## Triển khai lên AWS EC2

Tóm tắt (chi tiết trong [docs/TRIEN_KHAI_EC2.md](docs/TRIEN_KHAI_EC2.md)):

1. Tạo EC2 Ubuntu 24.04, **t3.medium** (4 GB RAM) để chạy PhoBERT, ổ 30 GB; mở cổng 22 (IP của bạn) và 80.
2. SSH vào máy, chạy `bash ec2_setup.sh https://github.com/<tai-khoan>/phan-tich-phan-hoi-sinh-vien.git`.
3. Chép `models_ung_dung.zip` lên máy bằng `scp` rồi `bash scripts/tai_mo_hinh.sh ~/models_ung_dung.zip`.
4. `docker compose up -d --build` → mở `http://<IP công khai>`.

## Đẩy mã nguồn lên GitHub

Tạo repo trống trên GitHub (không tick thêm README), sau đó trong thư mục dự án:

```bash
git init
git add .
git commit -m "Đồ án: phân tích cảm xúc và chủ đề phản hồi sinh viên"
git branch -M main
git remote add origin https://github.com/<tai-khoan>/phan-tich-phan-hoi-sinh-vien.git
git push -u origin main
```

`.gitignore` đã loại `models/`, dữ liệu UIT-VSFC, `.venv/` và các tệp `.zip`, nên không lo đẩy nhầm tệp 1 GB.

## Dữ liệu và trích dẫn

Bộ dữ liệu **UIT-VSFC** thuộc nhóm UIT NLP, không được phân phối lại trong repo này; notebook `01_khao_sat_du_lieu.ipynb` tự tải từ Hugging Face (`uitnlp/vietnamese_students_feedback`).

- K. V. Nguyen et al., "UIT-VSFC: Vietnamese Students' Feedback Corpus for Sentiment Analysis," KSE 2018.
- D. Q. Nguyen, A. T. Nguyen, "PhoBERT: Pre-trained language models for Vietnamese," Findings of EMNLP 2020.
