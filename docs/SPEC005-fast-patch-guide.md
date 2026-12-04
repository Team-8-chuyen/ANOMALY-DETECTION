# Vá nhanh theo cột — SPEC-005

Dùng khi còn processed_v2 đầy đủ và .user_checkpoints/base của lần cũ.
Canonical email sửa trong interim_v3 cũng phải hoàn tất. Không cần chạy lại
rebuild_email_canonical.py khi email_manifest.json đã có complete=true.

Nếu rebuild_context_features.py đang chạy, có thể Ctrl+C để dừng, giữ nguyên
checkpoint của nó. Đường vá dùng thư mục output khác nên không ghi đè dữ liệu
đang tạo. Không xóa processed_v2 hoặc .user_checkpoints cũ.

```powershell
cd "C:\Users\admin\Downloads\Insider threat\github-loi-version"
$taskPython = "C:\Users\admin\Downloads\ANOMALY-DETECTION-master\.venv\Scripts\python.exe"
& $taskPython scripts/patch_processed_features.py --config configs/base.yaml --resume
```

Đầu ra bản đủ: data/processed_v3_patch. Chỉ dùng khi
manifests/spec003_manifest.json có partial=false.

Chỉ đo một bucket (đầu ra không được dùng làm kết quả nghiên cứu):

```powershell
& $taskPython scripts/patch_processed_features.py --config configs/base.yaml --buckets 0 --output-root data/processed_v3_patch_benchmark --resume
```

Phần dùng chung vẫn phải đọc feature/base của cả tổ chức để không tính sai
Role/Global khi chạy một bucket. Phần canonical chỉ đọc logon/file cho bucket
được chọn. Bước mask và deviation bị ảnh hưởng thực hiện một lần, không tính
lại HTTP feature, entity history hoặc run compression.

Những giá trị được phép cập nhật: f011/f012/f038/f080/f090, f013/f015 và
deviation phụ thuộc f014/f016; f076/f091 được đánh dấu không xác định khi
không có lịch sử người nhận cho baseline. Không tính lại Q99 của mass-email.
Các f-column khác được kiểm tra bằng nhau chính xác với processed_v2.
Sequence chỉ sửa mask revisit, mọi trường giá trị được kiểm tra bằng nhau.
Ô f-column không thuộc whitelist có thể vẫn khác 0 khi mask=false: model
phải tôn trọng mask. Không tự xóa cột HTTP, cột trùng hoặc thay ngưỡng tầng.

Thống kê và giá trị chưa sửa lấy từ bộ cũ; các lỗi/method decisions ngoài
SPEC-004/005 vẫn còn, không gọi bộ này là đã loại mọi artifact/leakage.

Sau khi bản đủ xong, tạo lại model-data và scaler:

```powershell
& $taskPython scripts/prepare_model_data.py --config configs/base.yaml --processed-root data/processed_v3_patch
```

Manifest có SHA256 output, fingerprint nguồn, phạm vi cột và thời gian.
Checkpoint theo bucket được kiểm hash trước khi skip. Nếu code/nguồn thay đổi
và bị chặn signature, dùng --output-root mới; không ghi đè run của nhóm model.
Giữ cả manifest/hash cũ và mới để thông báo rõ bộ dữ liệu dùng trong mỗi run.

## Số đo đã chạy

38 test qua (1 cảnh báo PyTorch). Diagnostic bucket 000: 4.499 user-day,
156.881 Sequence row; tổng 7 phút 13 giây. Trong đó 6 phút 2 giây là phần
mask/session deviation dùng chung toàn tổ chức, không lặp lại 64 lần.
Ba cột thời gian của bucket mất 4,2 giây; ghi feature/sequence mất 1,1 giây.
Diagnostic giữ nguyên chính xác mọi cột giá trị ngoài whitelist và toàn bộ
giá trị Sequence. Chưa chạy đủ 64 bucket bản vá; dự trù 20–60 phút để có dư
cho các bucket lớn, I/O và tiến trình khác. Đây là ước lượng, không phải
thời gian đã đo của bản đủ.

Bản đủ đã hoàn thành theo manifest: partial=false, 330.452 user-day và
12.523.202 Sequence row; tổng 715,39 giây (11 phút 55 giây). Hai kiểm tra
untouched_values_exact/sequence_values_exact đều true. Đây là số đo thực,
thay thế ước lượng 20–60 phút. Bộ chia sẻ cho nhóm model là processed_v3_patch.
