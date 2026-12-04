# Phát hiện Insider Threat — Luồng hoạt động của hệ thống

Cập nhật 2026-11-09 · Bản 0.4 · Có checkpoint và resume

## 1. Tổng quan

Hệ thống phát hiện nhân viên nội bộ có hành vi bất thường (insider threat) từ nhật ký hoạt động trên máy tính. Đầu vào là log đăng nhập, USB, file, email và web của bộ dữ liệu CERT bản r4.2. Đầu ra là danh sách cảnh báo theo từng người dùng, từng ngày. Hệ thống chấm điểm mỗi ngày bằng hai mô hình: một mô hình đếm khối lượng thao tác, một mô hình đọc thứ tự thao tác. Điểm được so với thói quen của chính người đó, của nhóm cùng vai trò và của toàn công ty. Mỗi người có ngưỡng cảnh báo riêng. Hệ thống trả lời ba câu hỏi nghiên cứu RQ1, RQ2, RQ3. Đã dựng khung thư mục project tại `Framework-rework`; đã code 0/7 bước.

## 2. Luồng tổng

Pipeline tiền xử lý đọc đủ năm nguồn log theo từng khối nhỏ, chuẩn hóa thành Parquet và chia theo 64 nhóm người dùng để không nạp toàn bộ dữ liệu vào RAM. Mỗi user-day được biểu diễn bằng Behaviour100 và chuỗi Sequence24. Chuỗi web lặp dày được gộp theo loại sự kiện, máy tính và khoảng cách 5 phút; số lần và thời lượng vẫn được giữ. OCEAN chỉ nằm ở bộ ablation. Đã qua 4 kiểm thử; chưa chạy toàn bộ CERT.

Sau mỗi nhóm người dùng hoàn thành, hệ thống lưu checkpoint. Khi máy tắt hoặc tiến trình bị dừng, lệnh `--resume` bỏ qua dữ liệu thô và các nhóm đã hoàn thành, rồi tiếp tục nhóm còn thiếu. Tệp lock ngăn hai pipeline mới cùng chạy và tranh chấp output.

## 3. Tham số đang dùng

| Tham số (tên dễ hiểu) | Khoá config | Giá trị | Ý nghĩa | Cách chọn |
|---|---|---|---|---|
| Phiên bản bộ dữ liệu CERT | `data.cert_version` | r4.2 | Hệ thống đọc log và đáp án insider của bản r4.2 | Người dùng chốt (→ DL-007) |
| Số đặc trưng Behaviour | `features.count` | 100 | Năm nguồn chính có số đặc trưng bằng nhau | Người dùng chốt (→ DL-011) |
| Khoảng gộp chuỗi | `sequence.run_gap_minutes` | 5 phút | Giảm HTTP lấn át nhưng giữ số lần/thời lượng | Người dùng chốt (→ DL-013) |

## 4. Thuật ngữ

| Thuật ngữ | Nghĩa |
|---|---|
| Insider threat | Rủi ro do người trong tổ chức có quyền truy cập hợp pháp gây ra, cố ý hoặc vô ý |
| Anomaly detection | Cách phát hiện bằng việc học hành vi bình thường rồi đánh dấu ngày lệch khỏi nó, không cần nhiều ví dụ tấn công |
| CERT r4.2 | Bộ dữ liệu log mô phỏng một công ty khoảng 1000 nhân viên, có đánh dấu sẵn các insider theo 3 kịch bản |
| User-day | Một người dùng trong một ngày; là đơn vị hệ thống chấm điểm và cảnh báo |
| Optuna | Thư viện tự thử nhiều bộ tham số và giữ bộ cho kết quả tốt nhất |
| Tập validation | Phần dữ liệu ở giữa giai đoạn, chỉ dùng để chọn tham số, không dùng để báo cáo kết quả |
| Rò rỉ dữ liệu (leakage) | Thông tin của phần dùng để đánh giá lọt vào lúc học hoặc lúc chọn tham số, làm kết quả đẹp hơn thực tế |
| venv | Môi trường Python riêng của project, giữ đúng phiên bản thư viện để chạy lại ra cùng kết quả |
| CUDA | Phần mềm của NVIDIA cho phép PyTorch huấn luyện mô hình trên card đồ hoạ thay vì CPU |

## 5. Decision Log

