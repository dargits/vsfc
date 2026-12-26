# Triển khai ứng dụng lên AWS EC2

Kiến trúc trên máy chủ: **Nginx (cổng 80) → FastAPI/Uvicorn (cổng 8000, trong Docker) → mô hình trong `models/`**.

## 1. Chọn cấu hình máy

| Chế độ | Loại máy gợi ý | RAM | Ghi chú |
|---|---|---|---|
| PhoBERT cho cả hai bài toán (khuyến nghị) | t3.medium trở lên | 4 GB | hai mô hình PhoBERT chiếm khoảng 2–3 GB RAM |
| Chỉ SVM (tiết kiệm) | t3.micro / t2.micro | 1 GB | đặt `MODEL_CAM_XUC=svm`, `MODEL_CHU_DE=svm` trong `.env`; độ chính xác thấp hơn |

- Hệ điều hành: **Ubuntu Server 24.04 LTS** (hoặc 22.04), kiến trúc x86_64.
- Ổ đĩa: **30 GB gp3** (ảnh Docker có PyTorch khoảng 2–3 GB, mô hình khoảng 1 GB).
- EC2 tính phí theo giờ chạy: xem giá trên trang AWS cho vùng bạn chọn và **Stop** máy khi không dùng.

## 2. Tạo máy (AWS Console → EC2 → Launch instance)

1. **Name**: `phan-tich-phan-hoi`.
2. **AMI**: Ubuntu Server 24.04 LTS. **Instance type**: t3.medium.
3. **Key pair**: tạo mới, tải tệp `.pem` về (ví dụ `E:\keys\phan-tich.pem`).
4. **Network settings → Security group**, thêm 2 luật vào (Inbound):
   - SSH, cổng 22, nguồn **My IP**.
   - HTTP, cổng 80, nguồn **Anywhere (0.0.0.0/0)**.
5. **Storage**: 30 GiB gp3 → **Launch instance**.
6. (Nên làm) **Elastic IPs → Allocate → Associate** với máy này, để IP không đổi sau mỗi lần Stop/Start.

## 3. Kết nối SSH từ Windows

Trong PowerShell (Windows 10/11 có sẵn `ssh` và `scp`):

```powershell
# chỉ cấp quyền đọc tệp khóa cho tài khoản của bạn (bắt buộc, nếu không ssh sẽ từ chối)
icacls E:\keys\phan-tich.pem /inheritance:r /grant:r "$($env:USERNAME):(R)"
ssh -i E:\keys\phan-tich.pem ubuntu@<IP-công-khai>
```

## 4. Cài đặt máy chủ

Trên EC2 (sau khi SSH vào):

```bash
curl -fsSL https://raw.githubusercontent.com/<tai-khoan>/phan-tich-phan-hoi-sinh-vien/main/deploy/ec2_setup.sh -o ec2_setup.sh
bash ec2_setup.sh https://github.com/<tai-khoan>/phan-tich-phan-hoi-sinh-vien.git
```

Script cài Docker + Compose, tạo swap 2 GB, clone mã nguồn vào `~/phan-tich-phan-hoi-sinh-vien` và tạo tệp `.env`.
Repo **riêng tư** thì dùng URL có token: `https://<token>@github.com/<tai-khoan>/<repo>.git`.

Sau khi chạy xong: **gõ `exit` rồi SSH lại** để dùng được lệnh `docker` không cần `sudo`.

## 5. Đưa mô hình lên máy chủ

Mô hình (~1 GB) không nằm trong git. Tạo tệp `models_ung_dung.zip` bằng `notebooks/08_dong_goi_mo_hinh.ipynb`, rồi chọn một trong hai cách:

**Cách A – chép từ máy Windows bằng scp** (PowerShell trên máy bạn):

```powershell
scp -i E:\keys\phan-tich.pem "$env:USERPROFILE\Downloads\models_ung_dung.zip" ubuntu@<IP-công-khai>:~/
```

Rồi trên EC2:

```bash
bash ~/phan-tich-phan-hoi-sinh-vien/scripts/tai_mo_hinh.sh ~/models_ung_dung.zip
```

**Cách B – qua GitHub Release** (tệp tối đa 2 GB): trên GitHub vào **Releases → Draft a new release**, kéo `models_ung_dung.zip` vào phần tệp đính kèm, Publish. Sau đó trên EC2:

```bash
bash ~/phan-tich-phan-hoi-sinh-vien/scripts/tai_mo_hinh.sh \
  https://github.com/<tai-khoan>/phan-tich-phan-hoi-sinh-vien/releases/download/<tag>/models_ung_dung.zip
```

