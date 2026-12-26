# Mô tả chức năng, thuật toán và giới hạn hệ thống

Tài liệu này mô tả chi tiết các chức năng nâng cấp (F1–F6) của ứng dụng **Phân tích phản hồi sinh viên**, nhằm phục vụ trực tiếp cho cán bộ phụ trách khảo sát của trường đại học và làm cơ sở viết báo cáo đồ án tốt nghiệp.

---

## 1. Tổng quan kiến trúc nâng cấp

Hệ thống được tổ chức theo hướng tách biệt rõ tầng giao diện (HTML/CSS/JS thuần, Chart.js vendored không dùng CDN), tầng API (FastAPI) và tầng xử lý lõi (`app/services/`, thuần Python, không phụ thuộc FastAPI để dễ kiểm thử độc lập):

- **Tiền xử lý dùng chung**: Mọi chức năng mới đều gọi trực tiếp quy trình 7 bước trong `app/preprocess.py` (chuẩn hóa Unicode NFC, dấu thanh, thay token ẩn danh `tên_riêng`, rút gọn ký tự lặp, mở rộng viết tắt, bỏ ký tự đặc biệt, tách từ `underthesea`).
- **Tương thích ngược**: Các endpoint cũ (`/predict`, `/predict-file`, `/download/{id}`, `/health`) được giữ nguyên hành vi.
- **An toàn luồng trên CPU (1 worker Uvicorn)**: Mọi lời gọi mô hình trong `Predictor` được bảo vệ bằng `threading.Lock`, đảm bảo các yêu cầu tương tác (`/api/predict`) và tác vụ nền (`ThreadPoolExecutor` 1 luồng) không gọi mô hình đồng thời gây tranh chấp bộ nhớ trên máy chủ EC2 `t3.medium` (4 GB RAM).
- **Lưu trữ nhẹ**: Kết quả từng phiên phân tích lưu dưới dạng tệp văn bản chuẩn (`meta.json`, `rows.csv` UTF-8, `clauses.json`) trong `RESULTS_DIR` (mặc định `./outputs/analyses/<id>/`), không dùng `parquet`/`pyarrow` để giữ ảnh Docker gọn nhẹ.

---

## 2. Chi tiết từng chức năng và thuật toán

### F1. Phân tích tệp khảo sát có thông tin bổ sung & Dashboard
- **Đọc tệp và ghép cột (`app/services/io_files.py`)**:
  - Hỗ trợ cả `.csv` (tự thử các bảng mã `utf-8-sig`, `cp1258`, `cp1252`) và `.xlsx` (`openpyxl`).
  - Tự động đoán cột bằng cách chuẩn hóa tiêu đề (bỏ dấu tiếng Việt, chuyển chữ thường, gom ký tự đặc biệt thành `_`) rồi so khớp với bộ từ đồng nghĩa cho 5 vai trò: `y_kien` (bắt buộc), `giang_vien`, `hoc_phan`, `khoa`, `hoc_ky`. Nếu không khớp tiêu đề cho cột phản hồi, hệ thống chọn cột có độ dài văn bản trung bình lớn nhất. Người dùng kiểm tra và chỉnh lại trước khi chạy.
- **Tác vụ nền (`app/services/analysis.py`)**:
  - `POST /api/analyses` trả `id` ngay lập tức và đưa công việc vào `ThreadPoolExecutor(max_workers=1)` (không chạy CPU-bound trong event loop của FastAPI).
  - Dự đoán theo lô (`BATCH_SIZE`, mặc định 48 câu/lô), cập nhật tiến độ sau từng lô để `GET /api/analyses/{id}/status` trả `%` và số dòng đã xử lý theo thời gian thực.
  - Tự động giữ tối đa `MAX_ANALYSES` (mặc định 20) phiên gần nhất trên đĩa và trong bộ nhớ; đọc lại được sau khi khởi động lại container.
