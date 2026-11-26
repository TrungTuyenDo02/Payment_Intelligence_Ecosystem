# Notebook học tập cho Product 02 (Kaggle)

| Notebook | Nội dung |
|---|---|
| `01_fraud_risk_data_models_leakage.ipynb` | Dữ liệu, EDA, chia theo thời gian, metric, ba mô hình, thí nghiệm rò rỉ |
| `02_fraud_risk_decisions_stage_g.ipynb` | Hiệu chỉnh xác suất, ba chính sách quyết định, độ ổn định theo thời gian |

Notebook không chép lại code: nó gọi package `fraud_risk` của repo. Chỉ dùng train + validation; số test chỉ được trích từ `results/published.json`.

## Chạy trên Kaggle

1. `make kaggle-bundle` tạo `artifacts/kaggle/fraud-risk-code.zip` (code, cấu hình, số đã công bố; không có dữ liệu).
2. Tải file zip lên Kaggle thành một dataset **private**.
3. Tạo notebook, thêm hai input: dataset trên và dữ liệu cuộc thi *IEEE-CIS Fraud Detection*.
4. Import file `.ipynb`, chọn **Run All**.

Khi code trong repo đổi, tạo lại zip và cập nhật dataset.

## Chạy trong repo

Mở notebook trong VS Code với môi trường của repo (cần thêm Jupyter, không nằm trong phụ thuộc của dự án). Dữ liệu ở `datasets/raw/ieee-cis/` hoặc đặt biến `IEEE_CIS_DIR`.

## Chưa kiểm chứng

Chưa chạy trên Kaggle thật. Trên máy mới chạy các ô code bằng Python (phần hiển thị bảng của IPython được thay bằng `print`) với Python 3.12, pandas 3.1.0, scikit-learn 1.9.1; phiên bản trên Kaggle có thể khác.