| # | Liên quan | Quyết định | Lý do | Ngày |
|---|---|---|---|---|
| DL-001 | Phạm vi project | **Project chỉ gồm pipeline ML nghiên cứu bằng Python/PyTorch**: chuẩn bị dữ liệu, hai mô hình, chuẩn 3 tầng, ngưỡng thích ứng, đánh giá và ablation cho RQ1–RQ3 | Người dùng chốt 01/11/2026. **Phương án bị loại**: thêm demo FastAPI; làm full như bản cũ (ASP.NET + React) — không cần cho việc trả lời câu hỏi nghiên cứu | 2026-11-01 |
| DL-002 | Chọn tham số | **Chọn tham số bằng Optuna trên tập validation không dùng nhãn; nhãn chỉ dùng ở lần đánh giá cuối** | Người dùng chốt 01/11/2026. Dùng nhãn để chọn tham số làm kết quả đẹp giả, khó bảo vệ trong paper. **Phương án bị loại**: Optuna trên validation có nhãn; grid search nhỏ | 2026-11-01 |
| DL-003 | Tài liệu | **Google Doc này được cập nhật sau mỗi lần code xong, viết bằng ngôn ngữ BA** | Người dùng chốt 02/11/2026. Người đọc Doc không đọc code; chi tiết kỹ thuật nằm ở spec | 2026-11-02 |
| DL-004 | Tài liệu | **Doc được ghi bằng Apps Script gắn vào Doc; mỗi lần cập nhật ghi đè toàn bộ tab đầu tiên** | Người dùng chốt 02/11/2026. Ghi được mà không cần connector và không phụ thuộc tài khoản Drive đang kết nối. Hệ quả: comment trên Doc mất neo sau mỗi lần cập nhật, nên được đọc và báo lại trước khi ghi. **Phương án bị loại**: connector Google Docs (phải bật thêm); Docs API qua service account (phải tạo project Google Cloud) | 2026-11-02 |
| DL-005 | Nơi code | **Code project tại thư mục `D:\AI for BA\MW\Framework-rework`**, thay cho thư mục cũ `D:\Insider-Threat-Research` | Người dùng chốt 02/11/2026. Project mới dùng chung Google Doc này và cấu hình Apps Script với thư mục cũ | 2026-11-02 |
| DL-006 | Cấu trúc project | **Dựng sẵn khung thư mục chuẩn, chưa viết code**: mỗi bước 1–7 có thư mục riêng, cùng thư mục cấu hình, dữ liệu, kiểm thử, spec, tài liệu, kết quả chạy và bảng/hình cho paper. Tệp cấu hình chỉ có tên tham số, chưa có giá trị | Người dùng yêu cầu 02/11/2026. Giá trị tham số và thư viện cần cài do từng spec quyết định. **Phương án bị loại**: tạo sẵn các tệp code rỗng — tên tệp và cách gọi hàm phải chốt trong spec | 2026-11-02 |
| DL-007 | Dữ liệu | **Dùng bộ dữ liệu CERT bản r4.2** | Người dùng chốt 02/11/2026. Bản được dùng nhiều nhất trong các paper, nhiều insider, dễ so sánh kết quả. **Phương án bị loại**: r5.2; r6.2 — mỗi kịch bản chỉ có 1 insider, khó đo tỉ lệ phát hiện | 2026-11-02 |
| DL-008 | Môi trường | **Chạy trên venv Python 3.11, PyTorch bản CUDA, card RTX 3050 Laptop 4GB** | Người dùng chốt 02/11/2026. Máy hiện chỉ có Python 3.14 và 3.12, nên bước 1 có thêm việc cài Python 3.11; việc cài được hỏi người dùng trước. **Phương án bị loại**: Python 3.12 + CUDA; chạy bằng CPU — quá chậm để huấn luyện trên toàn bộ dữ liệu | 2026-11-02 |
| DL-009 | Dữ liệu | **Hoãn hai quyết định tới sau khi code bước 1**: tỉ lệ chia dữ liệu thành phần học / chọn tham số / đánh giá, và cách xử lý ngày có hành vi độc hại rơi vào phần học. Bước 1 cho phép chọn cả 3 phương án của mỗi quyết định trong tệp cấu hình; chốt trước lần huấn luyện đầu tiên | Người dùng chốt 02/11/2026: cần xem khoảng ngày và phân bố dữ liệu thật trước khi chọn. Để tránh rò rỉ dữ liệu, khi chốt chỉ dựa vào khoảng ngày, số user-day và vị trí các ngày độc hại, không dựa vào kết quả mô hình | 2026-11-02 |

## 6. Lịch sử cập nhật