- **Dashboard, xếp hạng và cảnh báo**:
  - Bộ lọc đa chiều (`khoa`, `hoc_ky`, `giang_vien`, `hoc_phan`, `chu_de`, `cam_xuc`) và chế độ đếm (`theo câu` / `theo ý`) áp dụng đồng bộ cho KPI, biểu đồ cột chồng theo chủ đề, biểu đồ xu hướng học kỳ, bảng xếp hạng, cảnh báo và trích vấn đề nổi bật.
  - **Ngưỡng tin cậy mẫu `MIN_N`** (mặc định 10): giảng viên hoặc học phần có ít hơn `MIN_N` ý kiến không đưa vào xếp hạng và hiển thị `"Chưa đủ dữ liệu (< 10 ý kiến)"` nhằm tránh sai lệch thống kê do cỡ mẫu nhỏ.
  - **Cảnh báo**: tự động liệt kê giảng viên/học phần có đủ `MIN_N` ý kiến và thỏa một trong hai điều kiện:
    1. Tỉ lệ tiêu cực $\ge$ `ALERT_NEG_PCT` (mặc định 40%).
    2. Tỉ lệ tiêu cực tăng $\ge$ `ALERT_DELTA_PP` (mặc định 15 điểm phần trăm) so với học kỳ ngay trước đó (cả hai học kỳ đều có $\ge$ `MIN_N` ý kiến).

### F2. Trích vấn đề nổi bật và điểm mạnh (`app/services/issues.py`)
- **Trích cụm từ**: Trên cột `sau_tien_xu_ly` (`text_seg`), trích tập unigram và bigram theo cấp độ câu (mỗi câu tính tối đa 1 lần cho mỗi cụm), loại bỏ từ dừng tiếng Việt (`app/resources/stopwords_vi.txt`), ký hiệu `tên_riêng`, ký tự đơn và số thuần túy; yêu cầu xuất hiện tối thiểu 3 câu.
- **Chấm điểm bằng Log-odds có làm trơn (Dirichlet prior, chuẩn hóa z-score)**:
  Với mỗi chủ đề $t$ và cảm xúc đích $s \in \{\text{Tiêu cực}, \text{Tích cực}\}$, gọi $I$ là tập câu thuộc $(t, s)$ và $J$ là phần còn lại của tập dữ liệu đang lọc. Với mỗi cụm từ $w$, đặt prior $\alpha_w = 1 + 0{,}05 \cdot c_{\text{tổng}}(w)$ và $\alpha_0 = |V| + 0{,}05 \cdot N_{\text{tổng}}$:
  $$\delta_w = \ln\frac{y_{I,w} + \alpha_w}{n_I + \alpha_0 - y_{I,w} - \alpha_w} - \ln\frac{y_{J,w} + \alpha_w}{n_J + \alpha_0 - y_{J,w} - \alpha_w}$$
  $$\sigma_w^2 = \frac{1}{y_{I,w} + \alpha_w} + \frac{1}{y_{J,w} + \alpha_w}, \qquad z_w = \frac{\delta_w}{\sqrt{\sigma_w^2}}$$
  Cách tính này giúp ưu tiên các cụm từ vừa **đặc trưng** cho nhóm $(t, s)$ vừa có **tần suất đủ lớn**, tránh tình trạng từ hiếm bị thổi phồng điểm số.
- **Gộp cụm trùng lặp**: Khi một cụm là tập con từ của cụm khác (ví dụ `máy_chiếu` và `máy_chiếu mờ`) và tập câu chứa chúng trùng nhau $\ge 60\%$ trên tập nhỏ hơn, hệ thống gộp lại (ưu tiên cụm bigram nếu nó phủ $\ge 65\%$ tập câu của unigram).
- **Đầu ra**: Top 5 vấn đề nổi bật (Tiêu cực) và Top 5 điểm mạnh (Tích cực) cho mỗi chủ đề, kèm số lượt nhắc, % trên số câu cùng cảm xúc của chủ đề, và tối đa 3 câu tiêu biểu có xác suất cao nhất.

### F3. Tách câu nhiều ý (`app/services/splitting.py`)
- **Quy tắc tách thuần ngôn ngữ**:
  1. Tách theo dấu chấm phẩy `;` (mỗi vế tối thiểu 2 từ).
  2. Tách theo liên từ tương phản (`nhưng mà`, `tuy nhiên`, `nhưng`, `song`, `tuy ... nhưng`, `còn` có kiểm tra ngữ cảnh để không tách nhầm các phó từ như `không còn`, `vẫn còn`, `còn lại`), mỗi vế tối thiểu 2 từ.
  3. Tách theo dấu phẩy `,` **chỉ khi cả hai vế đều có ít nhất 3 từ**.
  4. Không tách câu quá ngắn (ví dụ `"ok"`, `"cô dạy không nhiệt tình lắm"`).
- **Đánh dấu nhiều ý**: Dự đoán cảm xúc và chủ đề cho từng vế. Chỉ đánh dấu câu là `"nhiều ý"` khi có từ 2 vế trở lên **và** các vế khác nhau về cảm xúc hoặc chủ đề.

