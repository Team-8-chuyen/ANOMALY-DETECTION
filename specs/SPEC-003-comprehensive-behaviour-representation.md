# SPEC-003 — Nâng cấp toàn diện biểu diễn hành vi KB1–KB3

| Trường | Giá trị |
|---|---|
| Status | Accepted |
| Version | 1.1 |
| Ngày | 2026-11-26 |
| Thành phần | C1 dữ liệu dẫn xuất · C2 Behaviour · C3 Sequence · C7 ablation |
| Phụ thuộc | SPEC-001 v1.1; SPEC-002 v1.1; DL-025 → DL-028 |

## 1. Mục tiêu

Nâng cấp biểu diễn hai luồng để tăng khả năng nhận ra ba dạng hành vi của CERT r4.2 mà không sửa raw log, không dùng `answers` để tạo đặc trưng và không làm hai nhánh mất cân bằng:

- KB1: đăng nhập ngoài giờ, USB, file và HTTP bất thường;
- KB2: thay đổi HTTP/email kéo dài rồi USB tăng trước khi nghỉ;
- KB3: PC lạ, device/file trên PC lạ và email hàng loạt.

Kết quả cần trả lời liệu biểu diễn tổng quát bằng độ lệch, novelty/rarity, motif nhiều nguồn và ngữ cảnh bảy ngày có cải thiện Recall cân bằng theo scenario so với SPEC-001 hay không. Spec không cam kết metric tăng trước khi chạy ablation cố định trên validation.

## 2. Ngoài phạm vi

- Không thay nội dung, số dòng hoặc nhãn của CERT r4.2.
- Không dùng domain, user, event ID hoặc quy tắc rút ra từ `answers` để tạo feature.
- Không tạo đặc trưng “sắp nghỉ việc”, ngày còn lại hoặc snapshot LDAP tương lai.
- Không đổi kiến trúc AE, alpha fusion, ngưỡng hay mở test.
- Không ghi đè `data/processed`; đầu ra mới nằm trong `data/processed_v2`.

## 3. Đầu vào và đầu ra

### 3.1 Đầu vào bất biến

- `data/interim/canonical_events/source=*/.../*.parquet` từ SPEC-001.
- LDAP as-of theo tháng trong `data/raw/cert-r4.2/LDAP`.
- Checksum và manifest canonical phải được đọc trước/sau; pipeline không có quyền ghi vào raw hoặc canonical.

### 3.2 Đầu ra phiên bản mới

```text
data/processed_v2/
├── .user_checkpoints/bucket-NNN/{features,sequences}/<user>.parquet
├── user_day_features/bucket-NNN.parquet
├── user_day_sequences/bucket-NNN.parquet
└── manifests/spec003_manifest.json
```

Mỗi output ghi `spec_version=SPEC-003-v1`, checksum config, registry feature, số dòng và khoảng ngày. `--resume` chỉ skip checkpoint nếu checksum input + config + registry trùng; khác thì báo stale và yêu cầu `--force-bucket`, không âm thầm dùng file cũ.

## 4. Quy tắc chống leakage và tác động dữ liệu

1. Raw và canonical là read-only; checksum trước/sau phải giống nhau.
2. Tại ngày `D`, mọi lịch sử chỉ lấy từ `[D-W,D)`; ngày `D` và tương lai không tham gia baseline/novelty.
3. Role dùng LDAP as-of của từng ngày lịch sử. Không suy role từ tương lai.
4. Personal baseline cần ít nhất 20 ngày hoạt động hợp lệ trong `[D-30,D)`.
5. Nếu thiếu Personal, Role baseline cần ít nhất 5 user khác nhau và 100 user-day trong `[D-30,D)`; loại chính user đang chấm.
6. Nếu thiếu Role thì dùng Global trên `[D-30,D)`, loại chính user đang chấm.
7. `answers` chỉ được đọc bởi bước evaluation sau khi output đã đóng checksum; tuyệt đối không import trong package `itd.features`.
8. Hash entity dùng SHA-256 với namespace (`pc:`, `host:`, `recipient:`, `extension:`), lấy số nguyên modulo 2.048. Trong Sequence, ID được chia 2.048 về `[0,1]` trước robust scaling để boundary/padding không tạo sai số cực lớn. Không dùng Python `hash()` vì không ổn định giữa process.
9. Split, scaler, vocab và lựa chọn `max_len` chỉ fit trên train theo SPEC-002.

