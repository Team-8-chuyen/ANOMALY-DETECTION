---
status: Accepted
version: 1.0
---

# SPEC-009 — Behaviour105 / Sequence29

Người dùng duyệt bổ sung 5 trường mỗi nhánh trong cuộc trò chuyện. Đây là
phần mở rộng riêng của v4_fast; không thay đổi 100/24 giá trị nền. Không dùng
answers, nhãn, domain tuyển dụng hoặc trạng thái nghỉ việc.

## Định nghĩa đã triển khai

Lịch sử cá nhân H=[D-30,D), bao gồm ngày D-30, loại ngày D. Không fallback
Role/Global cho các trường bổ sung. Không đủ nguồn/lịch sử: value=0, mask=false.
JS dùng log tự nhiên, nằm [0,ln(2)], phân phối trên union thực thể đầy đủ.

| Behaviour | Công thức / mask |
|---|---|
| f101 hostname_distribution_js_30d | JS giữa tỷ lệ request theo hostname ngày D và H; cả hai phải có hostname |
| f102 extension_distribution_js_30d | JS giữa tỷ lệ FILE event theo extension ngày D và H; loại extension trống |
| f103 recipient_distribution_js_30d | JS giữa tỷ lệ recipient hash (mỗi lần xuất hiện) ngày D và H; cả hai phải có recipient |
| f104 source_transition_surprisal_30d | Mean -ln((C(a,b)+alpha)/(C(a)+5alpha)) của cặp sự kiện raw liên tiếp cùng ngày D. Chỉ chấm khi nguồn a có support trong H |
| f105 file_new_activity_pc_ratio_30d | FILE event có PC chưa xuất hiện trong FILE history / FILE event có PC; cần FILE PC history |

Sequence dùng các run đúng SPEC-003: cùng token/PC, gap giữa event liên tiếp
<=5 phút, không qua ngày. Đặc trưng đánh giá tại event đầu run. Các transition
và gap baseline mới được học trên run, không trên raw event.

| Sequence mới (thứ tự 25–29) | Công thức / mask |
|---|---|
| token_transition_surprisal_30d | -ln((C(a,b)+alpha)/(C(a)+7alpha)); cần run trước cùng ngày và support a trong H; 7 loại token CERT |
| transition_gap_deviation_30d | abs(log1p(gap)-median lịch sử cùng cặp token)/(IQR+1); gap giữa đầu hai run, phút; cần lịch sử cặp |
| activity_pc_surprisal_30d | -ln((C(token,PC)+alpha)/(C(token)+alpha*(K+1))); K là số PC từng thấy trong run history H, thêm ô unseen; cần PC và support token |
| usb_elapsed_log1p | log1p(phút từ DEVICE_CONNECT gần nhất vẫn mở cùng PC, cùng ngày, trước event đầu run); Connect/Disconnect ghép FIFO; thiếu disconnect chỉ tồn tại tới hết ngày |
| activity_hour_surprisal_30d | -ln((C(token,hour)+alpha)/(C(token)+24alpha)); hour 0–23; cần support token trong H |

alpha mặc định 1; CLI cho history_days, alpha và run_gap_minutes. Mask Sequence
nối 5 bit vào 24 bit hiện tại. f101–105 có m101–105.

## Hiệu năng và đầu ra

Chỉ đọc cột canonical cần thiết từng bucket. Giữ nguyên 100/24 trường cũ,
đối chiếu user/day/event_index và token trước join. Baseline dùng rolling Counter
và gap list, không quét toàn tổ chức. Checkpoint sau mỗi bucket; kiểm hash input,
code và output khi resume. Job dở bucket phải tính lại bucket đó.

Output mặc định data/processed_v4_extended, manifest SPEC-009. Không tương thích
loader hard-code 100/24: bên model phải đọc 105/29 và dùng mask mới, không tự
log thêm các trường đã log/probability/JS. Đây là thay đổi input cần ablation riêng.

## Nghiệm thu

- JS khớp giá trị tay; không đổi hàng/giá trị nền.
- Tương lai và user khác không ảnh hưởng feature quá khứ.
- Lịch sử hết hạn bị loại; ngày D không cập nhật baseline của chính nó.
- USB context chấm đúng khi mở/đóng, run khớp token/index nguồn.
- Full output có cùng tổng rows và sequence_rows với v4_fast.

## Review

Truy vết: 5+5 trường được người dùng yêu cầu. Khoa học: lịch sử day-exclusive;
HTTP distribution/transition vẫn có thể chịu artifact tổng hợp của CERT, cần
ablation; chưa khẳng định tăng metric hoặc không tương quan với cột cũ.
Sẵn sàng dev: input canonical có trường cần thiết; runner chặn mismatch.
Thời gian full chỉ ước lượng từ bucket thật sau smoke, không nhân overhead cũ.

## Bằng chứng code review

1. Khớp spec: schema smoke 105/29, khóa/token run khớp; giá trị nền exact.
2. Đúng đắn: 5 test qua (2,04 giây), gồm JS tay, USB, future/user isolation,
   cửa sổ hết hạn. Không đánh giá model hoặc dùng answers.
3. Chạy được: bucket 000 đủ 4.499/156.881 hàng, 94,77 giây; partial=true.
   Full chưa chạy. Ước tính full 1,5–3 giờ theo bucket thật, tùy I/O/user.

Kết luận: sẵn sàng chạy tiền xử lý đầy đủ. Chưa có kết quả metric để kết luận
hiệu quả phát hiện. Loader model hiện tại chưa được nâng cấp trong phạm vi này.