### F4. Giải thích dự đoán bằng Occlusion (`app/services/explain.py`)
- **Thuật toán**: Trên danh sách từ đã tách $W = [w_1, \dots, w_k]$ (giới hạn tối đa 40 từ đầu; nếu dài hơn thì cắt và trả cảnh báo), lần lượt tạo $k$ biến thể bằng cách bỏ từng từ $w_i$ rồi dự đoán toàn bộ trong **một lô duy nhất**:
  $$\text{mức\_độ}(w_i) = P_{\text{gốc}}(\hat{y}) - P_{\text{bỏ } w_i}(\hat{y})$$
  - Giá trị dương: bỏ từ $w_i$ làm giảm xác suất lớp dự đoán $\hat{y}$ $\Rightarrow$ từ $w_i$ đẩy dự đoán về nhãn $\hat{y}$.
  - Giá trị âm: từ $w_i$ có xu hướng chống lại nhãn $\hat{y}$.
- **Hiệu năng**: Hoạt động đồng nhất trên cả PhoBERT và SVM + TF-IDF; chỉ tính theo yêu cầu cho từng câu (`/api/predict` hoặc nút **"Giải thích"** từng dòng trên bảng), không chạy hàng loạt cho cả tệp để tránh quá tải CPU.

### F5. Xuất báo cáo Word và CSV (`app/services/report_docx.py`)
- `GET /api/analyses/{id}/report.docx`: Sinh báo cáo `.docx` bằng `python-docx`, thống nhất font **Times New Roman**, chèn biểu đồ PNG vẽ bằng `matplotlib` (backend `Agg`, đồng bộ bảng màu giao diện: Tiêu cực `#c0392b`, Trung tính `#7f8c8d`, Tích cực `#2e8b57`), đầy đủ 6 mục theo bộ lọc đang áp dụng.
- `GET /api/analyses/{id}/export.csv`: Xuất CSV mã hóa UTF-8 có BOM (`utf-8-sig`) để mở trực tiếp trên Excel không lỗi phông tiếng Việt, kèm nhãn, độ tin cậy và cờ `Nhiều ý`.

### F6. Dữ liệu minh họa cho buổi bảo vệ (`scripts/tao_du_lieu_demo.py`)
- Sinh 1.500 dòng với seed cố định (`2025`), ưu tiên lấy câu từ `data/test_clean.csv` nếu có, nếu không dùng `data/tu_soan_100_chot.csv` kèm biến đổi nhẹ.
- Cố ý tạo các tín hiệu rõ ràng (học phần Mạng máy tính / GV A04 tăng mạnh tỉ lệ tiêu cực ở HK1 2025-2026; GV A01 được khen nhiều; GV A10 chỉ có 6 ý kiến dưới ngưỡng `MIN_N`; ~12% câu nhiều ý).
- Luôn ghi rõ `"Dữ liệu minh họa – không phải khảo sát thật"` trong tệp dữ liệu, trên banner giao diện và trong tiêu đề báo cáo Word.

### F7. Nhập dữ liệu từ Google Sheets (`app/services/gsheets.py`)
- Cho phép dán đường dẫn Google Sheets đã bật chia sẻ *"Bất kỳ ai có đường liên kết"* (Người xem); hệ thống tự kiểm tra tên miền `docs.google.com` (chống SSRF), tách `spreadsheet_id` và `gid` rồi chuyển sang liên kết xuất CSV (`/export?format=csv&gid=...`).
- Tự phát hiện trường hợp sheet chưa chia sẻ công khai (HTTP 401/403, chuyển hướng sang trang đăng nhập `accounts.google.com` hoặc nội dung trả về là HTML) để báo lỗi tiếng Việt rõ ràng. Đây là ngoại lệ duy nhất gọi mạng ra ngoài.

### F8. Hàng đợi duyệt & Lưu bản sửa nhãn (`app/services/review.py`)
- Liệt kê các câu cần ưu tiên kiểm tra: câu có độ tin cậy cảm xúc hoặc chủ đề thấp (`< NGUONG_TIN_CAY`, mặc định `0,6`, cấu hình được trong Admin) hoặc câu tiêu cực mạnh (`>= REVIEW_STRONG_NEG`, mặc định `0,85`).
- Các câu có xác suất lớn nhất `< NGUONG_TIN_CAY` được gắn nhãn **`Cần xem lại`**, tự động đưa vào hàng đợi duyệt và đếm riêng trên dashboard (kèm đếm riêng **câu không dấu**).
- Lưu bản sửa vào `<DATA_DIR>/corrections.csv` (UTF-8 BOM) và hỗ trợ tùy chọn **"Dùng nhãn đã sửa"** trên Dashboard, Vấn đề nổi bật và Báo cáo Word/CSV.