## 5. Công thức dùng chung

### 5.1 Độ lệch robust theo tầng

Với giá trị hiện tại `x`, baseline được chọn bằng fallback cứng Personal → Role → Global:

```text
scale = IQR(B) + 1
positive_deviation(x,B) = log1p(max(0, (x - median(B)) / scale))
```

`+1` ổn định trường hợp lịch sử toàn 0; không clip theo nhãn. Với thời điểm trong ngày, dùng khoảng cách vòng tròn đến median lịch sử rồi `log1p`. Mỗi cột deviation phải kèm `baseline_level ∈ {PERSONAL,ROLE,GLOBAL}` trong manifest thống kê, nhưng level không trở thành feature nghiệp vụ.

### 5.2 Xu hướng 7/30 ngày

```text
trend_7d_30d = log((mean(x[D-7,D)) + 1) / (mean(x[D-30,D)) + 1))
```

Giữ dấu để biểu diễn tăng/giảm; model-data robust-scale trên train.

### 5.3 Novelty và rarity

- `entity_novelty_30d=1` khi entity hiện tại không xuất hiện trong `[D-30,D)` của user, ngược lại 0.
- `entity_past_frequency` là số lần entity xuất hiện trong `[D-30,D)`.
- `entity_rarity=1/(1+entity_past_frequency)`.
- `revisit_gap_log1p=log1p(số phút từ lần xuất hiện gần nhất trước D)`; chưa từng xuất hiện nhận 0 và mask=false, novelty đã mang tín hiệu unseen.

### 5.4 Motif

Motif chỉ dựa vào thứ tự và khoảng cách thời gian, áp dụng cho mọi user:

- `A_then_B_30m`: số cặp A trước B không quá 30 phút trong ngày;
- motif 7 ngày dùng `[D-6,D]` nhưng phần lịch sử trước D chỉ làm ngữ cảnh;
- không lọc motif theo nhãn hoặc theo danh tính insider.

## 6. Behaviour100 v2

Output vẫn có đúng 100 value `f001..f100`, 100 mask `m001..m100`, metadata `user,day`. Registry mới thay hoàn toàn registry SPEC-001; không nối thêm thành 115.

### 6.1 Logon — f001–f016

1. `logon_count`; 2. `logoff_count`; 3. `distinct_logon_pc_count`; 4. `after_hour_logon_count`; 5. `foreign_pc_logon_count`; 6. `foreign_pc_logon_ratio`; 7. `new_pc_logon_count_30d`; 8. `logon_count_deviation_30d`; 9. `after_hour_logon_deviation_30d`; 10. `foreign_pc_logon_deviation_30d`; 11. `first_logon_time_deviation_30d`; 12. `last_logoff_time_deviation_30d`; 13. `work_span_minutes`; 14. `work_span_deviation_30d`; 15. `total_session_minutes`; 16. `session_minutes_deviation_30d`.

### 6.2 Device — f017–f032

17. `connect_count`; 18. `disconnect_count`; 19. `device_session_count`; 20. `device_active_minutes_total`; 21. `device_distinct_pc_count`; 22. `after_hour_connect_count`; 23. `foreign_pc_connect_count`; 24. `foreign_pc_connect_ratio`; 25. `new_device_pc_count_30d`; 26. `connect_count_deviation_30d`; 27. `device_minutes_deviation_30d`; 28. `after_hour_connect_deviation_30d`; 29. `device_activity_trend_7d_30d`; 30. `file_during_device_session_count`; 31. `file_during_device_session_ratio`; 32. `device_file_burst_count_5m`.

Device session ghép `CONNECT → DISCONNECT` theo cùng user+PC; chỉ file trong đoạn thời gian đã ghép mới tính f030–f032. Session thiếu đầu/cuối không tự suy thời gian.

### 6.3 File — f033–f048

33. `file_event_count`; 34. `distinct_filename_count`; 35. `distinct_extension_count`; 36. `extension_entropy`; 37. `repeated_filename_count`; 38. `file_time_deviation_30d`; 39. `after_hour_file_count`; 40. `foreign_pc_file_ratio`; 41. `file_count_deviation_30d`; 42. `distinct_file_deviation_30d`; 43. `after_hour_file_deviation_30d`; 44. `file_activity_trend_7d_30d`; 45. `file_burst_count_5m`; 46. `file_burst_deviation_30d`; 47. `rare_extension_count_30d`; 48. `new_extension_count_30d`.

