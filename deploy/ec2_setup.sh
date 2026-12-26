#!/usr/bin/env bash
# Cài đặt máy chủ EC2 (Ubuntu 22.04/24.04) để chạy ứng dụng bằng Docker Compose.
# Cách dùng (trên EC2):
#   curl -fsSL https://raw.githubusercontent.com/<tai-khoan>/<repo>/main/deploy/ec2_setup.sh -o ec2_setup.sh
#   bash ec2_setup.sh https://github.com/<tai-khoan>/<repo>.git
set -euo pipefail

REPO_URL="${1:-}"
APP_DIR="${APP_DIR:-$HOME/phan-tich-phan-hoi-sinh-vien}"
[ -z "$REPO_URL" ] && { echo "Cách dùng: bash ec2_setup.sh <URL repo GitHub>"; exit 1; }

echo "==> 1/4 Cập nhật hệ thống và cài git, unzip"
sudo apt-get update -y
sudo apt-get install -y git unzip curl

echo "==> 2/4 Cài Docker + Docker Compose plugin"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
fi
sudo systemctl enable --now docker

echo "==> 3/4 Tạo swap 2 GB (tránh thiếu RAM khi nạp PhoBERT)"
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "==> 4/4 Tải mã nguồn"
if [ -d "$APP_DIR/.git" ]; then git -C "$APP_DIR" pull; else git clone "$REPO_URL" "$APP_DIR"; fi
mkdir -p "$APP_DIR/models" "$APP_DIR/storage/analyses" "$APP_DIR/backups"
chmod -R 775 "$APP_DIR/storage" "$APP_DIR/backups"
[ -f "$APP_DIR/.env" ] || cp "$APP_DIR/.env.example" "$APP_DIR/.env"

cat <<MSG

XONG phần cài đặt. Các bước tiếp theo:
  1. Đưa mô hình lên máy chủ (chọn một cách, xem docs/TRIEN_KHAI_EC2.md):
       - từ máy Windows:  scp -i khoa.pem models_ung_dung.zip ubuntu@<IP>:~/
         rồi trên EC2:     bash $APP_DIR/scripts/tai_mo_hinh.sh ~/models_ung_dung.zip
       - hoặc từ một URL:  bash $APP_DIR/scripts/tai_mo_hinh.sh <URL tệp zip>
  2. Đăng xuất rồi SSH lại (để dùng docker không cần sudo), sau đó:
       cd $APP_DIR && docker compose up -d --build
  3. Mở trình duyệt: http://<IP công khai của EC2>
MSG
