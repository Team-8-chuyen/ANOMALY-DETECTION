# Bàn giao bản sửa tiền xử lý SPEC-004

Ngày 2026-12-04. Registry 100/24 giữ nguyên; giá trị và mask khác bản
commit 2388f28. Word SPEC-003 trước đây mô tả processed_v2 và không phải
từ điển chuẩn của bản sửa này; đọc thêm SPEC-004 trước khi train.

## Những thay đổi

- f011/f012 được tính từ logon/logoff ngày D so với median các sự kiện cùng
  loại trong [D-30,D), dùng khoảng cách tròn 24 giờ.
- f038 là mean khoảng cách tròn của FILE hiện tại đến median FILE quá khứ,
  không còn là độ lệch chuẩn trong ngày. Thiếu hiện tại/quá khứ: mask=false.
- f090 dùng [D-6,D], bảy ngày lịch; vẫn là min hai tổng cặp sự kiện, không
  phải bằng chứng ghép được một chuỗi Device→File→HTTP hoàn chỉnh.
- Mask được tính trước khi điền 0, theo phép đo. Các count=0 vẫn có mask=true;
  tỷ lệ mẫu số 0, thời gian không có phiên, thống kê không đủ lịch sử hoặc
  baseline không xác định có mask=false. Không mask Role/Global chỉ vì
  Personal chưa đủ 20 ngày. Lịch sử rỗng cho novelty nghĩa là chưa thấy entity;
  history-count đi kèm cho phép phân biệt cold start.
- Revisit gap đo từ lần xuất hiện gần nhất trước ngày D trong toàn lịch sử;
  chưa từng xuất hiện: mask=false. Frequency/novelty vẫn dùng 30 ngày.
- attachments số 0/3 được giữ như số lượng 0/3; không đếm chuỗi thành một file.
- Audit baseline_levels.parquet có baseline_level, baseline_user_days,
  baseline_users; join theo (user,day). Số mẫu là của tầng, không phải số
  phép đo hữu hạn riêng cho mọi metric.
- Giữ nguyên HTTP, ngưỡng ba tầng và hash. Không tuyên bố đã loại HTTP artifact.

## Chạy lại

Chạy tại gốc github-loi-version, dùng môi trường đã cài dependency dự án.
Nếu máy dùng venv ở thư mục khác, thay `python` bằng đường dẫn python.exe đó.

```powershell
python scripts/rebuild_email_canonical.py --config configs/base.yaml --raw-email "C:\Users\admin\Downloads\ANOMALY-DETECTION-master\data\raw\cert-r4.2\email.csv" --resume

# Smoke 1 user trước, không phải dữ liệu để báo cáo kết quả nghiên cứu.
python scripts/rebuild_context_features.py --config configs/base.yaml --smoke --max-users 1 --resume

# Chỉ sau khi smoke đúng, dựng bản đủ (có checkpoint theo user).
python scripts/rebuild_context_features.py --config configs/base.yaml --resume

# Chạy sau khi manifest bản đủ xác nhận partial=false.
python scripts/prepare_model_data.py --config configs/base.yaml --processed-root data/processed_v3
```

Nếu raw đã ở paths.raw/email.csv thì bỏ --raw-email. LDAP phải tồn tại ở
paths.raw/LDAP. Bản email sửa nằm tại data/interim_v3, chỉ chứa source=email;
loader đọc bốn nguồn còn lại từ paths.interim. Không chạy lại prepare_data.py.

Đầu ra: data/processed_v3/user_day_features, user_day_sequences, manifests.
Smoke nằm riêng tại data/processed_v3/smoke. Không gộp smoke với bản đủ.
Tên manifest giữ spec003_manifest.json để tương thích, trường spec=SPEC-004-v1.0.
Manifest có SHA256 từng Parquet đầu ra và nguồn gốc canonical email.

Email có checkpoint từng CSV chunk; user checkpoint dựa vào SHA256 code,
config, LDAP và canonical của bucket. Code/input thay đổi sẽ không dùng lại
checkpoint cũ. Khi bị chặn stale manifest, dùng thư mục đầu ra mới; không
chạy --force-bucket trên processed_v2. Không tái sử dụng scaler/model đã fit
processed_v2 cho bản mới. Thông báo hash mới cho nhóm model trước khi đổi run.

Nếu máy tắt đột ngột để lại file lock, xác minh không còn tiến trình chạy
trước khi xóa đúng file lock được thông báo; không xóa checkpoint.

Thời gian phải đo lại từ lần tạo user mới. 4.265 giây của lần trước là resume/
finalize, không phải thời gian tạo lại toàn bộ. Log có thời gian từng chunk,
user, bucket, finalize và tổng. Chưa có benchmark full bản sửa.