### 6.4 HTTP — f049–f064

49. `http_request_count`; 50. `distinct_url_count`; 51. `distinct_hostname_count`; 52. `distinct_path_count`; 53. `repeated_url_count`; 54. `repeated_hostname_count`; 55. `new_hostname_count_7d`; 56. `new_hostname_count_30d`; 57. `new_hostname_ratio_30d`; 58. `rare_hostname_request_count_30d`; 59. `rare_hostname_ratio_30d`; 60. `hostname_frequency_deviation_30d`; 61. `hostname_revisit_streak_30d`; 62. `http_activity_trend_7d_30d`; 63. `distinct_hostname_trend_7d_30d`; 64. `after_hour_http_deviation_30d`.

`rare_hostname_request` là request có `past_frequency≤1`; ngưỡng này là định nghĩa rarity, áp dụng trước khi xem nhãn. `hostname_revisit_streak` là số ngày lịch liên tiếp kết thúc không muộn hơn D mà cùng hostname xuất hiện; lấy max trong các hostname ngày D.

`hostname_frequency_deviation_30d` được tính cho từng hostname `h` xuất hiện ngày D: `log1p(max(0, count_D(h) − mean_daily_[D-30,D)(h)))`, sau đó lấy trung bình có trọng số theo `count_D(h)`. Ngày không truy cập h trong lịch sử được tính là 0.

### 6.5 Email — f065–f080

65. `email_sent_count`; 66. `recipient_total_count`; 67. `unique_recipient_count`; 68. `external_recipient_total`; 69. `external_recipient_ratio`; 70. `new_external_recipient_count_7d`; 71. `new_external_recipient_count_30d`; 72. `email_count_deviation_30d`; 73. `recipient_count_deviation_30d`; 74. `external_recipient_deviation_30d`; 75. `email_activity_trend_7d_30d`; 76. `mass_email_count`; 77. `mass_email_deviation_30d`; 78. `foreign_pc_email_count`; 79. `new_recipient_ratio_30d`; 80. `attachment_email_count`.

`mass_email` không dùng nhãn: tại D, một email là mass khi recipient count vượt `Q99` của baseline quá khứ được chọn bằng cùng fallback Personal → Role → Global trong §4–5. f077 là positive deviation của `max_recipient_count_today` so với baseline đó. Không lấy Q99 từ ngày D, tương lai hoặc answers.

### 6.6 Cross-source — f081–f092

81. `total_event_count`; 82. `active_source_count`; 83. `source_transition_count`; 84. `source_transition_entropy`; 85. `inter_event_gap_p95_minutes`; 86. `device_then_file_count_30m`; 87. `file_then_http_count_30m`; 88. `http_then_external_email_count_24h`; 89. `foreign_logon_then_email_count_24h`; 90. `device_file_http_motif_count_7d`; 91. `foreign_pc_mass_email_motif_count`; 92. `multi_source_escalation_7d_30d`.

f090 đếm bộ ba theo thứ tự DEVICE→FILE→HTTP trong bảy ngày, không yêu cầu domain cụ thể. f092 là trung bình có trọng số bằng nhau của trend Device, File, HTTP và Email; không dùng label để học trọng số.

### 6.7 History — f093–f100

Giữ nguyên SPEC-001: 93. `active_days_last_7`; 94. `active_days_last_30`; 95. `total_events_mean_7d`; 96. `total_events_mean_30d`; 97. `total_events_std_30d`; 98. `short_long_activity_ratio`; 99. `days_since_last_active_day`; 100. `days_in_current_role`.

## 7. Sequence24 v2

### 7.1 Schema sự kiện

Mỗi event sau nén vẫn có đúng 24 field logic:

**12 field chung**

1. `event_token`; 2. `time_sin`; 3. `time_cos`; 4. `gap_log1p`; 5. `gap_bucket`; 6. `calendar_context`; 7. `pc_context`; 8. `pc_bucket_id`; 9. `pc_novelty_30d`; 10. `pc_role_rarity_30d`; 11. `run_count_log1p`; 12. `run_span_log1p`. `pc_role_rarity_30d=1/(1+n)` với `n` là số user khác cùng role đã dùng PC đó trong `[D-30,D)`.