### F9. Lưu trữ bền vững, Bảo mật, Phân quyền, Biểu mẫu & Trang Về mô hình
- **Lưu trữ bền vững (`app/services/storage.py`)**: Mọi dữ liệu ghi ra đĩa được gom về một thư mục duy nhất `DATA_DIR` (mặc định `./storage`, mount `./storage:/srv/storage` trong `docker-compose.yml`): `analyses/<id>/` (phiên phân tích), `vsfc.db` (CSDL SQLite gồm `users`, `analyses`, `forms`, `form_questions`, `form_responses`), `corrections.csv` và `system_config.json`. Kèm `scripts/sao_luu.sh` nén sao lưu theo ngày giờ.
- **Bảo mật (`app/services/ratelimit.py`, `app/api/auth.py`, `app/api/admin.py`)**:
  - Đăng nhập Google OAuth2; cookie phiên đặt cờ `HttpOnly`, `Secure` (HTTPS / `COOKIE_SECURE=1`), `SameSite=Lax`.
  - Phân quyền 3 vai trò (`admin`, `giang_vien`, `user`); mọi endpoint `/api/admin/*` bắt buộc vai trò `admin` (`401`/`403`).
  - Giới hạn tần suất theo IP trong bộ nhớ: `/predict` & `/api/predict` (30 lần/phút), `/predict-file` & `/api/analyses` (5 lần/phút), `/api/forms/public/{slug}/submit` (10 lần/phút) — vượt trả HTTP `429`.
  - Giới hạn độ dài 1.000 ký tự trên `/api/predict`; biểu mẫu công khai có trường honeypot chống bot.
- **Chế độ demo (`DEMO_MODE=1`)**: Cho phép xem **Tổng quan**, **Phân tích một câu**, **Vấn đề nổi bật**, **Báo cáo** với dữ liệu minh họa không cần đăng nhập (chỉ đọc, chặn sửa/xóa) và hiện banner *"Chế độ demo"*.
- **Tiền xử lý `ABBREV_V2` (`ABBREV_VERSION=v2`)**: Mở rộng từ điển viết tắt GenZ/sinh viên (giữ nguyên `ABBREV` v1, không thêm `"đt"`, quy tắc `\d+p → phút`).
- **Trang "Về mô hình" (`/api/model-info`)**: Đọc `models/thong_tin_mo_hinh.json`, hiển thị Accuracy/Macro-F1, biểu đồ F1 từng lớp & ma trận nhầm lẫn bằng Chart.js nội bộ, dữ liệu/ngày huấn luyện và mục "Giới hạn đã biết".

### F10. Cải tiến giao diện và tiện ích vận hành
- **Trang trống & chế độ demo**: Trong `DEMO_MODE=1`, Tổng quan tự động mở bộ dữ liệu minh họa. Trang trống có dải giới thiệu quy trình 3 bước (*Tải khảo sát → Tự phân loại cảm xúc & chủ đề → Vấn đề nổi bật & báo cáo*) và 3 chỉ số lấy từ `models/thong_tin_mo_hinh.json` (`macro-F1 cảm xúc`, `macro-F1 chủ đề`, `thời gian dự đoán trung bình`).
- **Sidebar & thương hiệu thống nhất**: Thống nhất tên ứng dụng **"Phân tích phản hồi sinh viên"** ở thanh bên, `<title>` và báo cáo Word; chân sidebar ghi **"Đồ án tốt nghiệp – Bàn Hữu Sự"**. Mục **Biểu mẫu khảo sát** và **Quản trị** luôn hiển thị, kèm biểu tượng ổ khóa và tooltip *"Đăng nhập để dùng"* khi chưa đủ quyền. Responsive dưới `768px`: thanh bên thu gọn thành menu gập, bảng và biểu đồ cuộn ngang không tràn màn hình.
- **Câu tóm tắt tự động đầu Tổng quan**: Sinh theo mẫu từ số liệu thực tế (không dùng LLM), tự cập nhật theo bộ lọc: tổng số phản hồi, tỉ lệ tiêu cực, chủ đề nhiều tiêu cực nhất kèm 2–3 cụm từ nổi bật từ F2, và cảnh báo tăng đột biến mạnh nhất nếu có.
- **Tải tệp mẫu Excel (`GET /api/analyses/template.xlsx`)**: Sinh tệp `.xlsx` gồm 5 cột chuẩn (`Khoa`, `Học kỳ`, `Giảng viên`, `Học phần`, `Ý kiến phản hồi`) và 5 dòng ví dụ.
- **So sánh 2 phiên phân tích (`GET /api/analyses/compare`)**: Đặt cạnh nhau tỉ lệ cảm xúc theo chủ đề giữa hai phiên, tô màu chênh lệch tiêu cực (tăng đỏ, giảm xanh) và liệt kê cụm vấn đề mới xuất hiện ở phiên sau.
- **Phím tắt Hàng đợi duyệt**: Hỗ trợ thao tác nhanh `1`/`2`/`3` (cảm xúc), `Q`/`W`/`E`/`R` (chủ đề), `Enter` (lưu), `N` (bỏ qua) kèm thanh gợi ý ngay trên giao diện.

