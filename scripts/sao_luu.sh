#!/usr/bin/env bash
# Sao lưu toàn bộ thư mục dữ liệu bền vững DATA_DIR (mặc định ./storage) thành tệp .tar.gz kèm ngày giờ.
# Dùng trên EC2 (hoặc đặt cron hằng ngày):
#   bash scripts/sao_luu.sh
# Biến môi trường tùy chọn: DATA_DIR (mặc định ./storage), BACKUP_DIR (mặc định ./backups), KEEP_DAYS (mặc định 14)
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA_DIR="${DATA_DIR:-$APP_DIR/storage}"
BACKUP_DIR="${BACKUP_DIR:-$APP_DIR/backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"

if [ ! -d "$DATA_DIR" ]; then
  echo "Không tìm thấy thư mục dữ liệu: $DATA_DIR" >&2
  exit 1
fi

mkdir -p "$BACKUP_DIR"
STAMP="$(date +%Y%m%d_%H%M%S)"
OUT_FILE="$BACKUP_DIR/vsfc_backup_${STAMP}.tar.gz"

# Tạo bản sao an toàn cho SQLite nếu có lệnh sqlite3 (tránh lệch giao dịch đang ghi)
TMP_SQLITE=""
if [ -f "$DATA_DIR/vsfc.db" ] && command -v sqlite3 >/dev/null 2>&1; then
  TMP_SQLITE="$DATA_DIR/.vsfc_backup_tmp.db"
  sqlite3 "$DATA_DIR/vsfc.db" ".backup '$TMP_SQLITE'"
fi

tar -czf "$OUT_FILE" -C "$(dirname "$DATA_DIR")" "$(basename "$DATA_DIR")"

if [ -n "$TMP_SQLITE" ] && [ -f "$TMP_SQLITE" ]; then
  rm -f "$TMP_SQLITE"
fi

# Xóa bản sao lưu cũ hơn KEEP_DAYS ngày
find "$BACKUP_DIR" -maxdepth 1 -name 'vsfc_backup_*.tar.gz' -type f -mtime +"$KEEP_DAYS" -delete || true

echo "Đã sao lưu thành công: $OUT_FILE ($(du -h "$OUT_FILE" | cut -f1))"