**2 field FILE**

13. `file_extension_bucket_id`; 14. `file_extension_novelty_30d`.

**4 field HTTP**

15. `hostname_bucket_id`; 16. `hostname_novelty_30d`; 17. `hostname_frequency_log1p_30d`; 18. `hostname_revisit_gap_log1p`.

**6 field EMAIL**

19. `recipient_set_bucket_id`; 20. `recipient_count_log1p`; 21. `external_recipient_ratio`; 22. `recipient_novelty_ratio_30d`; 23. `recipient_rarity_mean_30d`; 24. `sender_context`.

`recipient_set_bucket_id` hash chuỗi các recipient hash đã sort; không ghi recipient thô. Field không áp dụng nhận 0/UNK và mask=false. Token `DAY_START`, `DAY_END` có mask thuộc tính false ngoài field 1.

### 7.2 Nén run

Giữ quy tắc SPEC-001: cùng user-day, `event_token`, PC và gap ≤5 phút. Với entity categorical không đồng nhất trong run, dùng `MIXED` rồi hash namespace tương ứng; novelty của run là max; rarity là mean có trọng số `run_count`.

### 7.3 Cửa sổ bảy ngày

Với target user-day D, loader lấy sự kiện `[D-6,D]`, chèn `DAY_START/DAY_END` cho đủ cả bảy ngày lịch, kể cả ngày rỗng. Parquet vẫn lưu event theo ngày một lần; loader ghép động để tránh nhân bản dữ liệu.

`max_len` giữ quy tắc đã duyệt ở SPEC-002: chọn từ `{64,128,256}` theo p99 train, tối đa 256. Để không mất token target-day:

1. Chia token của ngày D thành các target chunk liên tiếp, mỗi chunk tối đa `max_len`.
2. Với từng chunk, prepend các context token mới nhất từ D−6 đến D−1 cho tới khi đầy.
3. Mỗi target token xuất hiện đúng một lần trong các chunk; context có thể lặp.
4. Train reconstruction trên mọi token không padding; điểm user-day chỉ tổng hợp lỗi của target token, không tính context token.
5. Nếu ngày D rỗng thì không tạo sample model; history vẫn phản ánh ngày trống ở target kế tiếp.

Quy tắc này bảo toàn ngày cần chấm và cho model thấy tối đa ngữ cảnh gần nhất trong giới hạn VRAM.

## 8. Model-data và ablation

`prepare_model_data.py --processed-root data/processed_v2` phải tạo artifact riêng, không dùng scaler/vocab cũ. Bốn cấu hình validation cố định:

| ID | Behaviour | Sequence | Mục đích |
|---|---|---|---|
| E0 | SPEC-001 | SPEC-001 một ngày | Baseline đã có |
| E1 | Behaviour100 v2 | SPEC-001 một ngày | Tác động deviation/novelty/motif |
| E2 | SPEC-001 | Sequence24 v2 bảy ngày | Tác động sequence mới |
| E3 | Behaviour100 v2 | Sequence24 v2 bảy ngày | Hệ thống đầy đủ |

Không thay hyperparameter dựa trên label scenario. Dùng cấu hình model đã chốt hoặc tune không nhãn theo SPEC-002. Test chưa được mở.

## 9. Chỉ số

Trên validation đã được phép đánh giá:

- PR-AUC và ROC-AUC tổng;
- Recall@1%, Recall@5% riêng KB1, KB2, KB3;
- `MacroRecall@k=(Recall_KB1+Recall_KB2+Recall_KB3)/3`;
- actor detection rate: insider có ít nhất một ngày trong top-k;
- time-to-detect theo ngày so với sự kiện độc hại cuối của actor;
- FPR@k và số cảnh báo trên 1.000 user-day;
- bootstrap CI ghép cặp E0–E3 trên cùng user-day.

Không được tuyên bố cải thiện nếu chỉ PR-AUC tổng tăng nhưng MacroRecall giảm hoặc một scenario giảm mạnh; phải báo đầy đủ bảng scenario.

## 10. Thay đổi code dự kiến