(Repo riêng tư: đặt `export GITHUB_TOKEN=<token>` và dùng URL API của tệp Release.)

## 6. Chạy ứng dụng

```bash
cd ~/phan-tich-phan-hoi-sinh-vien
docker compose up -d --build     # lần đầu build mất khoảng 5–10 phút
docker compose ps                # app phải ở trạng thái "healthy"
docker compose logs -f app       # thấy "Đã nạp mô hình: {...}" là xong
```

Mở trình duyệt: **http://<IP-công-khai>**.

### Biến môi trường và lưu trữ dữ liệu bền vững (`DATA_DIR` / `./storage`)

Toàn bộ dữ liệu ghi bởi ứng dụng được gom về một thư mục duy nhất `DATA_DIR` (trong Docker mount `./storage:/srv/storage`), đảm bảo không mất khi chạy `docker compose up -d --build`:

- `storage/analyses/<id>/`: kết quả từng phiên phân tích (`meta.json`, `rows.csv`, `clauses.json`).
- `storage/vsfc.db`: cơ sở dữ liệu SQLite (người dùng, vai trò, biểu mẫu khảo sát, câu hỏi, câu trả lời, lịch sử).
- `storage/corrections.csv`: bản sửa nhãn từ hàng đợi duyệt.
- `storage/system_config.json`: cấu hình động lưu bởi Admin.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `DATA_DIR` | `/srv/storage` (local: `./storage`) | Thư mục gốc chứa toàn bộ dữ liệu bền vững |
| `MAX_ANALYSES` | `20` | Số phiên phân tích gần nhất được giữ lại trên đĩa |
| `MIN_N` | `10` | Số ý kiến tối thiểu để xếp hạng giảng viên/học phần và phát cảnh báo |
| `ALERT_NEG_PCT` | `40` | Ngưỡng % tiêu cực để cảnh báo |
| `ALERT_DELTA_PP` | `15` | Ngưỡng tăng điểm % tiêu cực so với học kỳ trước để cảnh báo |
| `MAX_FILE_MB` / `MAX_ROWS` | `5` / `5000` | Giới hạn kích thước và số dòng mỗi tệp khảo sát |

### Sao lưu dữ liệu hằng ngày bằng cron

Chạy thử sao lưu thủ công:

```bash
cd ~/vsfc
bash scripts/sao_luu.sh
```

Đặt lịch cron chạy hằng ngày lúc 02:00 sáng (giữ lại 14 ngày gần nhất trong `~/vsfc/backups/`):

```bash
crontab -e
# Thêm dòng sau:
0 2 * * * /bin/bash /home/ubuntu/vsfc/scripts/sao_luu.sh >> /home/ubuntu/vsfc/backups/sao_luu.log 2>&1
```

## 7. Vận hành

| Việc | Lệnh |
|---|---|
| Cập nhật mã nguồn mới | `git pull && docker compose up -d --build` |
| Thay mô hình | chạy lại `scripts/tai_mo_hinh.sh ...` rồi `docker compose restart app` |
| Xem nhật ký | `docker compose logs -f app` |
| Đo thời gian trên máy chủ | `docker compose exec app python scripts/do_thoi_gian.py` |
| Dừng ứng dụng | `docker compose down` |
| Kiểm tra RAM | `free -h` |

Container được đặt `restart: unless-stopped`, nên tự chạy lại khi máy EC2 khởi động lại.

## 8. Xử lý sự cố

| Hiện tượng | Nguyên nhân thường gặp |
|---|---|
| Trình duyệt không mở được trang | Security group chưa mở cổng 80, hoặc dùng `https://` thay vì `http://` |
| `app` không lên "healthy", log có `Killed` | thiếu RAM – dùng t3.medium hoặc chuyển sang chế độ SVM trong `.env` |
| Log báo `Không tìm thấy mô hình` | chưa giải nén mô hình vào `models/` (bước 5) |
| Nginx báo `502 Bad Gateway` lúc mới khởi động | app đang nạp mô hình, chờ 1–2 phút |
| `413 Request Entity Too Large` | tệp CSV lớn hơn 5 MB |

## 9. (Tùy chọn) Tên miền và HTTPS

Nếu có tên miền: trỏ bản ghi A về Elastic IP, sau đó có thể dùng Certbot với Nginx trên máy chủ, hoặc đặt Cloudflare phía trước để có HTTPS. Với mục đích demo đồ án, HTTP qua IP công khai là đủ.