### F11. Đồng bộ Google Forms (`app/services/gforms.py`, `app/api/gforms.py`)
- **Luồng OAuth tăng dần (Incremental Authorization)**:
  - Đăng nhập cơ bản (`/api/auth/google/login`) chỉ xin `openid email profile`, **không** xin quyền Google Forms ngay từ đầu.
  - Khi người dùng bấm **"Kết nối Google Forms"** (`/api/gforms/oauth/connect`), hệ thống xin bổ sung các scope **chỉ đọc**: `forms.body.readonly`, `forms.responses.readonly` và tùy chọn `drive.metadata.readonly` (chỉ để liệt kê form từ Drive) với `include_granted_scopes=true`, `access_type=offline`.
  - `refresh_token` và `access_token` được **mã hóa** (Encrypt-then-MAC với HMAC-SHA256 dùng khóa `GFORMS_TOKEN_KEY` trong `.env`) trước khi lưu vào bảng `gforms_tokens` trong `<DATA_DIR>/vsfc.db`. Nút **"Ngắt kết nối"** xóa toàn bộ token đã lưu.
- **Chọn biểu mẫu & kiểm tra quyền**:
  - Hỗ trợ chọn từ danh sách Google Forms trong Google Drive (`mimeType='application/vnd.google-apps.form'`) hoặc dán trực tiếp link sửa form (`/forms/d/<id>/edit`).
  - Google Forms API chỉ cho phép đọc câu trả lời với biểu mẫu mà tài khoản có **quyền chỉnh sửa**; nếu dán link công khai `/viewform` hoặc thiếu quyền (HTTP 403/404), hệ thống báo lỗi tiếng Việt rõ ràng.
- **Ánh xạ câu hỏi theo kiểu (tự đề xuất, người dùng sửa được trước khi đồng bộ)**:
  - `textQuestion` (trả lời ngắn / đoạn văn) → đưa vào mô hình phân loại cảm xúc & chủ đề; hỗ trợ nhiều câu hỏi văn bản và hiển thị bảng phân tích riêng từng câu hỏi.
  - `choiceQuestion` (`RADIO` / `DROP_DOWN`) → tự đoán ánh xạ sang các cột lọc (`Khoa`, `Học kỳ`, `Giảng viên`, `Học phần`).
  - `choiceQuestion` (`CHECKBOX`) → thống kê tỉ lệ chọn từng phương án, **không đưa các lựa chọn có sẵn vào mô hình cảm xúc/chủ đề** vì các cụm lựa chọn cố định thường là từ khóa rời rạc, thiếu ngữ cảnh câu và làm méo phân bố cảm xúc cũng như log-odds trích vấn đề; riêng phần chữ tự nhập của mục **"Khác"** (`isOther`) được tách riêng và đưa vào mô hình.
  - `scaleQuestion` và lưới đánh giá (`questionGroupItem`) → thống kê điểm trung bình, độ lệch chuẩn, phân bố mức điểm; hiển thị biểu đồ **"Điểm hài lòng × Cảm xúc dự đoán"** và tính hệ số tương quan **Spearman** ($\rho$, $p$-value) giữa điểm thang đo và cảm xúc dự đoán (quy đổi Tiêu cực = 0, Trung tính = 1, Tích cực = 2).