| Tệp | Thay đổi |
|---|---|
| `configs/base.yaml` | thêm section `representation_v2` và `paths.processed_v2` |
| `src/itd/utils/config.py` | dataclass + validation SPEC-003 |
| `src/itd/features/tier_baselines.py` | fallback Personal→Role→Global, deviation/trend |
| `src/itd/features/entity_history.py` | SHA-256 bucket, novelty, rarity, revisit |
| `src/itd/features/count_features_v2.py` | registry và công thức Behaviour100 v2 |
| `src/itd/features/sequence_tokens_v2.py` | Sequence24 v2 |
| `src/itd/features/motifs.py` | motif tổng quát theo thời gian |
| `src/itd/training/loaders.py` | ghép cửa sổ 7 ngày, context/target mask |
| `scripts/rebuild_context_features.py` | CLI bucket checkpoint/resume, chỉ đọc canonical |
| `scripts/prepare_model_data.py` | chọn processed root, threshold train-only |
| `tests/test_spec003.py` | schema, công thức, leakage, checksum, window tests |

Không sửa trực tiếp registry SPEC-001 để E0 vẫn tái lập được.

## 11. CLI dự kiến

```powershell
.\.venv\Scripts\python scripts\rebuild_context_features.py `
  --config configs/base.yaml `
  --resume

.\.venv\Scripts\python scripts\prepare_model_data.py `
  --config configs/base.yaml `
  --processed-root data/processed_v2
```

`--smoke --buckets 0 --max-users 2` chỉ chạy fixture/subset xác định, không đọc test split và không thay checkpoint full.

## 12. Tiêu chí chấp nhận

| # | Tiêu chí | Cách kiểm |
|---|---|---|
| AC-01 | Raw/canonical checksum trước và sau giống nhau | integration test |
| AC-02 | Behaviour có đúng 100 value + 100 mask theo registry §6 | schema test |
| AC-03 | Mỗi nguồn chính 16, Cross 12, History 8 | registry test |
| AC-04 | Sequence có đúng 24 field và mask đúng nguồn | schema/mask test |
| AC-05 | Hash entity deterministic, namespace khác nhau không va chạm logic | unit test |
| AC-06 | Thay dữ liệu sau D không đổi feature/novelty/baseline tại D | leakage L2 test |
| AC-07 | Role baseline loại user đang chấm và dùng LDAP as-of | leakage test |
| AC-08 | Không module feature nào import/read `answers` | static test |
| AC-09 | Window `[D-6,D]` có đủ boundary; mỗi target token được score đúng một lần | loader property test |
| AC-10 | Context token không đóng góp user-day anomaly score | loss/score test |
| AC-11 | Scaler, vocab và max_len chỉ fit train; Q99 mass-email chỉ dùng baseline quá khứ | split/provenance test |
| AC-12 | Resume chỉ skip checkpoint cùng checksum; stale checkpoint bị chặn | checkpoint test |
| AC-13 | E0 đọc output cũ không thay đổi; E1–E3 dùng artifact riêng | regression test |
| AC-14 | Báo cáo validation có Recall từng KB và MacroRecall | report test |

## 13. Ước tính vận hành

Trên laptop RTX 3050 4GB, SSD và dữ liệu canonical hiện có:

- smoke 2 user/1 bucket: 5–20 phút;
- dựng `processed_v2` đủ 64 bucket: khoảng 3–8 giờ, phụ thuộc I/O;
- model-data v2: 20–60 phút;
- Sequence bảy ngày có thể tăng thời gian train 1,5–3 lần so với một ngày; checkpoint model giữ nguyên.

Không tự chạy full preprocessing, full training hoặc mở test khi chưa có yêu cầu riêng.

### 13.1 Tối ưu vận hành v1.1

Người dùng duyệt phương án Polars lazy/streaming ngày 2026-11-26. Thay đổi chỉ tối ưu thực thi, không đổi registry, công thức, lịch sử past-only hoặc output khoa học:

- đọc từng bucket bằng `scan_parquet`, ghép schema theo source và `collect(engine="streaming")`;
- nén run Sequence bằng group aggregation native của Polars;
- thống kê entity dùng mảng liên tục, cache frequency theo ngày và không cập nhật lịch sử cho tới khi hết ngày;
- checkpoint mỗi user có chữ ký config/registry/implementation; checkpoint cũ thiếu chữ ký được tính lại;
- log thời gian từng user (`base`, `sequence`, `write`), từng bucket (`load`, `total`, `ETA`), từng bước finalize và tổng toàn run;
- thiếu LDAP phải dừng sớm, không được âm thầm chạy Role=`UNKNOWN`.

