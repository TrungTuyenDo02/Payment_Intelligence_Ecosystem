# Payment Intelligence Ecosystem

[![CI](https://github.com/TrungTuyenDo02/Payment_Intelligence_Ecosystem/actions/workflows/ci.yml/badge.svg)](https://github.com/TrungTuyenDo02/Payment_Intelligence_Ecosystem/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

Đề tài thực tập 6 tuần: một nền tảng dữ liệu nhỏ cho mảng thanh toán, trả lời hai câu hỏi của vận hành:

1. **Hệ thống thanh toán có đang chạy ổn không?** Theo dõi KPI và phát hiện bất thường (Product 01, dữ liệu giả lập).
2. **Giao dịch này có đáng nghi không?** Chấm điểm rủi ro gian lận (Product 02, dataset công khai IEEE-CIS).

Không dùng dữ liệu thật của công ty. Toàn bộ chạy trên máy cá nhân bằng Python và Docker.

## Giới hạn: đây không phải hệ thống production

| Khía cạnh | Thực tế trong repo này |
| --- | --- |
| Mục đích | Demo 6 tuần cho báo cáo thực tập: cách đánh giá trung thực và tái lập, không phải sản phẩm triển khai |
| Dữ liệu | Product 01 là dữ liệu **giả lập** (4 sự cố mỗi bộ); Product 02 là dataset công khai IEEE-CIS, ý nghĩa nhiều cột đã bị ẩn danh, `C1–C14` mang gần hết tín hiệu nhưng chưa xác minh nghĩa |
| Con số đánh giá | Đo trên dữ liệu lịch sử, một lần cắt theo thời gian. Không phải cam kết hiệu quả khi vận hành; chưa có thử nghiệm A/B hay dữ liệu chi phí thật |
| Điểm vận hành | Recall tại FPR 5% chọn ngưỡng bằng nhãn của chính tập đánh giá, nên chỉ đo chất lượng xếp hạng. Hiệu quả của một ngưỡng đã chốt trước xem ở bảng riêng (mục Stage E) |
| Chấm điểm | Chỉ có bộ chấm điểm **theo lô** trên file CSV (`make score`, chỉ dữ liệu phát triển). Không có API, không theo dõi mô hình, không huấn luyện lại định kỳ, không xác thực người dùng |
| Nhãn | Giả định nhãn gian lận có ngay; thực tế chargeback đến muộn nhiều tuần ([ADR 0003](docs/decisions/0003-label-delay-and-entity-overlap.md)) |

## Chạy demo trong 5 phút

Hai sản phẩm là **hai pipeline độc lập**, chạy riêng; chúng chỉ dùng chung nền tảng (contract, quản lý run, quy tắc đánh giá), không dùng chung dữ liệu ([ADR 0002](docs/decisions/0002-product-boundaries.md)).

Cần: Python 3.11+, [uv](https://docs.astral.sh/uv/), `make`, Git for Windows (trên Windows), Docker Desktop đang chạy. Chạy được từ PowerShell, cmd hoặc Git Bash.

```bash
make setup
```

```bash
copy .env.example .env
```

```bash
make up
```

```bash
make demo
```

(`copy` trong PowerShell/cmd; Git Bash dùng `cp`.) `make demo` chạy cả hai sản phẩm, mỗi bước có thanh tiến độ, rồi in kết quả và danh sách kiểm tra ngay trong terminal:

```text
=== Product 01 — Payment Reliability (dữ liệu thanh toán giả lập) ===
[██████░░░░░░░░░░░░░░░░░░]  25% | Product 01 | bước 3/6: Nạp sự kiện vào PostgreSQL, kiểm tra từng dòng theo contract payment-event
      ✓ xong trong 6 giây → PostgreSQL: payment_events
...
--- Kết quả Product 01 ---
Sự cố cài sẵn                                D-B (chính)            D-A (đường cơ sở)
anom-01 provider_outage x4 (prov_002)        ✓ bắt, sau 15 phút     ✗ trượt
anom-04 provider_outage x1,5 (prov_001)      ✗ trượt                ✗ trượt
...
=== Product 02 — Fraud & Risk (IEEE-CIS, chỉ dữ liệu phát triển) ===
...
[████████████████████████] 100% | Kiểm tra
  ✓ Mọi sự kiện qua kiểm tra contract (0 dòng bị từ chối)
  ✓ D-B gộp cửa sổ (chính) khớp số công bố (3/4, 0 báo nhầm/ngày)
  ✓ Điểm theo lô trùng điểm lúc huấn luyện (2000 dòng, chênh lớn nhất 0,0)
Tổng kết: 7/7 kiểm tra đạt
```

- **Product 01** (cần PostgreSQL, không cần tải dữ liệu): sinh dữ liệu giả lập → nạp PostgreSQL → KPI 15 phút → hai detector → dashboard. Chạy trên bộ **tuning**; con số 2/4 của bộ report là đánh giá một lần (`det-08335c6af086`), chỉ được trích lại, không chạy lại.
- **Product 02** (cần dataset IEEE-CIS, xem mục [Chạy thử](#chạy-thử)): huấn luyện bộ chấm điểm trên train, hiệu chỉnh trên khối V1, chấm 2.000 giao dịch validation không nhãn. Không có dataset thì phần này được bỏ qua kèm lý do.
- Chỉ chạy một sản phẩm: `make demo PRODUCT=01` hoặc `make demo PRODUCT=02`. Thiếu PostgreSQL thì Product 01 bị bỏ qua kèm cách khắc phục. CI chạy `make demo` trên PostgreSQL thật ở mỗi pull request.
- **Giải thích từng bước, file nào để mở, cách đọc kết quả: [hướng dẫn demo](docs/demo-guide.md).**

### Giao diện web (`make app`)

```bash
make app            # mở http://127.0.0.1:8765/ ; PORT=... để đổi cổng, Ctrl+C để dừng
```

Ứng dụng web cục bộ cho cả hai sản phẩm ([ADR 0012](docs/decisions/0012-local-web-app.md)), chỉ dùng thư viện chuẩn của Python:

- **Tổng quan:** trạng thái PostgreSQL, dataset và bộ chấm điểm; số liệu chính; luồng pipeline của hai sản phẩm.
- **Product 01:** nút chạy từ đầu đến cuối (cùng 6 bước như `make demo`, bộ tuning), tiến độ từng bước và thông báo lỗi ngay trên trang; sau khi chạy, xem KPI theo giờ và sự cố detector báo so với sự cố cài sẵn.
- **Product 02:** nút chạy (huấn luyện bộ chấm điểm nếu chưa có, chấm mẫu V3 không nhãn); tải CSV giao dịch của bạn lên để chấm; chọn **ngân sách duyệt** 0,5%, 1%, 2% hoặc 5% giao dịch mỗi ngày để xem giao dịch nào được chuyển duyệt; thẻ **"bắt được bao nhiêu, nhóm nào bị bỏ sót"** đo trên khối V3 của validation (thăm dò) cho toàn bộ và theo `ProductCD`. Ví dụ ở ngân sách 2%: recall 0,32 và precision 0,57; riêng nhóm W chiếm khoảng một nửa số vụ gian lận nhưng recall chỉ 0,08.
- CSV tải lên có cột `isFraud` hoặc có dòng thuộc giai đoạn test thì bị từ chối kèm lý do, giống `make score`.

## Hệ thống

<p align="center"><img src="docs/assets/diagrams/system-overview.svg" alt="Sơ đồ tổng thể: nền tảng dùng chung, hai sản phẩm và trạng thái từng bước" width="100%"></p>

Hai sản phẩm dùng chung nền tảng (contract dữ liệu, quản lý dataset, quy tắc đánh giá, PostgreSQL) nhưng không dùng chung dữ liệu ([ADR 0002](docs/decisions/0002-product-boundaries.md)).

## Tiến độ

<p align="center"><img src="docs/assets/diagrams/roadmap.svg" alt="Lộ trình 6 tuần: cả sáu giai đoạn A–F đã xong" width="100%"></p>

- **Đã xong (tuần 1–3):** khung repo, contract `payment-event` 1.0.0, hai baseline gian lận đã đánh giá trên tập test, bộ sinh dữ liệu thanh toán giả lập và nạp vào PostgreSQL.
- **Tuần 4 (xong):** KPI độ tin cậy, hai detector, chỉnh ngưỡng trên bộ tuning và đánh giá một lần trên bộ report.
- **Tuần 5 (xong):** thí nghiệm rò rỉ dữ liệu và Gradient Boosting cho Product 02, test đã chạy một lần ([báo cáo Stage E](docs/architecture/stage-e-report.md)).
- **Tuần 6 (xong):** dashboard HTML cho cả hai sản phẩm (`make dashboard`), báo cáo thực tập và bài báo khoa học (PDF).
- **Stage G (sau 6 tuần, thăm dò):** dùng điểm số để ra quyết định, chỉ trên train và validation: hiệu chỉnh xác suất, so sánh chính sách, độ ổn định theo tuần, bộ chấm điểm theo lô, `make demo` ([báo cáo Stage G](docs/architecture/stage-g-report.md)).

## Kết quả đến nay

| Giai đoạn | Kết quả | Trạng thái |
| --- | --- | --- |
| A, B · Baseline gian lận | Logistic Regression PR-AUC test 0,165, luật 0,078 (`run-d6faa4699008`) | ✅ Xong, test đã chạy một lần |
| C · Dữ liệu giả lập | 2 bộ 7 ngày, khoảng 25 nghìn payment mỗi bộ, nạp PostgreSQL không lỗi | ✅ Xong |
| D · KPI và detector | Detector chính bắt 2/4 sự cố trên bộ report, 0 báo nhầm (`det-08335c6af086`) | ✅ Xong, report đã chạy một lần |
| E · Rò rỉ, Gradient Boosting | Gradient Boosting PR-AUC test 0,408 (`run-f8807cb6f780`); rò nhãn qua mã hoá `card1` +0,063 (`leak-827d929eaa73`) | ✅ Xong, test đã chạy một lần |
| F · Dashboard, báo cáo | `make dashboard`, [báo cáo PDF](docs/report/bao-cao-thuc-tap.pdf) | ✅ Xong |
| G · Từ xếp hạng đến quyết định | Điểm gốc gấp khoảng 7 lần tỷ lệ gian lận thật, hiệu chỉnh sửa được (`cal-04b3ad5944ce`); luật chi phí theo số tiền rẻ nhất dưới mọi giả định chi phí đã quét (`pol-af5df43efe54`, phân tích độ nhạy, không phải ROI); PR-AUC theo tuần 0,35–0,56 (`stab-36887d48b356`) | ✅ Thăm dò, chỉ train + validation |

**Product 02: phát hiện gian lận trên IEEE-CIS.** Dữ liệu được chia theo thời gian: mô hình học trên phần cũ, được đánh giá trên phần mới hơn, giống như khi chạy thật.

<p align="center"><img src="docs/assets/results/split.png" alt="Train 60%, validation 20%, test 20% theo thời gian, kèm số giao dịch và tỷ lệ gian lận" width="85%"></p>
<p align="center"><img src="docs/assets/results/results.png" alt="PR-AUC và tỷ lệ gian lận bắt được tại FPR 5% của hai mô hình trên validation và test" width="100%"></p>

- **Logistic Regression tốt hơn baseline luật.** PR-AUC trên test là 0,165, gấp khoảng 4,8 lần mô hình đoán ngẫu nhiên. Baseline luật đạt 0,078.
- **Kết quả giảm từ validation sang test.** Dữ liệu thay đổi theo thời gian, nên con số trên validation lạc quan hơn thực tế. Đây là lý do tập test chỉ được mở **một lần**, với cấu hình đã chốt trước.
- Bảng số đầy đủ: [`summary.md`](docs/assets/results/summary.md) (lần chạy `run-d6faa4699008`).

**Product 01: dữ liệu thanh toán giả lập.** Mỗi lần mô phỏng 7 ngày tạo khoảng 25 nghìn payment (khoảng 30 nghìn sự kiện, có retry), với 4 sự cố được cài sẵn, trong đó có một sự cố yếu để thử giới hạn của detector. Mọi sự kiện qua kiểm tra contract và được nạp vào PostgreSQL không lỗi. Detector được chỉnh ngưỡng trên một bộ dữ liệu (tuning), rồi đánh giá **một lần** trên bộ khác (report) có seed khác và một loại sự cố chưa gặp:

| Detector | Tuning: bắt được / báo nhầm mỗi ngày | Report: bắt được / báo nhầm mỗi ngày |
| --- | --- | --- |
| Gộp cửa sổ, tính theo số attempt (chính) | 3/4 · 0 | **2/4 · 0** |
| z-score bền vững (đường cơ sở) | 2/4 · 1,0 | 0/4 · 2,0 |

Detector chính bắt được sự cố về lỗi và độ trễ trong 15–30 phút và không báo nhầm. Nó trượt sự cố mất lưu lượng (loại chưa gặp khi chỉnh ngưỡng) và sự cố yếu x1,5. Chi tiết: [báo cáo Stage D](docs/architecture/stage-d-report.md).

<p align="center"><img src="docs/assets/results/stage-d-report.png" alt="KPI và điểm của hai detector quanh bốn sự cố trên bộ report" width="100%"></p>

**Dashboard** (`make dashboard`, cũng chạy trong `make demo`): một trang HTML tĩnh, mở được không cần mạng; một trang cuộn với thanh điều hướng bên trái: **hàng số liệu chính** và **luồng pipeline** của hai sản phẩm (mỗi bước có trạng thái và số liệu), **Product 01** (tỷ lệ lỗi theo giờ từng provider, độ trễ, lưu lượng, sự cố detector báo so với sự cố cài sẵn), **Product 02** (chất lượng xếp hạng, hiệu chỉnh, chính sách, độ ổn định theo tuần, lần chấm điểm gần nhất), **Dữ liệu & chất lượng** (kiểm tra tự động, mã lần chạy, nguồn dữ liệu, hạn chế). Rê chuột lên biểu đồ để xem số. Số test và số của bộ report chỉ được trích từ [`results/published.json`](results/published.json); dashboard không đọc thư mục test. Ảnh dưới: phần đầu trang sau `make demo` trên máy chủ dự án (12/11/2026).

<p align="center"><img src="docs/assets/results/dashboard.png" alt="Dashboard một trang: thanh điều hướng, 5 số liệu chính, luồng pipeline của hai sản phẩm, tỷ lệ lỗi theo giờ và bảng detector so với đáp án" width="100%"></p>

**Product 02, Stage E:** cùng 20 đặc trưng và cùng cách chia ([báo cáo Stage E](docs/architecture/stage-e-report.md)).

**Bảng 1: Chất lượng xếp hạng.** Không gắn với một ngưỡng triển khai: recall tại FPR 5% chọn ngưỡng bằng nhãn của chính tập test, nên là mức tham chiếu cho thứ tự điểm, không phải hiệu quả khi vận hành.

| Mô hình | PR-AUC validation | PR-AUC test | Recall @ FPR 5% (test, ngưỡng chọn bằng nhãn test) | Lần chạy |
| --- | --- | --- | --- | --- |
| Logistic Regression | 0,245 | 0,165 | 0,28 | `run-d6faa4699008` |
| Gradient Boosting | 0,497 | **0,408** [0,390; 0,424] | 0,51 | `run-f8807cb6f780` |

**Bảng 2: Hiệu quả của ngưỡng đã chốt trước.** Ngưỡng 0,853 chọn trên validation (tối đa F1) trước khi mở test, rồi áp nguyên lên test.

| Mô hình | Ngưỡng | Precision (test) | Recall (test) | FPR (test) | Lần chạy |
| --- | --- | --- | --- | --- | --- |
| Gradient Boosting | 0,853 | 0,516 | 0,371 | 1,24% | `run-f8807cb6f780` |

Hai bảng ở **hai điểm vận hành khác nhau** (FPR 5% so với FPR 1,24%), nên không đọc là "recall tụt từ 51% xuống 37%". Bảng 2 gần với cách dùng thật hơn, nhưng vẫn là số trên dữ liệu lịch sử, dưới giả định nhãn có ngay.

- **Gradient Boosting gấp khoảng 2,5 lần Logistic Regression trên test**, khoảng tin cậy không giao nhau. Tổ hợp tốt nhất nằm ở cạnh lưới, nên chưa biết tăng số cây có tốt hơn không.
- **Thí nghiệm rò rỉ** (chỉ trên validation, `leak-827d929eaa73`): mã hoá `card1` bằng nhãn validation làm PR-AUC tăng 0,063. Tiền xử lý trên mọi dòng và khoảng trống 7–14 ngày không tạo khác biệt đo được. Chia ngẫu nhiên lại làm PR-AUC *giảm* 0,068, mới giải thích được khoảng một phần ba.

## Nguyên tắc

- **Đánh giá trung thực hơn điểm cao:** chia theo thời gian, không xáo trộn; mọi phép biến đổi chỉ học trên train; tập test dùng một lần.
- **Tái lập được:** cùng config, seed và dữ liệu cho cùng kết quả; mỗi lần chạy lưu config, checksum dữ liệu và metric.
- **Không dữ liệu thật, không dữ liệu thẻ:** chỉ dataset công khai và dữ liệu tự sinh.

## Chạy thử

Cần Python 3.11+, [uv](https://docs.astral.sh/uv/), Docker và `make`.

```bash
git clone https://github.com/TrungTuyenDo02/Payment_Intelligence_Ecosystem.git
```

```bash
cd Payment_Intelligence_Ecosystem && cp .env.example .env
```

```bash
make setup
```

```bash
make lint test
```

`make test` chỉ dùng dữ liệu tổng hợp nhỏ có sẵn trong repo, không cần tải dataset.

<details>
<summary>Các lệnh khác và cách chạy với dữ liệu thật</summary>

| Lệnh | Việc |
| --- | --- |
| `make up` / `make down` | Bật / tắt PostgreSQL 16 |
| `make demo` | Product 01 từ đầu đến cuối trên bộ tuning, kiểm tra khớp số đã công bố, rồi dựng dashboard |
| `make simulate` | Sinh dữ liệu thanh toán giả lập vào `artifacts/simulations/<simulation_id>/` (`CONFIG=...` để chọn kịch bản) |
| `make db-init` / `make ingest SIM=<simulation_id>` | Tạo bảng và view KPI / nạp một lần mô phỏng vào PostgreSQL |
| `make kpi SIM=<simulation_id>` | Xuất KPI 15 phút ra Parquet |
| `make tune` / `make detect` / `make detect-plot` | Chỉnh ngưỡng, chạy detector, vẽ biểu đồ (chỉ trên bộ tuning) |
| `make detect-report` | Đánh giá một lần trên bộ report, chỉ với config detector đã `frozen` (chỉ chủ dự án chạy) |
| `make eda` | EDA trên phần train của IEEE-CIS |
| `make baseline` | Hai baseline, đánh giá trên validation |
| `make baseline-final` | Đánh giá test một lần, chỉ với config đã `frozen` (chỉ chủ dự án chạy) |
| `make report` | Vẽ biểu đồ và bảng số cho lần chạy gần nhất (`RUN_DIR=...` để chọn lần khác) |
| `make leakage` | Thí nghiệm rò rỉ dữ liệu (chỉ trên validation) |
| `make app` | Giao diện web cục bộ: chạy từng sản phẩm từ trình duyệt, chấm CSV, chọn ngân sách duyệt (ADR 0012) |
| `make dashboard` | Dashboard HTML cho cả hai sản phẩm, ghi vào `artifacts/dashboard/index.html` |
| `make gbm` / `make gbm-final` | Gradient Boosting trên validation / đánh giá test một lần với config đã `frozen` (chỉ chủ dự án chạy) |
| `make calibration` / `make policy` / `make stability` | Stage G (thăm dò, chỉ train + validation): hiệu chỉnh xác suất, so sánh chính sách, độ ổn định ([báo cáo Stage G](docs/architecture/stage-g-report.md)) |
| `make score-model` / `make score` | Bộ chấm điểm theo lô: huấn luyện và lưu vào `artifacts/models/` / chấm một CSV giao dịch không nhãn (`INPUT=...`; mặc định là mẫu 2.000 dòng validation). Từ chối dòng thuộc giai đoạn test |

**Dữ liệu IEEE-CIS:** tải [IEEE-CIS Fraud Detection](https://www.kaggle.com/c/ieee-fraud-detection) từ Kaggle (cần đăng nhập và chấp nhận điều khoản cuộc thi), đặt `train_transaction.csv` và `train_identity.csv` vào `datasets/raw/ieee-cis/` (không commit). Tạo manifest checksum:

```bash
PYTHONPATH=shared/dataset-management uv run python -m dataset_management.cli --name ieee-cis --source "Kaggle competition: IEEE-CIS Fraud Detection (https://www.kaggle.com/c/ieee-fraud-detection)" --base-dir datasets/raw/ieee-cis --file train_transaction.csv --file train_identity.csv --download-date YYYY-MM-DD --license-note "Kaggle competition terms, research use only, verify before any other use" --out datasets/manifests/ieee-cis.yaml
```

Sau đó chạy `make eda`, `make baseline`, `make report`.

</details>

<details>
<summary>Quy trình làm việc</summary>

<p align="center"><img src="docs/assets/diagrams/workflow.svg" alt="Quy trình: nhánh, pull request, CI, review, merge" width="100%"></p>

Mỗi pull request được [CI](.github/workflows/ci.yml) chạy `make lint` và `make test` trên Python 3.11 và 3.13, và chặn việc lỡ commit dataset, file mô hình hoặc `.env`.

</details>

## Tài liệu

| Tài liệu | Nội dung |
| --- | --- |
| [Bài báo khoa học (PDF)](docs/report/bai-bao-khoa-hoc.pdf) · [Báo cáo thực tập (PDF)](docs/report/bao-cao-thuc-tap.pdf) · [mã LaTeX](docs/report/latex/) | Bài báo 10 trang; báo cáo đầy đủ có giải thích kiến thức nền |
| [Slide trình bày (PDF)](docs/slides/slides.pdf) · [mã LaTeX](docs/slides/slides.tex) | 14 trang Beamer: sơ đồ hệ thống nhiều sản phẩm, hai pipeline, biểu đồ kết quả, hạn chế (`make slides`) |
| [Báo cáo tuần](docs/weekly/) | Markdown và PDF LaTeX cho mentor (`make weekly`) |
| [Hướng dẫn thao tác GitHub](docs/github-guide.md) | Nhánh, PR, merge, dọn nhánh, git hook |
| [Tổng quan đề tài](docs/product/project-overview.md) | Bài toán, phạm vi, kế hoạch, rủi ro, tài liệu tham khảo |
| [Bàn giao công việc](HANDOFF.md) | Trạng thái hiện tại và việc tiếp theo |
| [Quyết định tiền xử lý (EDA)](docs/data-analysis/eda-summary.md) | 9 quyết định đã duyệt và bằng chứng |
| [Đặc tả](docs/architecture/stage-c-spec.md) · [Báo cáo](docs/architecture/stage-c-report.md) Stage C | Bộ sinh dữ liệu giả lập và ingestion |
| [Đặc tả](docs/architecture/stage-d-spec.md) · [Báo cáo](docs/architecture/stage-d-report.md) Stage D | KPI độ tin cậy và phát hiện bất thường |
| [Đặc tả](docs/architecture/stage-e-spec.md) · [Báo cáo](docs/architecture/stage-e-report.md) Stage E | Thí nghiệm rò rỉ dữ liệu, Gradient Boosting |
| [Contract `payment-event`](contracts/payment-event/) | JSON Schema 1.0.0 và changelog |
| [Đặc tả Stage F](docs/architecture/stage-f-spec.md) · [Dàn ý báo cáo](docs/report/report-outline.md) | Dashboard, báo cáo thực tập |
| [Đặc tả](docs/architecture/stage-g-spec.md) · [Báo cáo](docs/architecture/stage-g-report.md) Stage G | Từ xếp hạng đến quyết định (thăm dò): hiệu chỉnh, chính sách, độ ổn định, chấm điểm theo lô |
| [ADR](docs/decisions/) | Các quyết định kiến trúc (0001–0011) |

## Giấy phép

Mã nguồn theo giấy phép [MIT](LICENSE). Dữ liệu IEEE-CIS theo điều khoản cuộc thi Kaggle và không đi kèm repo.

**Đỗ Trung Tuyến** · [@TrungTuyenDo02](https://github.com/TrungTuyenDo02)