| Bản | Ngày | Thay đổi |
|---|---|---|
| 0.1 | 2026-11-02 | Bản thử: tổng quan, thuật ngữ, 4 quyết định đầu tiên |
| 0.2 | 2026-11-02 | Thêm 5 quyết định DL-005 → DL-009: nơi code, khung thư mục, CERT r4.2, môi trường, hoãn cách chia dữ liệu; chưa code bước nào |
| 0.3 | 2026-11-09 | Hoàn thành code tiền xử lý SPEC-001; 4/4 kiểm thử qua; chưa chạy full CERT |
| 0.4 | 2026-11-09 | Thêm checkpoint theo bucket, resume, khóa chống chạy trùng và ETA; 6/6 test qua |
| 0.5 | 2026-11-26 | SPEC-003 v1.1: Polars streaming, timing chi tiết và kiểm tra LDAP bắt buộc |

## 7. Tối ưu tiền xử lý SPEC-003 v1.1

Pipeline mới đọc từng bucket Parquet bằng Polars streaming và nén các sự kiện liên tiếp bằng phép gom nhóm native. Kết quả khoa học không đổi: Behaviour vẫn có 100 đặc trưng, Sequence vẫn có 24 trường và mọi thống kê lịch sử chỉ dùng ngày trước ngày đang chấm.

Mỗi dòng checkpoint hiện báo tổng thời gian của user cùng ba phần `base`, `sequence`, `write`. Sau mỗi bucket, hệ thống báo thời gian đọc, tổng thời gian và ETA. Cuối lần chạy, manifest lưu thời gian đọc, tạo hai nhánh, tổng hợp ba tầng, ghi output và tổng toàn bộ lần chạy.

Checkpoint từng user có chữ ký của config, registry và mã triển khai. Checkpoint cũ hoặc sai phiên bản sẽ được tính lại. Pipeline cũng dừng ngay nếu thiếu LDAP, tránh âm thầm làm sai tầng Role.

## 8. Kết quả full preprocessing và bàn giao

### Cập nhật sửa lỗi ngày 2026-12-04

Đường vá nhanh SPEC-005 đã sẵn sàng tại `scripts/patch_processed_features.py`.
Nó tận dụng processed_v2 và base checkpoint, ghi riêng processed_v3_patch;
không tính lại các feature không sửa hoặc nén lại Sequence. 38 test qua.
Diagnostic bucket 000 gồm 4.499 user-day/156.881 Sequence row hoàn thành
433,30 giây, trong đó 361,53 giây là phần mask/session deviation dùng toàn
tổ chức một lần. Chưa chạy đủ bộ bản vá. Xem SPEC005-fast-patch-guide.md.

Cập nhật bản đủ: processed_v3_patch đã có partial=false, 330.452 user-day,
12.523.202 Sequence row; tổng 715,39 giây. Giá trị ngoài phạm vi vá và mọi
giá trị Sequence được kiểm tra giữ nguyên chính xác. Kết quả này thay thế
trạng thái “chưa chạy đủ” của lần diagnostic. Code và hướng dẫn được bàn giao
trên nhánh Loi's-version; raw, Parquet và checkpoint không đưa lên Git.

Code SPEC-004 sửa mask, độ lệch thời điểm đăng nhập/đăng xuất/file, biên motif
bảy ngày và parser số attachment. Bản cũ processed_v2 giữ nguyên; bản sửa sẽ
được ghi riêng vào processed_v3. Email được chuẩn hóa lại vào interim_v3,
bốn nguồn còn lại tiếp tục đọc canonical cũ. Xem `SPEC004-rebuild-guide.md`
để chạy đúng thứ tự và tránh sử dụng checkpoint/scaler sai phiên bản.

Đã qua 34 test (1 cảnh báo PyTorch), bao gồm kiểm thử đầu-cuối trên CSV/Parquet
fixture và resume. Đối chiếu 1.000 email raw: 713 email không attachment, và
parser mới khớp số lượng raw ở cả 1.000 dòng. Chưa chạy full bản sửa hoặc train.

### Kết quả của bản processed_v2 trước khi sửa

Lần chạy đủ 64/64 bucket đã hoàn thành trong 4.265,08 giây. Đầu ra có 330.452 dòng Behaviour và 12.523.202 dòng Sequence; manifest xác nhận `partial=false` và dữ liệu raw/canonical không bị sửa. Bộ Parquet và checkpoint không đưa lên Git vì dung lượng lớn; bên model nhận dữ liệu qua thư mục chia sẻ riêng.

Nhánh `Loi's-version` chứa toàn bộ code tái tạo, cấu hình, kiểm thử, SPEC-003 và file Word `docs/Dac_ta_du_lieu_tien_xu_ly_SPEC003.docx`. File Word giải thích 100 đặc trưng Behaviour, 24 trường Sequence, mask, công thức, cửa sổ lịch sử, chuẩn Personal–Role–Global và cách chuẩn bị đầu vào model.
