---
spec: SPEC-008
title: Tiền xử lý v4 — sửa mask và bổ sung tín hiệu hành vi quá khứ
status: Proposed
version: 0.1
---

# 1. Mục tiêu

Tạo `processed_v4_maskfix` từ `processed_v3_patch`, không ghi đè v3, nhằm sửa các mask không đúng và bổ sung tín hiệu hành vi tổng quát để đánh giá insider threat mà không sử dụng `answers`, scenario hoặc thông tin tương lai.

# 2. Phạm vi

## 2.1. Sửa bắt buộc

1. `hostname_revisit_streak_30d` nhận `mask=false` khi `http_request_count=0`.
2. Mọi giá trị có `mask=false` được ghi thành `0` trong bản v4.
3. Manifest ghi rõ các cột và số ô thay đổi so với v3.
4. Các cột ngoài whitelist phải giữ nguyên bit-for-bit.

## 2.2. Đặc trưng bổ sung

Không mở rộng 100 cột ngay trong bản đầu. Tạo các cột ứng viên trong bảng phụ `candidate_features`, chỉ tính từ canonical events và lịch sử `[D-60,D)`:

- `usb_activity_trend_7d_60d`: log-ratio hoạt động USB 7 ngày với 60 ngày trước đó.
- `file_activity_trend_7d_60d`: log-ratio hoạt động file 7/60 ngày.
- `after_hour_source_ratio_30d`: tỷ lệ sự kiện ngoài giờ trong lịch sử 30 ngày.
- `source_entropy_30d`: entropy phân bố nguồn trong 30 ngày.
- `new_pc_count_60d`: số PC mới so với `[D-60,D)`.
- `burst_deviation_30d`: độ lệch số burst hiện tại so với lịch sử cá nhân.
- `device_file_lag_median_30d`: trung vị thời gian device→file trong lịch sử quá khứ.
- `file_email_lag_median_30d`: trung vị thời gian file→email trong lịch sử quá khứ.

Các ứng viên chỉ được đưa vào registry model sau khi kiểm tra tỷ lệ missing, tương quan, ablation và leakage.

# 3. Chống leakage

- Không đọc `answers` trong bước tạo feature.
- Không dùng `scenario`, `start`, `end`, nghỉ việc hoặc trạng thái insider.
- Mọi cửa sổ lịch sử là `[D-W,D)`, loại ngày D khỏi baseline.
- Không dùng domain/từ khóa tuyển dụng hoặc danh sách được suy ra từ insider.
- Tách train/validation/test theo thời gian.

# 4. Đầu ra

- `data/processed_v4_maskfix/behaviour/`
- `data/processed_v4_maskfix/sequence/`
- `data/processed_v4_maskfix/candidate_features/`
- `data/processed_v4_maskfix/manifests/manifest.json`

`processed_v3_patch` được giữ nguyên làm mốc so sánh.

# 5. Tiêu chí nghiệm thu

- AC-01: v3 không bị thay đổi.
- AC-02: mọi ô `mask=false` trong bản v4 có value bằng 0.
- AC-03: ngày không có HTTP có `m061=false` cho `hostname_revisit_streak_30d`.
- AC-04: tất cả candidate feature chứng minh chỉ dùng dữ liệu trước ngày D.
- AC-05: số hàng Behaviour và Sequence không thay đổi.
- AC-06: checksum các cột ngoài whitelist khớp v3.
- AC-07: chạy smoke tối đa 20 user × 30 ngày thành công.
- AC-08: báo cáo ablation v3/v4 và v4+candidates trên cùng split; không chọn theo nhãn test.

# 6. Quyết định cần xác nhận

Bản này chọn phương án bảo thủ: sửa mask trước, tạo candidate features riêng, chưa tự ý thay registry 100 cột. Sau khi xem ablation, chỉ các candidate có cơ sở mới được thay thế cột yếu trong một spec tiếp theo.
