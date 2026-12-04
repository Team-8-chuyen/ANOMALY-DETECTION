# SPEC-005 — Vá dữ liệu theo cột, giữ đặc trưng không đổi

Status: Accepted, 2026-12-04. Người dùng yêu cầu chỉ tính lại phần sửa để
tiết kiệm thời gian, duyệt “ok t muốn theo hướng đó”.

## Phạm vi

Nguồn immutable: processed_v2 đầy đủ, .user_checkpoints/base, baseline_levels,
canonical logon/file, canonical email đã sửa trong interim_v3, LDAP.
Đầu ra riêng: processed_v3_patch. Không trộn với processed_v3 đang dựng full.

Không đọc lại HTTP, không tính lại entity history, không nén lại Sequence.
Không thay ngưỡng tầng, hash, registry hoặc loại các cột HTTP/artifact.

## Thuật toán

- f011/f012/f038: chỉ đọc user/day/timestamp/event_token của logon/file;
  thống kê user-day từ [D-30,D), khoảng cách tròn theo phút như SPEC-004.
- f080: tổng (attachment_count>0) theo user-day trên canonical email sửa;
  đối chiếu email row count với f065 của bộ nguồn, sai thì dừng.
- f090: rolling sum hai cột daily motif từ base, (D-7,D] theo ngày = [D-6,D].
- f013/f015: không có phiên ghép thì phép đo không xác định, mask false.
- f014/f016: chỉ tính lại dòng có baseline bị ảnh hưởng bởi phiên thiếu.
  Baseline vẫn dùng lịch sử toàn tổ chức, kể cả chạy diagnostic một bucket.
- Toàn bộ mask: dùng encoder ngữ nghĩa SPEC-004; cold-start baseline không
  được xem là chuẩn 0; mass-email cần có lịch sử recipient của tầng đã chọn.
- f076/f091: ô không đủ recipient baseline được ghi 0, mask false. Các ô có
  baseline giữ số đếm Q99 cũ, không tính lại mass-email trên toàn bộ tập.
- Sequence chỉ cập nhật attribute_mask[17] khi HTTP revisit gap là 0 (unseen).
  Revisit dùng trước ngày D nên một lần thấy trước đó có gap dương.

Các f-column ngoài tập {011,012,013,014,015,016,038,076,080,090,091} phải
giống chính xác bộ nguồn. Chúng có thể còn giá trị khác 0 khi mask=false;
model bắt buộc áp dụng mask. Đây là chính sách bảo toàn cột, khác encode
full SPEC-004 đưa mọi ô mask=false về 0. Những ô mask=false đều bị loại khỏi
loss/phép đo; không so dữ liệu hai chế độ bằng hash toàn file.

## Tái lập và resume

Hash code/config/source feature/base/audit/LDAP/corrected email; checkpoint
time theo bucket có thêm hash canonical logon/file; checkpoint ghi có hash
Sequence gốc và time checkpoint. Kiểm hash output trước khi skip.
Manifest partial=true trong lúc chạy hoặc khi chọn subset bucket. Không cho
chuẩn bị full model-data từ partial. Nguồn và output phải khác nhau.

## Kiểm tra chấp nhận

- Khóa patch và nguồn khớp, không có duplicate hoặc mất user-day.
- Cột ngoài whitelist bằng nhau chính xác; Sequence value columns bằng nhau.
- Fixture patch tương đương bản dựng mới đối với các ô được đo.
- Loại người đang chấm khỏi Role/Global và loại toàn bộ ngày D khỏi baseline.
- Resume không bỏ qua khi time input/Sequence/code đổi.
- Diagnostic thật một bucket, báo thời gian thực; không hứa 30 phút–2 giờ
  nếu chưa đo được bước dùng chung và tốc độ đọc/ghi.

## Kết quả xác minh

2026-12-04: 38 passed, 1 cảnh báo PyTorch; 41,25 giây. Test tích hợp chạy
đủ CLI trên fixture, resume, thay timestamp canonical và xác nhận checkpoint
time + output bị tính lại. Giá trị không sửa giữ nguyên.

Diagnostic thật bucket 000: 4.499 user-day, 156.881 Sequence row. Tổng 433,30
giây; load metadata 20,94 giây, vá thời gian bucket 4,2 giây, mask/session
deviation dùng toàn tổ chức 361,53 giây, ghi bucket 1,1 giây. Hash đọc nguồn
và chi phí khác nằm trong tổng thời gian. Cột không sửa giống chính xác,
Sequence values giống chính xác; raw/canonical không bị ghi lại.

Đây là diagnostic partial=true, không phải bộ hoàn chỉnh để training. Bản
đầy đủ cần chạy CLI không có --buckets. Không nhân 433 giây với 64 vì phần
mask/session deviation dùng chung chỉ tính một lần. Chưa có benchmark full.

## Kết quả bản đầy đủ

Manifest processed_v3_patch xác nhận partial=false, 330.452 user-day và
12.523.202 Sequence row. Tổng 715,39 giây (11 phút 55 giây); load 23,72 giây,
Behaviour patch 299,23 giây. untouched_values_exact=true và
sequence_values_exact=true. Dữ liệu lớn không commit Git; chia sẻ riêng cùng
manifest/hash. Kết quả này thay thế ước lượng thời gian full ở trên.
