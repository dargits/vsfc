# Thư mục mô hình

Mô hình đã huấn luyện (~1 GB) **không đưa lên git** (GitHub giới hạn 100 MB/tệp). Ứng dụng cần:

```
models/
├── phobert_cam_xuc/     # config.json, model.safetensors, tokenizer… (PhoBERT – cảm xúc)
├── phobert_chu_de/      # PhoBERT – chủ đề
├── svm_cam_xuc.joblib   # SVM dự phòng
├── svm_chu_de.joblib
└── phien_ban.json       # phiên bản thư viện lúc huấn luyện
```

Cách lấy:
1. Chạy `notebooks/03`, `04`, `06` trên Google Colab để huấn luyện (lưu vào Google Drive).
2. Chạy `notebooks/08_dong_goi_mo_hinh.ipynb` → tải `models_ung_dung.zip`.
3. Giải nén vào đây:
   - Linux/EC2: `bash scripts/tai_mo_hinh.sh models_ung_dung.zip`
   - Windows: bấm đúp `scripts\windows\cai_mo_hinh.bat`

Ứng dụng ưu tiên PhoBERT; không có thì dùng SVM. Ép dùng SVM: `MODEL_CAM_XUC=svm`, `MODEL_CHU_DE=svm`.