Manifest ghi `timings` gồm `load_seconds`, `base_seconds`, `sequence_seconds`, `checkpoint_write_seconds`, `finalize_behaviour_seconds`, `finalize_sequence_seconds`, `output_write_seconds` và `total_seconds`.

## 14. Review ba vòng

### Vòng 1 — Đầy đủ và truy vết

| Kiểm tra | Kết quả |
|---|---|
| Mục tiêu, đầu vào/ra, công thức, schema, code, CLI, AC | READY |
| Truy vết quyết định | DL-025 → DL-028 |
| Bảo toàn E0 và dữ liệu raw | READY |

### Vòng 2 — Đúng đắn khoa học

| Kiểm tra | Kết quả |
|---|---|
| Không dùng answers để tạo feature | READY |
| Past-only Personal/Role/Global | READY |
| Train-only scaler/vocab/max_len; Q99 mass-email dùng quá khứ | READY |
| Đánh giá cân bằng ba scenario | READY |
| Không hứa trước metric | READY |

### Vòng 3 — Sẵn sàng phát triển

| Kiểm tra | Kết quả |
|---|---|
| Registry và shape xác định | READY |
| Chữ ký module/CLI và checkpoint xác định | READY |
| Test leakage, regression và window xác định | READY |
| Thời gian/VRAM có phương án giới hạn 256 token | READY |

**Kết luận: READY. Người dùng duyệt SPEC-003 v1.0 ngày 2026-11-25 và cho phép bắt đầu code.**

## 15. Kết quả triển khai

- Code hoàn thành ngày 2026-11-25; pipeline v2 song song, không thay E0.
- `pytest`: 20 passed, 1 warning PyTorch về nested tensor; không có test fail.
- Smoke một user thật: 346 user-day, 4.207 sequence row; resume finalize 34,27 giây.
- Model-data: `max_len=128`, `sequence_context_days=7`, không có positive label trong user smoke.
- Behaviour hai epoch: best validation loss `0.7130075097`, 30 score hữu hạn.
- Sequence hai epoch: best validation loss `2.2089064121`, 30 score hữu hạn.
- Full 64 bucket, full training và test chưa chạy.
- Bản 1.1 chuyển I/O và nén run sang Polars streaming; 4/4 test SPEC-003 qua trong 23,57 giây. Chưa có thời gian full-run thực tế; ETA sẽ được hiệu chỉnh từ log bucket đầu tiên.
- Tối ưu finalize ngày 2026-11-26: chỉ tính Role/Global khi Personal chưa đủ; role-rarity tính một lần trên khóa duy nhất `day–role–PC–user` rồi join về event. Benchmark 4 bucket/55 user/19.047 user-day/698.708 sequence row: Behaviour finalize 128,77 giây, Sequence finalize 9,59 giây, tổng run resume 205,36 giây.
- Sửa giới hạn RAM ngày 2026-11-26: không `copy`/merge toàn bộ Sequence. Pipeline quét khóa tối thiểu để lập rarity mapping rồi đọc–gắn–ghi từng bucket. Benchmark 4 bucket sau sửa: 698.708 sequence row, mapping 4,61 giây, ghi tuần tự 5,59 giây, tổng 203,48 giây; không còn cấp phát mảng 1,77 GiB.

Review code ba vòng: **READY** — khớp registry 100/24; future-invariance/entity/window tests qua; CLI và model smoke chạy được.

### 15.1 Full preprocessing đã hoàn thành

- Manifest: `data/processed_v2/manifests/spec003_manifest.json`, `partial=false`.
- Behaviour: 330.452 user-day, 100 giá trị `f001–f100` và 100 mask `m001–m100`.
- Sequence: 12.523.202 row, 24 trường thuộc tính cùng `attribute_mask`.
- Tổng thời gian: 4.265,08 giây; raw/canonical không bị sửa (`raw_or_canonical_modified=false`).
- Từ điển bàn giao cho nhóm model: `docs/Dac_ta_du_lieu_tien_xu_ly_SPEC003.docx`; script tái tạo tài liệu: `scripts/build_feature_dictionary_docx.py`.
