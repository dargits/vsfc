# Notebook (chạy trên Google Colab theo thứ tự)

| Notebook | Nội dung | GPU |
|---|---|---|
| 01_khao_sat_du_lieu | Tải UIT-VSFC, thống kê nhãn, độ dài câu, chất lượng dữ liệu | Không |
| 02_tien_xu_ly | Đặc tả yêu cầu, mô-đun tiền xử lý, làm sạch toàn bộ dữ liệu | Không |
| 03_svm_tfidf | 24 cấu hình SVM, đánh giá 2 bài toán | Không |
| 04_bilstm | 4 cấu hình BiLSTM, 3 seed | T4 |
| 05_phobert | Tinh chỉnh PhoBERT lần đầu, Cohen's kappa tập tự soạn | T4 |
| 06_phobert_tinh_chinh | 3 cấu hình PhoBERT, 3 seed, bài toán chủ đề | T4 |
| 07_danh_gia_tu_soan_va_loi | Đánh giá 3 mô hình trên tập tự soạn, trích câu sai để phân tích lỗi | Nên có |
| 08_dong_goi_mo_hinh | Đóng gói `models_ung_dung.zip` cho ứng dụng web | Không |

Mọi notebook lưu dữ liệu, mô hình, kết quả vào `MyDrive/DoAn_UIT_VSFC/`. PhoBERT cần `HF_TOKEN` trong Colab Secrets.
