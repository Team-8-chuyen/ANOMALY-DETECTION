# SPEC-004 — Sửa tính đúng đắn tiền xử lý

Status: Accepted — người dùng duyệt phạm vi bằng “ok làm đi”, 2026-12-04.

Giữ registry 100/24, ngưỡng Personal 20 ngày, Role 5 user/100 user-day,
hash 2048 và HTTP volume. Không sửa raw hoặc ghi đè processed_v2.

1. f011/f012: khoảng cách tròn theo phút từ min logon/max logoff ngày D
   đến median mọi logon/logoff tương ứng trong [D-30,D), như SPEC-001.
   distance(a,b)=min(abs(a-b),1440-abs(a-b)).
2. f038: trung bình distance từng thời điểm FILE ngày D đến median FILE
   trong [D-30,D). Không có sự kiện hiện tại hoặc lịch sử: NaN/mask false.
3. f090: min(tổng Device→File, tổng File→HTTP) trên [D-6,D], đúng 7 ngày.
   Đây là proxy đồng xuất hiện; không chứng minh một chuỗi ba sự kiện hoàn chỉnh.
4. Mask: đếm 0 là hợp lệ; tỷ lệ cần mẫu số >0; thời gian cần sự kiện/phiên;
   thống kê lịch sử cần lịch sử; deviation cần baseline hữu hạn. Tính mask
   trước khi thay NaN/inf bằng 0. Role/Global hợp lệ không bị mask chỉ vì
   Personal thiếu 20 ngày. Audit ghi tầng và số user-day trong baseline.
5. Attachment: numeric nonnegative integer được đọc như số lượng, thiếu là 0;
   danh sách tên tệp vẫn được đếm. Giá trị số âm hoặc không nguyên bị từ chối.
   Chuẩn hóa email mới vào interim riêng; bốn nguồn còn lại chỉ đọc bản cũ.
6. Revisit gap: giữ lần xuất hiện gần nhất trong toàn quá khứ, không cắt 30 ngày;
   mask false khi chưa từng thấy. Cột frequency/novelty vẫn dùng [D-30,D).
7. Checkpoint mới có hash code, config, đầu vào canonical theo bucket và LDAP;
   không chấp nhận chữ ký legacy. Manifest partial=true cho smoke/subset user.

Kiểm thử: số 0 hợp lệ/không áp dụng, deviation không đủ baseline, thời điểm
qua nửa đêm, biên D-30/D-6, future-invariance, attachment 0/3/blank/list,
mask revisit, checkpoint thay khi code/input đổi; regression toàn bộ tests.

Đầu ra mặc định bản sửa: data/processed_v3; chỉ chạy smoke trước. Full chạy
theo lệnh bàn giao; không tự mở test hoặc huấn luyện model.

## Kết quả xác minh 2026-12-04

- 34 passed, 1 cảnh báo PyTorch nested tensor; 67,29 giây toàn bộ suite.
- Test tích hợp hai CLI: raw email CSV → overlay → feature/sequence Parquet;
  chạy lại --resume thành công; smoke partial=true; SHA đầu ra tồn tại.
- Đổi file canonical làm đổi chữ ký đầu vào bucket.
- 1.000 email raw: numeric attachments khớp 100%; 713 dòng bằng 0, không bị
  biến thành 1. Chỉ đọc mẫu, không ghi lại raw hoặc canonical cũ.
- Chưa dựng đủ processed_v3; chưa có benchmark user/bucket thật bản sửa.
- Review: đúng phạm vi được duyệt; time-window/missingness regression qua;
  CLI và hướng dẫn bàn giao sẵn sàng. Không kết luận đã loại HTTP artifact.