- **Bảo vệ quyền riêng tư**: Không lưu `respondentEmail`, tự động che email và số điện thoại trong nội dung câu trả lời bằng regex (`[email đã ẩn]`, `[SĐT đã ẩn]`), và chỉ lưu `responseId` đã băm SHA-256.
- **Đồng bộ tăng dần & tự động định kỳ**: Nút **"Đồng bộ lại"** gọi `responses.list` với bộ lọc `timestamp > lastSubmittedTime` để chỉ tải câu trả lời mới, ghép với dữ liệu đã ẩn danh trước đó và đẩy trực tiếp vào luồng phân tích sẵn có (Dashboard, Vấn đề nổi bật, Báo cáo Word, Hàng đợi duyệt). Có tùy chọn tự đồng bộ mỗi N giờ (1–24 giờ) chạy trên thread nền.
- **Giới hạn chế độ Testing của Google OAuth**: Khi ứng dụng Google Cloud đang ở trạng thái *Testing* (chưa xác minh ứng dụng công khai với Google), chỉ các email nằm trong danh sách *Test users* (tối đa 100 tài khoản) mới kết nối được, và `refresh_token` sẽ tự hết hạn sau **7 ngày** (cần bấm *"Kết nối Google Forms"* lại để cấp mới). Trình tạo biểu mẫu nội bộ cũ được ẩn khỏi menu chính nhưng vẫn giữ nguyên mã nguồn.

---

## 3. Kết quả đo hiệu năng và bộ nhớ thực tế (CPU)

Đo thực tế trên máy cục bộ: **CPU Intel64 Family 6 Model 186 Stepping 2 (16 luồng)** · **RAM 7,6 GB** · **Python 3.11.9 (chỉ chạy CPU, không GPU)** · `psutil` đo bộ nhớ tiến trình.

| Cấu hình mô hình | 1 câu (TB / chậm nhất) | 1.000 câu (`do_thoi_gian.py`) | 1.500 dòng demo (tắt tách ý) | 1.500 dòng demo (bật tách ý) | Đỉnh RAM tiến trình (Peak) |
|---|---|---|---|---|---|
| **SVM + TF-IDF** (cả 2 bài toán) | 12 ms / 17 ms | 1,0 giây | — | 15,88 giây | ~250 MB |
| **PhoBERT** (cả 2 bài toán) | **159 ms / 173 ms** | **29,7 giây** | **69,30 giây** | **80,01 giây** | **1.524,1 MB** |

- Thời gian nạp 2 mô hình PhoBERT lúc khởi động: **20,48 giây** (RSS sau khi nạp: **1.471,4 MB**, Peak sau khi chạy 1.500 dòng: **1.524,1 MB**) — nằm gọn trong giới hạn 4 GB RAM của EC2 `t3.medium` (1 worker Uvicorn).
- Cả PhoBERT và SVM đều đạt chỉ tiêu hiệu năng (`≤ 3 giây/câu` và `≤ 5 phút/1.000 câu`); bật tách câu nhiều ý trên 1.500 dòng với PhoBERT chỉ tốn thêm khoảng **10,7 giây** nhờ gom các vế tách được và dự đoán theo lô (`batch_size=48`).

---

## 4. Giới hạn và lưu ý

1. **Giới hạn ngữ cảnh mô hình**: PhoBERT chỉ đọc tối đa 96 token; các câu rất dài được cảnh báo trên giao diện và giải thích occlusion chỉ xét tối đa 40 từ đầu.
2. **Tách câu dựa trên quy tắc**: Quy tắc tách liên từ xử lý tốt các mẫu tương phản phổ biến nhưng không thay thế phân tích cú pháp sâu trong trường hợp câu viết thiếu dấu câu hoặc teencode phức tạp.
3. **Log-odds phụ thuộc ngữ liệu hiện tại**: Khi người dùng lọc phạm vi quá hẹp (chỉ còn vài câu hoặc chỉ còn 1 nhãn cảm xúc/chủ đề duy nhất), độ phân biệt thống kê giảm và hệ thống tự động chuyển sang xếp hạng theo tần suất.
4. **Độ tin cậy SVM**: `LinearSVC` không sinh xác suất hậu nghiệm trực tiếp; giá trị độ tin cậy là ước lượng bằng softmax của điểm quyết định.
5. **Kết quả mang tính tham khảo**: Cán bộ khảo sát nên đối chiếu các câu trích tiêu biểu và phản hồi gốc trước khi đưa ra kết luận hành chính.
