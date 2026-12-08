# Tạo processed v4 mở rộng

Nguồn: processed_v4_fast đủ 64 bucket và data/interim/canonical_events.
Chỉ phần mới cần đọc canonical; không chạy lại tiền xử lý raw hoặc baseline cũ.

```powershell
python scripts/extend_processed_v4.py --buckets 0 --output-root data/processed_v4_extended_smoke --resume
python scripts/extend_processed_v4.py --output-root data/processed_v4_extended --resume
```

Mỗi bucket có checkpoint SHA-256 input/output; chạy lại đúng lệnh để resume.
Output gồm user_day_features (105 values +105 masks), user_day_sequences
(29 fields + attribute_mask 29 bit) và manifests/spec009_manifest.json.
Chỉ dùng bản full có partial=false. Không ghép bucket smoke với bản full.

Registry mới và công thức ở SPEC-009. Model hard-code 100/24 cần sửa loader
và input dimension; không thể dùng checkpoint mô hình cũ trực tiếp với 105/29.
Các đặc trưng mới là ứng viên có công thức generic, chưa có bằng chứng tăng metric.
Đánh giá 100/24, 105/24, 100/29, 105/29 trên cùng protocol và seed.

Không đưa JS, surprisal, tỷ lệ, normalized deviation qua log1p lần nữa.
usb_elapsed_log1p đã log. Các mask không phải nhãn. Dữ liệu thiếu được giữ
value=0/mask=false; loss và scaler phải tôn trọng mask.
