# Phân tích cảm xúc và chủ đề phản hồi tiếng Việt của sinh viên

Đồ án tốt nghiệp – **Bàn Hữu Sự** (DTC235200658, CNTT K22K) – GVHD: **TS. Trần Thị Xuân**
Trường Đại học Công nghệ Thông tin và Truyền thông – Đại học Thái Nguyên

Hệ thống phân loại mỗi câu phản hồi của sinh viên theo hai nhãn:

- **Cảm xúc**: tiêu cực · trung tính · tích cực
- **Chủ đề**: giảng viên · chương trình đào tạo · cơ sở vật chất · khác

So sánh ba hướng tiếp cận trên bộ dữ liệu UIT-VSFC (16.175 câu): **SVM + TF-IDF**, **BiLSTM** và **PhoBERT**, kèm **ứng dụng web** (FastAPI) hoàn chỉnh từ tệp khảo sát CSV/Excel đến báo cáo tổng hợp gửi khoa, giảng viên.

## Chức năng ứng dụng web

- **Phân tích tệp khảo sát CSV / Excel (.xlsx) & Dashboard**: tự đoán ghép cột (`giảng viên`, `học phần`, `khoa/bộ môn`, `học kỳ`), xử lý nền theo lô có thanh tiến độ, lưu kết quả trên đĩa (`RESULTS_DIR`), lọc đa chiều, biểu đồ cột chồng theo chủ đề, xu hướng theo học kỳ, bảng xếp hạng có ngưỡng `MIN_N` và danh sách cảnh báo.
- **Vấn đề nổi bật & Điểm mạnh**: trích cụm từ đặc trưng theo từng chủ đề bằng log-odds có làm trơn, gộp cụm trùng lặp, kèm 3 câu trích tiêu biểu.
- **Tách câu nhiều ý**: tách câu tương phản (`nhưng`, `tuy nhiên`, `;`, dấu `,` khi hai vế ≥ 3 từ), phân loại từng vế, cho phép đếm **theo câu** hoặc **theo ý**.
- **Giải thích dự đoán (Occlusion)**: tô màu mức độ ảnh hưởng từng từ đã tách cho cả PhoBERT và SVM, hỗ trợ từng câu và từng dòng trong bảng kết quả.
- **Xuất báo cáo Word (.docx) & CSV (UTF-8 BOM)**: báo cáo font Times New Roman gồm 6 mục kèm biểu đồ `matplotlib` đồng bộ bảng màu.
- **Dữ liệu minh họa & Chế độ demo (`DEMO_MODE=1`)**: `scripts/tao_du_lieu_demo.py` sinh 1.500 dòng có xu hướng rõ ràng (seed cố định); chế độ demo chỉ đọc không cần đăng nhập.
- **Tài khoản Google OAuth2, Phân quyền & Biểu mẫu khảo sát**: lưu trên SQLite (`DATA_DIR/vsfc.db`), lịch sử riêng từng tài khoản, vai trò `admin`/`giang_vien`/`user`, tạo biểu mẫu giống Google Form (xuất CSV, nhập file, phân tích AI trực tiếp) và bảng theo dõi sức khỏe máy chủ cho Admin.
- **Độ tin cậy thấp (`NGUONG_TIN_CAY`) & Trang "Về mô hình"**: tự gắn nhãn *"Cần xem lại"* khi xác suất thấp, đếm riêng câu không dấu trên dashboard; đọc `models/thong_tin_mo_hinh.json` vẽ F1 từng lớp và ma trận nhầm lẫn bằng Chart.js nội bộ.
- **Lưu trữ bền vững & Bảo mật**: gom toàn bộ dữ liệu vào `DATA_DIR` (`./storage:/srv/storage`), script sao lưu `scripts/sao_luu.sh`, giới hạn tần suất theo IP (HTTP 429), honeypot chống bot và cookie phiên `HttpOnly/Secure/SameSite=Lax`.

Chi tiết thuật toán và giới hạn: xem [docs/CHUC_NANG.md](docs/CHUC_NANG.md).

## Kết quả chính (tập test UIT-VSFC, bài toán cảm xúc)

| Mô hình | Accuracy | macro-F1 | F1 lớp trung tính |
|---|---|---|---|
| SVM + TF-IDF | 88,69% | 0,7223 | 0,34 |
| BiLSTM (3 seed) | 89,48 ± 0,97% | 0,7623 ± 0,0039 | 0,44 |
| PhoBERT-base (lần chạy 1) | **93,90%** | **0,8460** | **0,63** |

Chi tiết thực nghiệm, bài toán chủ đề và phân tích lỗi: xem báo cáo đồ án và các notebook.

## Hiệu năng thực tế trên CPU (16 luồng, 7,6 GB RAM)

| Mô hình (cả 2 bài toán) | 1 câu (TB / max) | 1.000 câu (`do_thoi_gian.py`) | 1.500 dòng demo (tắt / bật tách ý) | Đỉnh RAM tiến trình |
|---|---|---|---|---|
| SVM + TF-IDF | 12 ms / 17 ms | 1,0 s | — / 15,88 s | ~250 MB |
| PhoBERT | 159 ms / 173 ms | 29,7 s | 69,30 s / 80,01 s | 1.524,1 MB |

## Cấu trúc thư mục

```
├── app/                    # Ứng dụng web
│   ├── main.py             #   FastAPI: giữ nguyên endpoint cũ + gắn router /api/*
│   ├── predictor.py        #   nạp mô hình (PhoBERT hoặc SVM), khóa luồng và dự đoán theo lô
│   ├── preprocess.py       #   tiền xử lý 7 bước – dùng chung cho huấn luyện và ứng dụng
│   ├── api/                #   router: predict.py, analyses.py, reports.py
│   ├── services/           #   xử lý lõi thuần Python: splitting, explain, io_files, analysis, issues, report_docx
│   ├── resources/          #   stopwords_vi.txt (từ dừng tiếng Việt cho F2)
│   └── static/             #   index.html, css/app.css, js/*.js, vendor/chart.umd.min.js
├── notebooks/              # 01→08: khảo sát dữ liệu, tiền xử lý, SVM, BiLSTM, PhoBERT,
│                           #        tinh chỉnh, đánh giá tập tự soạn, đóng gói mô hình (Google Colab)
├── tests/                  # Kiểm thử API và từng chức năng F1–F6
├── scripts/
│   ├── do_thoi_gian.py     #   đo thời gian xử lý (chỉ tiêu ≤ 3 s/câu, ≤ 5 phút/1.000 câu)
│   ├── tao_du_lieu_demo.py #   sinh 1.500 dòng dữ liệu minh họa cho buổi bảo vệ
│   ├── tai_mo_hinh.sh      #   giải nén models_ung_dung.zip vào models/ (Linux/EC2)
│   └── windows/            #   chay_ung_dung.bat, cai_mo_hinh.bat/.ps1 cho Windows
├── models/                 # mô hình đã huấn luyện – KHÔNG đưa lên git (xem models/README.md)
├── data/                   # tập 100 câu tự soạn; UIT-VSFC tải bằng notebook 01
├── deploy/                 # nginx.conf, ec2_setup.sh
├── docs/
│   ├── CHUC_NANG.md        #   mô tả chức năng, thuật toán và giới hạn (phục vụ báo cáo đồ án)
│   └── TRIEN_KHAI_EC2.md   #   hướng dẫn triển khai lên AWS EC2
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
