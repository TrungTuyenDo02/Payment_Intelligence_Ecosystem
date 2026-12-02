# ADR 0012: Giao diện web cục bộ `make app` cho cả hai sản phẩm

- **Trạng thái:** Accepted (chủ dự án duyệt trong chat ngày 2026-12-02)
- **Phạm vi:** `shared/dashboard/dashboard/app.py`, `app.js`, `app.css`; target `make app`

## Bối cảnh

Hai giao diện hiện có đều chỉ để **xem**: `make demo` in kết quả trong terminal (ADR 0011), còn dashboard là một file HTML tĩnh (ADR 0007). Để nộp sản phẩm, người chấm cần một chỗ duy nhất để **chạy** từng sản phẩm từ đầu đến cuối và xem kết quả ngay sau đó. Với Product 02, họ cũng cần chấm một bảng giao dịch của chính họ và chọn ngân sách duyệt.

Ràng buộc: không thêm thư viện khi chưa có ADR (quy tắc 9); không mở lại tập test (quy tắc 1); không phải hệ thống production, không làm API chấm điểm.

| Phương án | Ưu điểm | Nhược điểm |
| --- | --- | --- |
| **A. `http.server` của thư viện chuẩn** | Không thêm phụ thuộc; dùng lại khung trang, CSS, biểu đồ SVG của dashboard; chạy được ở mọi nơi có Python | Tự viết định tuyến và JavaScript (nhỏ) |
| B. Flask, FastAPI, Streamlit | Tiện hơn khi app lớn | Thêm phụ thuộc; Streamlit có giao diện khác hẳn dashboard |
| C. Giữ `make demo` cùng dashboard tĩnh | Không tốn gì | Không chạy được từ trình duyệt; không tải CSV lên được |

## Quyết định

Chọn **A**, với giới hạn sau.

- Server chỉ nghe trên `127.0.0.1`, nên chỉ máy đang chạy mới truy cập được. Không có đăng nhập, vì không phải dịch vụ.
- Các bước của mỗi sản phẩm là đúng các lệnh của `make demo` và `make score`, chạy trong tiến trình con. Product 01 chỉ dùng bộ **tuning**; bộ report không bao giờ được chạy từ app.
- Chấm CSV tải lên đi qua `python -m fraud_risk.scoring.batch score`, nên giữ nguyên các chặn của G08: không có cột `isFraud`, không có dòng sau thời điểm cuối của validation. CSV được lưu ở `artifacts/app/uploads/` (git-ignore), tối đa 20 MB.
- Thẻ "ngân sách duyệt trên V3" đọc nhãn của khối V3 (ngày 127–141). Mỗi khối dữ liệu đọc vào được cắt tại thời điểm cuối của validation **trước khi** giữ lại bất cứ gì, nên nhãn của giai đoạn test không bao giờ nằm trong bộ nhớ. Kết quả ghi rõ **"thăm dò"**, vì validation đã bị dùng nhiều lần. Ngân sách là top-N mỗi ngày, cùng định nghĩa với `policy.py` (G04), có test so khớp hai hàm.
- Số test chỉ được trích từ `results/published.json`, qua các phần dashboard dùng lại.

## Hệ quả

- `make app` mở `http://127.0.0.1:8765/`. Không đổi kết quả hay mã lần chạy nào của Stage A–G.
- Thẻ V3 đưa vào repo phát hiện của notebook Kaggle của chủ dự án: nhóm `ProductCD = W` chiếm phần lớn số vụ gian lận nhưng recall thấp ở ngân sách duyệt chung. Đây là con số thăm dò trên validation, không thay cho bảng ở mục 1 của báo cáo.
- Muốn đưa app ra ngoài máy (nhiều người dùng, xác thực) thì cần ADR mới; việc này nằm ngoài phạm vi.
