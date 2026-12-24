#!/usr/bin/env bash
# Đưa mô hình vào thư mục models/ từ tệp models_ung_dung.zip (tạo bởi notebooks/08_dong_goi_mo_hinh.ipynb).
#   bash scripts/tai_mo_hinh.sh ~/models_ung_dung.zip          # tệp đã có trên máy
#   bash scripts/tai_mo_hinh.sh https://.../models_ung_dung.zip # tải từ URL (GitHub Release, S3...)
# Repo riêng tư trên GitHub: đặt biến GITHUB_TOKEN trước khi chạy để tải tệp Release.
set -euo pipefail
SRC="${1:-}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[ -z "$SRC" ] && { echo "Cách dùng: bash scripts/tai_mo_hinh.sh <đường dẫn hoặc URL models_ung_dung.zip>"; exit 1; }

if [[ "$SRC" =~ ^https?:// ]]; then
  echo "Đang tải $SRC ..."
  HDR=(); [ -n "${GITHUB_TOKEN:-}" ] && HDR=(-H "Authorization: Bearer $GITHUB_TOKEN" -H "Accept: application/octet-stream")
  curl -fL "${HDR[@]}" -o /tmp/models_ung_dung.zip "$SRC"
  SRC=/tmp/models_ung_dung.zip
fi
[ -f "$SRC" ] || { echo "Không có tệp: $SRC"; exit 1; }
unzip -l "$SRC" | grep -q " models/" || { echo "Tệp zip không có thư mục models/ – tải nhầm tệp?"; exit 1; }

rm -rf "$ROOT/models/phobert_cam_xuc" "$ROOT/models/phobert_chu_de" "$ROOT"/models/svm_*.joblib
unzip -oq "$SRC" -d "$ROOT"
echo "Thư mục models:"
for t in cam_xuc chu_de; do
  if   [ -f "$ROOT/models/phobert_$t/config.json" ]; then echo "  [OK] $t: PhoBERT"
  elif [ -f "$ROOT/models/svm_$t.joblib" ];          then echo "  [OK] $t: SVM"
  else echo "  [THIẾU] $t"; fi
done
du -sh "$ROOT/models"
