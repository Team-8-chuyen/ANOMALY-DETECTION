# Phát hiện Insider Threat — Tài liệu BA

Tài liệu sống của project: hệ thống đang làm gì, đã code tới đâu, chạy thế nào, vì sao quyết định như vậy. Cập nhật **mỗi lần code**; mọi thay đổi có một dòng Decision Log.

Bản 2026-11-26 · Version 1.10

## 1. Tổng quan

- **Mục tiêu**: phát hiện insider threat bằng anomaly detection kết hợp 2 luồng (chuỗi + đặc trưng), chuẩn hành vi 3 tầng Personal – Group – Global, ngưỡng thích ứng.
- **Câu hỏi nghiên cứu**: RQ1 · RQ2 · RQ3 (nguyên văn: `references/research-proposal.md` của skill `insider-threat-model-dev`).
- **Dữ liệu**: CERT r4.2 (DL-007). Số user, số insider, khoảng ngày ghi sau khi đếm từ dữ liệu thật.
- **Nơi code**: `D:\AI for BA\MW\Framework-rework` (DL-005). Cấu trúc thư mục: `README.md` § Cấu trúc.

## 2. Trạng thái thành phần

| Thành phần | Spec | Trạng thái | Test | Run gần nhất |
|---|---|---|---|---|
| C1 Dữ liệu & nhãn | SPEC-001 v1.1 · SPEC-003 v1.1 | Xong code; raw/canonical read-only; Polars streaming | 4/4 SPEC-003 tối ưu | Chờ full run |
| C2 Luồng đặc trưng | SPEC-003 v1.1 | Behaviour100 v2; checkpoint có chữ ký | 4/4 SPEC-003 tối ưu | `spec003-behaviour-smoke-final` |
| C3 Luồng chuỗi | SPEC-003 v1.1 | Sequence24 v2; nén run Polars; ngữ cảnh 7 ngày | 4/4 SPEC-003 tối ưu | `spec003-sequence-smoke-final` |
| C4 Hợp nhất điểm | SPEC-002 v1.0 | Xong code; chưa chạy full | 15/15 | synthetic smoke |
| C5 Chuẩn 3 tầng | | Chưa làm | | |
| C6 Ngưỡng thích ứng | | Chưa làm | | |
| C7 Đánh giá & ablation | | Chưa làm | | |

Trạng thái: Chưa làm · Spec draft · Spec accepted · Đang code · Xong · Cần sửa.

## 3. Dữ liệu

Chưa có. Điền khi C1 code xong: nguồn, đường dẫn, số dòng thực mỗi tệp; khoảng ngày train / val / test; số user-day và số user-day độc hại mỗi tập; quy tắc lọc user, cách gán nhãn.

## 4. Pipeline

Đã code tiền xử lý C1–C3 theo SPEC-001 và bản nâng cấp SPEC-003. Bản v2 chỉ đọc canonical, ghi `data/processed_v2`, giữ Behaviour100/Sequence24, thêm deviation/novelty/rarity/motif, fallback Personal→Role→Global và loader Sequence `[D-6,D]`. Smoke một user thật qua; chưa chạy full 64 bucket và chưa mở test.

## 5. Thành phần

- `src/itd/data/`: đọc/chuẩn hóa CERT, LDAP as-of và nhãn tùy chọn.
- `src/itd/features/count_features.py`: registry và công thức 100 đặc trưng.
- `src/itd/features/sequence_tokens.py`: 24 trường chuỗi và nén run 5 phút.
- `scripts/prepare_data.py`: CLI đầu-cuối; không ghi đè nếu thiếu `--force`.
- `scripts/rebuild_context_features.py`: CLI SPEC-003, checkpoint theo user/bucket, checksum cả config/registry/implementation.
- Bản v1.1 đọc Parquet bằng Polars streaming, nén run native, báo thời gian từng user/bucket/giai đoạn và tổng run; thiếu LDAP thì dừng thay vì tạo Role sai.
- `src/itd/features/{count_features_v2,sequence_tokens_v2,entity_history,tier_baselines,motifs}.py`: biểu diễn v2 tách biệt E0.

## 6. Tham số đã tinh chỉnh

| Tầng | Tham số | Giá trị | Khoảng tìm | Mục tiêu (val) | Trial | Run |
|---|---|---|---|---|---|---|

## 7. Thí nghiệm & kết quả

| Ngày | Run | Cấu hình | RQ | PR-AUC | Recall@1% | FPR | Ghi chú |
|---|---|---|---|---|---|---|---|
| 2026-11-25 | `spec003-behaviour-smoke-final` | 1 user · 2 epoch · train/val | smoke | — | — | — | loss val tốt nhất 0,7130; 30 score hữu hạn |
| 2026-11-25 | `spec003-sequence-smoke-final` | 1 user · context 7 ngày · max_len 128 · 2 epoch | smoke | — | — | — | loss val tốt nhất 2,2089; 30 score hữu hạn |

Lần mở test: 0.

## 8. Cách chạy

```bash
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python scripts\prepare_data.py --config configs/base.yaml
# tiếp tục sau khi tắt máy hoặc tiến trình bị dừng
.\.venv\Scripts\python scripts\prepare_data.py --config configs/base.yaml --resume
# chuẩn bị dữ liệu model và huấn luyện không giám sát; chưa tự chạy full
\.venv\Scripts\python scripts\prepare_model_data.py --config configs/base.yaml
\.venv\Scripts\python scripts\train.py --config configs/base.yaml --branch behaviour
\.venv\Scripts\python scripts\train.py --config configs/base.yaml --branch sequence
\.venv\Scripts\python scripts\score.py --behaviour runs/<beh-run>/behaviour_scores.parquet --sequence runs/<seq-run>/sequence_scores.parquet --output runs/<fusion-run>/scores.parquet
# evaluate test — chưa chạy; cần xác nhận riêng trước khi mở test
```

## 9. Open Questions

OQ-02 và OQ-03 hoãn tới sau khi code C1 (DL-009): không chặn SPEC C1, nhưng phải chốt trước lần train đầu tiên. Các D-xx còn lại hỏi khi spec chạm tới.

| # | Câu hỏi | A (đề xuất) | B | C | Chặn |
|---|---|---|---|---|---|

Câu đã trả lời → ghi Decision Log rồi xoá dòng ở đây (không đánh số lại).

## 10. Version History

| Version | Ngày | Thay đổi | Spec / DL |
|---|---|---|---|
| 0.1 | 2026-11-02 | Khởi tạo tài liệu; dựng khung thư mục project tại Framework-rework | DL-001 → DL-006 |
| 0.2 | 2026-11-02 | Chốt CERT r4.2 và môi trường Python 3.11 + CUDA; hoãn chia tập và xử lý ngày độc hại trong train tới sau khi code C1 | DL-007 → DL-009 |
| 0.3 | 2026-11-02 | Đẩy Google Doc bản 0.2 (thêm DL-005 → DL-009, tham số CERT r4.2, 4 thuật ngữ); người dùng yêu cầu đẩy trước khi code | — |
| 0.4 | 2026-11-02 | Đưa project + skill lên GitHub nhánh `master`, thay toàn bộ framework cũ | DL-010 |
| 0.5 | 2026-11-09 | Chốt thiết kế tiền xử lý hai nhánh và tạo SPEC-001 v0.1 để chờ duyệt | DL-011 → DL-013 |
| 0.6 | 2026-11-09 | Người dùng duyệt SPEC-001 v1.0 để bắt đầu triển khai | DL-014 |
| 0.7 | 2026-11-09 | Hoàn thành code SPEC-001; 4/4 test qua; full CERT chưa chạy | DL-015 |
| 0.8 | 2026-11-09 | Duyệt checkpoint theo user bucket và chế độ resume của SPEC-001 v1.1 | DL-016 |
| 0.9 | 2026-11-09 | Hoàn thành checkpoint/resume, process lock và ETA; 6/6 test qua | DL-017 |
| 1.0 | 2026-11-10 | Chốt thiết kế train không giám sát và tạo SPEC-002 v0.1 chờ duyệt | DL-018 → DL-021 |
| 1.1 | 2026-11-10 | Người dùng duyệt SPEC-002 v1.0 và cho phép bắt đầu code model | DL-022 |
| 1.2 | 2026-11-10 | Hoàn thành code hai Autoencoder, trainer, score fusion và 15 test; chưa chạy full training | DL-023 |
| 1.3 | 2026-11-10 | Sửa `--smoke` thành tập con tối đa 20 user × 30 ngày, không mở test | DL-024 |
| 1.4 | 2026-11-25 | Chốt phạm vi nâng cấp biểu diễn hành vi toàn diện; chờ chốt tham số để lập SPEC-003 | DL-025 |
| 1.5 | 2026-11-25 | Chốt chuẩn fallback, entity hashing và cửa sổ Sequence 7 ngày cho SPEC-003 | DL-026 → DL-028 |
| 1.6 | 2026-11-25 | Người dùng duyệt SPEC-003 v1.0 và cho phép bắt đầu triển khai | DL-029 |
| 1.7 | 2026-11-25 | Hoàn thành code SPEC-003, 20/20 test và smoke hai nhánh trên một user thật | DL-030 |
| 1.8 | 2026-11-26 | Tối ưu SPEC-003 bằng Polars streaming, thêm timing chi tiết, chữ ký checkpoint từng user và chặn thiếu LDAP | DL-031 |
| 1.9 | 2026-11-26 | Tối ưu nút thắt finalize, giữ lại 64 bucket đã xử lý và benchmark resume trên 4 bucket | DL-032 |
| 1.10 | 2026-11-26 | Sửa lỗi thiếu RAM khi finalize 12,5 triệu Sequence row bằng đọc–gắn–ghi theo bucket | DL-033 |
| 1.11 | 2026-11-29 | Xác nhận full preprocessing và bổ sung từ điển Word phục vụ bàn giao cho nhóm model | DL-034 |
| 1.12 | 2026-12-04 | Sửa tính đúng đắn tiền xử lý; 34 test qua; parser khớp 1.000 email raw; chưa dựng full processed_v3 | DL-035 |
| 1.13 | 2026-12-04 | Thêm đường vá theo cột SPEC-005, giữ nguyên giá trị ngoài phạm vi sửa; không nén lại Sequence | DL-036 |
| 1.14 | 2026-12-04 | Xác nhận bản vá đủ 330.452/12.523.202 dòng trong 715,39 giây; bàn giao code sửa lên Loi's-version | DL-037 |

## 11. Decision Log

### Bổ sung SPEC-009 — Behaviour105 và Sequence29

Người dùng đã duyệt thêm 5 đặc trưng cho mỗi nhánh. Script
`scripts/extend_processed_v4.py` đọc v4_fast và canonical theo bucket, chỉ tính
phần bổ sung. Công thức và mask được ghi trong SPEC-009; hướng dẫn chạy nằm
ở `docs/SPEC009-v4-extended-guide.md`.

Kiểm chứng: 5 test qua trong 2,04 giây. Smoke bucket 000 tạo 4.499 user-day,
156.881 Sequence row trong 94,77 giây; old_values_exact=true. Full chưa chạy;
chưa train hay mở nhãn đánh giá. Ước tính toàn bộ 1,5–3 giờ từ bucket smoke,
cần cập nhật từ ETA thật. Model cần loader/input 105/29 trước khi sử dụng.

| # | Liên quan | Quyết định | Lý do |
|---|---|---|---|
| DL-038 | SPEC-009 | **Thêm 5 Behaviour và 5 Sequence theo lịch sử cá nhân [D-30,D), alpha=1; giữ nguyên nền v4_fast** | Người dùng yêu cầu thêm các trường đã đề xuất và cân bằng hai nhánh. Chọn additive thay vì dựng lại raw hoặc thay cột cũ; không dùng answers để tính feature. |

Version History bổ sung: triển khai SPEC-009, smoke 105/29 qua; full và đánh giá
metric còn chờ thực thi. Tài liệu Google Doc chưa được cập nhật ở bước này.

Bản sửa 2026-12-04: xem SPEC-004 và `docs/SPEC004-rebuild-guide.md`.
Người dùng duyệt sửa các lỗi đã xác nhận; giữ processed_v2, tạo processed_v3.

Mỗi thay đổi về thiết kế, tham số, dữ liệu, code, hoặc phạm vi là một dòng. Lý do ghi kèm **phương án bị loại**. Đánh số tăng dần, không dùng lại số.

| # | Liên quan | Quyết định | Lý do | Ngày |
|---|---|---|---|---|
| DL-035 | SPEC-004 | **Sửa mask, f011/f012/f038, f090, parser attachment và mask revisit; thêm provenance checkpoint; ghi bản sửa vào processed_v3** | Người dùng duyệt “ok làm đi”. Giữ ngưỡng Personal/Role/Global, HTTP và hash; không áp mask 17 deviation theo thiếu Personal. Phương án loại: ghi đè processed_v2 hoặc đổi đồng thời phương pháp làm mất khả năng đối chiếu run của nhóm model | 2026-12-04 |
| DL-036 | SPEC-005 | **Vá cột trên processed_v2 và checkpoint base cũ, ghi riêng processed_v3_patch; giữ chính xác giá trị ngoài whitelist và mọi giá trị Sequence** | Người dùng muốn không tính lại đặc trưng không sửa. Chỉ đọc canonical logon/file và email sửa; dùng toàn lịch sử tổ chức cho baseline. Loại phương án dựng lại toàn bộ 100/24 hoặc trộn đầu ra với processed_v3 đang chạy. Mask mới bắt buộc được model tôn trọng | 2026-12-04 |
| DL-037 | Git · bàn giao | **Bàn giao code SPEC-004/005, test và hướng dẫn lên Loi's-version; dữ liệu và checkpoint chia sẻ ngoài Git** | Người dùng yêu cầu push code đã sửa. Manifest bản đủ: partial=false, 330.452 Behaviour/12.523.202 Sequence, 715,39 giây; untouched_values_exact và sequence_values_exact đều true. Loại phương án commit dữ liệu CERT/Parquet dung lượng lớn | 2026-12-04 |
| DL-001 | Phạm vi project | **Project chỉ gồm pipeline ML nghiên cứu bằng Python/PyTorch**: chuẩn bị dữ liệu, hai mô hình, chuẩn 3 tầng, ngưỡng thích ứng, đánh giá và ablation cho RQ1–RQ3 | Người dùng chốt 01/11/2026. **Phương án bị loại**: thêm demo FastAPI; làm full như bản cũ (ASP.NET + React) — không cần cho việc trả lời câu hỏi nghiên cứu | 2026-11-01 |
| DL-002 | Chọn tham số | **Chọn tham số bằng Optuna trên tập validation không dùng nhãn; nhãn chỉ dùng ở lần đánh giá cuối** | Người dùng chốt 01/11/2026. Dùng nhãn để chọn tham số làm kết quả đẹp giả, khó bảo vệ trong paper. **Phương án bị loại**: Optuna trên validation có nhãn; grid search nhỏ | 2026-11-01 |
| DL-003 | Tài liệu | **Google Doc "Luồng hoạt động" được cập nhật sau mỗi lần code xong, viết bằng ngôn ngữ BA** | Người dùng chốt 02/11/2026. Người đọc Doc không đọc code; chi tiết kỹ thuật nằm ở spec | 2026-11-02 |
| DL-004 | Tài liệu | **Doc được ghi bằng Apps Script gắn vào Doc; mỗi lần cập nhật ghi đè toàn bộ tab đầu tiên** | Người dùng chốt 02/11/2026. Ghi được mà không cần connector và không phụ thuộc tài khoản Drive đang kết nối. Hệ quả: comment trên Doc mất neo sau mỗi lần cập nhật, nên được đọc và báo lại trước khi ghi. **Phương án bị loại**: connector Google Docs (phải bật thêm); Docs API qua service account (phải tạo project Google Cloud) | 2026-11-02 |
| DL-005 | Nơi code | **Code project tại `D:\AI for BA\MW\Framework-rework`** thay cho `D:\Insider-Threat-Research` | Người dùng chốt 02/11/2026. Dùng chung `.env` (Apps Script) và Google Doc với project cũ | 2026-11-02 |
| DL-006 | Cấu trúc project | **Dựng khung thư mục theo chuẩn kỹ thuật §1 của skill, chưa có code**: `configs/`, `data/`, `src/itd/<data, features, models, scoring, training, evaluation, utils>`, `scripts/`, `tests/`, `specs/`, `docs/`, `runs/`, `reports/`. `configs/base.yaml` chỉ có khung khoá, mọi giá trị null; chưa tạo `pyproject.toml` | Người dùng yêu cầu 02/11/2026 "chỉ xây cấu trúc file, chưa code". Giá trị config và phụ thuộc thư viện là quyết định của spec / D-xx nên để trống. **Phương án bị loại**: tạo sẵn tệp `.py` rỗng cho từng module — tên tệp và chữ ký hàm phải chốt ở § 6 của spec | 2026-11-02 |
| DL-007 | D-01 · C1 | **Dùng CERT r4.2** | Người dùng chốt 02/11/2026 (trả lời OQ-01). Bản được dùng nhiều nhất trong paper, nhiều insider, dễ so sánh. **Phương án bị loại**: r5.2; r6.2 — mỗi kịch bản chỉ 1 insider, khó đo recall | 2026-11-02 |
| DL-008 | D-12 · môi trường | **venv Python 3.11 + PyTorch bản CUDA cho RTX 3050 Laptop 4GB** | Người dùng chốt 02/11/2026 (trả lời OQ-04). Hiện trạng đo 02/11/2026: máy chỉ có Python 3.14 và 3.12, chưa có 3.11; driver NVIDIA 566.07 hỗ trợ PyTorch CUDA 12.x. SPEC-001 phải có bước cài Python 3.11 và tạo venv; hỏi trước khi cài. **Phương án bị loại**: Python 3.12 + CUDA; chạy CPU — quá chậm cho train đủ dữ liệu | 2026-11-02 |
| DL-009 | D-02, D-03 · C1 | **Hoãn chọn tỉ lệ chia tập (OQ-02) và cách xử lý ngày độc hại trong train (OQ-03) tới sau khi code C1.** SPEC C1 phải làm cả 3 phương án của mỗi câu thành tuỳ chọn trong config, mặc định để trống; chốt trước lần train đầu tiên | Người dùng chốt 02/11/2026. Cần thấy khoảng ngày và phân bố dữ liệu thật trước khi chọn. Ràng buộc chống leakage (L5): khi chốt chỉ dựa trên khoảng ngày, số user-day, và vị trí ngày độc hại; không chọn theo kết quả mô hình | 2026-11-02 |
| DL-010 | Git · repo | **Đưa Framework-rework và skill `insider-threat-model-dev` lên `github.com/lethanhloi0603/ANOMALY-DETECTION` nhánh `master`**, thay toàn bộ framework cũ (backend FastAPI, migrations, CI) bằng một commit mới (9d62405), không force-push | Người dùng chốt 02/11/2026. Lịch sử cũ giữ nguyên, khôi phục được từ commit b3778f6; nhánh `main` vẫn ở bản cũ. Repo public: người dùng đồng ý công khai đề cương (`research-proposal.md`) và email chủ Google Doc. **Phương án bị loại**: bỏ đề cương khỏi repo; chuyển repo sang private trước khi đẩy | 2026-11-02 |
| DL-011 | OQ-04 · C2 | **Nhánh Behaviour dùng đúng 100 đặc trưng:** mỗi nguồn Logon/Device/File/HTTP/Email có 16, Cross-source 12, History 8 | Người dùng chốt phương án A ngày 09/11/2026. Giữ năm nguồn cân bằng, vẫn có ngữ cảnh và lịch sử. **Phương án bị loại**: 80 đặc trưng — mất tín hiệu; 120 — tăng dư thừa và làm Behaviour quá nặng | 2026-11-09 |
| DL-012 | OQ-05 · C2 | **OCEAN không nằm trong pipeline chính; chỉ tạo ablation Behaviour100 + OCEAN5** | Người dùng chốt phương án A ngày 09/11/2026. OCEAN là hồ sơ tĩnh và không có đối xứng ở Sequence. **Phương án bị loại**: đưa vào Behaviour chính; loại hoàn toàn | 2026-11-09 |
| DL-013 | OQ-06 · D-05 · C3 | **Nén chuỗi bằng cách gộp event liên tiếp cùng token, cùng PC, gap ≤5 phút; giữ `run_count` và `run_span`; chưa cắt `max_len` ở tiền xử lý** | Người dùng chốt phương án A ngày 09/11/2026. Giảm HTTP lấn át mà vẫn giữ cường độ/thời lượng. **Phương án bị loại**: cắt lấy đuôi ngày; chia nhiều cửa sổ lấy max | 2026-11-09 |
| DL-014 | SPEC-001 | **Duyệt SPEC-001 v1.0 và cho phép bắt đầu code tiền xử lý C1–C3** | Người dùng trả lời “ok” sau khi được trình bản spec READY ngày 09/11/2026 | 2026-11-09 |
| DL-015 | SPEC-001 · C1–C3 | **Triển khai tiền xử lý theo bucket user và Parquet nén Zstandard; chưa tự chạy full CERT** | Bucket giữ toàn bộ lịch sử của một user để tính quá khứ đúng nhưng giới hạn RAM. 4/4 test và smoke chuẩn hóa qua. **Phương án bị loại**: nạp toàn bộ log vào RAM; tự chạy full dữ liệu nhiều giờ khi người dùng chưa yêu cầu | 2026-11-09 |
| DL-016 | SPEC-001 v1.1 · vận hành | **Checkpoint và resume theo `user_bucket`; không checkpoint theo ngày hoặc bucket-tháng** | Người dùng duyệt phương án A ngày 09/11/2026. Toàn bộ lịch sử một user nằm cùng bucket nên tắt/mở máy không làm sai đặc trưng 7/30 ngày. Bucket đang dở được làm lại; bucket hoàn thành được giữ nguyên | 2026-11-09 |
| DL-017 | SPEC-001 v1.1 · code | **`--resume` bỏ qua canonical đã đủ năm nguồn, checkpoint sau mỗi bucket và dùng lock chống chạy trùng** | 6/6 test qua. Checkpoint chỉ được ghi sau khi đủ output nên mất điện không đánh dấu nhầm bucket dở. **Phương án bị loại**: tin vào sự tồn tại của một tệp đơn lẻ; cho nhiều pipeline chạy đồng thời | 2026-11-09 |
| DL-018 | D-02 · split | **Chia thời gian train/validation/test xấp xỉ 60/15/25 trên cùng trục ngày** | Người dùng chọn bộ khuyến nghị ngày 10/11/2026. Giữ thứ tự thời gian và dành test đủ dài. **Phương án bị loại**: 50/20/30; đánh giá online theo tuần | 2026-11-10 |
| DL-019 | D-03 · unsupervised | **Giữ nguyên các user-day độc hại nếu rơi vào train; nhãn không được dùng trong huấn luyện hoặc chọn tham số** | Khớp yêu cầu học không giám sát nghiêm ngặt. **Phương án bị loại**: dùng answers làm sạch train; loại toàn bộ insider | 2026-11-10 |
| DL-020 | D-04 · Sequence | **TCN–Transformer Autoencoder tái tạo token và thuộc tính sự kiện** | Khớp nguyên tắc hai nhánh tái tạo độc lập và tạo reconstruction error trực tiếp. **Phương án bị loại**: masked prediction; next-token prediction | 2026-11-10 |
| DL-021 | D-06 · fusion | **Cố định alpha=0.5 sau chuẩn hóa robust riêng từng nhánh; chỉ phân tích độ nhạy alpha** | Cân bằng hai nhánh mà không dùng nhãn. **Phương án bị loại**: cân phương sai trên validation; learned gating | 2026-11-10 |
| DL-022 | SPEC-002 | **Duyệt SPEC-002 v1.0 và bắt đầu triển khai hai model không giám sát** | Người dùng trả lời “sửa code đi” sau khi được trình SPEC-002 READY | 2026-11-10 |
| DL-023 | SPEC-002 · code | **Triển khai Behaviour AE, TCN–Transformer AE, split thời gian, parser nhãn r4.2, trainer checkpoint/resume và late fusion** | 15/15 test qua trên Python 3.11 + PyTorch 2.15 CPU; CLI help chạy được. Chưa chạy chuẩn bị model data hoặc full training để không tự mở test/tốn nhiều giờ. **Phương án bị loại**: tự chạy full ngay; để label đi vào trainer | 2026-11-10 |
| DL-024 | SPEC-002 v1.1 · smoke | **`--smoke` chỉ dùng tập con xác định tối đa 20 user × 30 ngày thuộc train/validation** | Người dùng yêu cầu chỉ chạy một phần nhỏ và duyệt bằng “ok”. 16/16 test qua; test mới xác nhận giới hạn, tính xác định và không có split test. Tránh smoke hai epoch nhưng vẫn tải/chấm điểm toàn bộ dữ liệu; không mở test. **Phương án bị loại**: chỉ giảm epoch trên toàn bộ dữ liệu | 2026-11-10 |
| DL-025 | OQ-07 · C2–C3 | **Nâng cấp toàn diện cả hai nhánh:** Behaviour vẫn 100 đặc trưng nhưng thay trường yếu bằng deviation/novelty/trend/motif; Sequence vẫn 24 trường nhưng thêm entity novelty/rarity và dùng ngữ cảnh 7 ngày | Người dùng chọn phương án B ngày 25/11/2026 để tăng khả năng phát hiện cân bằng KB1–KB3 mà không sửa raw log hoặc dùng `answers` khi tạo đặc trưng. **Phương án bị loại**: chỉ thay trường yếu với sequence một ngày; cộng thêm thành 115/29 trường làm mất cân bằng và tăng nguy cơ overfit | 2026-11-25 |
| DL-026 | OQ-08 · chuẩn hành vi | **Fallback cứng Personal → Role → Global:** Personal cần ≥20 ngày hoạt động trong lịch sử; Role cần ≥5 user và ≥100 user-day hợp lệ; thiếu thì dùng Global | Người dùng chọn A ngày 25/11/2026. Ngưỡng ưu tiên độ ổn định của median/IQR. **Phương án bị loại**: 10 ngày + 3 user/50 user-day dễ dao động; trộn đồng thời ba tầng trái thiết kế fallback đã chốt | 2026-11-25 |
| DL-027 | OQ-09 · entity | **Hostname, PC và recipient dùng SHA-256 hash vào 2.048 bucket, kết hợp novelty/rarity chỉ từ quá khứ** | Người dùng chọn A ngày 25/11/2026. Không giữ định danh thô trong model, không cần nhìn `answers`, deterministic giữa các lần chạy. **Phương án bị loại**: top-1.024 vocab làm nhiều entity thành UNK; taxonomy website ngoài làm tăng gánh chứng minh nguồn và nguy cơ thiên lệch KB2 | 2026-11-25 |
| DL-028 | OQ-10 · Sequence | **Mỗi user-day được chấm với ngữ cảnh 7 ngày lịch `[D-6,D]`, có token `DAY_START`/`DAY_END`; loader ghép động, không nhân bản Parquet** | Người dùng chọn A ngày 25/11/2026. Giữ đúng khoảng thời gian để thấy xu hướng dài ngày và vẫn kiểm soát dung lượng. **Phương án bị loại**: 7 ngày hoạt động làm méo khoảng trống thời gian; 3 ngày lịch quá ngắn cho KB2 | 2026-11-25 |
| DL-029 | SPEC-003 | **Duyệt SPEC-003 v1.0 và cho phép triển khai Behaviour100 v2, Sequence24 v2, fallback ba tầng và loader ngữ cảnh 7 ngày** | Người dùng trả lời rõ “Duyệt SPEC-003, code đi” ngày 25/11/2026. Việc chạy full 64 bucket và mở test vẫn cần yêu cầu riêng | 2026-11-25 |
| DL-030 | SPEC-003 · code | **Triển khai v2 song song, không ghi đè E0; hash bucket chuẩn hóa `[0,1]`; checkpoint khóa bằng checksum implementation; context chỉ đóng góp điểm ở target-day** | 20/20 test qua. Smoke một user thật tạo 346 user-day và 4.207 sequence row; model-data chọn max_len 128/context 7 ngày; Behaviour loss val 0,7130, Sequence loss val 2,2089, mỗi nhánh 30 score hữu hạn. Trong review đã sửa Global loại chính user, Q99 mass-email dùng quá khứ và PC role-rarity loại chính user. **Phương án bị loại**: dùng bucket integer thô gây boundary loss cực lớn; tái dùng checkpoint sau khi code đổi | 2026-11-25 |
| DL-031 | SPEC-003 v1.1 · hiệu năng | **Dùng Polars lazy/streaming cho đọc canonical và nén run; giữ nguyên công thức/output, thêm timing từng user/bucket/giai đoạn/tổng run và chữ ký checkpoint từng user** | Người dùng chọn phương án B ngày 26/11/2026 vì pipeline pandas tuần tự quá chậm. 4/4 test SPEC-003 qua trong 23,57 giây; loader Polars đọc bucket 000 gồm 528.856 event. Thiếu LDAP nay dừng sớm để tránh làm sai tầng Role. **Phương án bị loại**: chỉ tăng power mode; xử lý song song pandas 3–4 worker | 2026-11-26 |
| DL-032 | SPEC-003 v1.1 · finalize | **Chỉ tính Role/Global khi Personal không đủ; tính PC role-rarity trên bảng duy nhất `day–role–PC–user` rồi join về sequence; tách chữ ký user-stage khỏi finalize-stage** | Bản cũ vẫn quét Global cho mọi user-day và quét hàng triệu sequence event theo từng ngày, khiến finalize hơn 6 giờ chưa xong. Benchmark mới trên 4 bucket: 19.047 user-day, 698.708 sequence row; Behaviour 128,77 giây, Sequence 9,59 giây, tổng resume 205,36 giây. Checkpoint chữ ký `8d6b…` được giữ vì nội dung user-stage không đổi. **Phương án bị loại**: tiếp tục chờ bản O(N×ngày); buộc chạy lại 64 bucket chỉ vì mã finalize đổi | 2026-11-26 |
| DL-033 | SPEC-003 v1.1 · RAM | **Không copy toàn bộ 12,5 triệu Sequence row; quét cột khóa để tạo rarity mapping rồi đọc–gắn–ghi từng bucket** | Pandas thất bại khi xin mảng liên tục 1,77 GiB tại `sequence.copy()`. Benchmark sau sửa trên 4 bucket/698.708 row hoàn thành 203,48 giây; mapping 4,61 giây và ghi 5,59 giây; 20/20 test qua. **Phương án bị loại**: yêu cầu thêm RAM/swap; giữ toàn bộ Sequence trong một DataFrame | 2026-11-26 |
| DL-034 | SPEC-003 · bàn giao | **Đưa code tiền xử lý v2, model-data/model smoke và từ điển dữ liệu Word lên nhánh `Loi's-version`; không commit raw log, Parquet hay checkpoint** | Nhóm model cần một nguồn mô tả thống nhất cho 100 đặc trưng Behaviour, 24 trường Sequence, mask, cửa sổ lịch sử và công thức chống leakage. Full run đã tạo 330.452 user-day và 12.523.202 Sequence row trong 4.265,08 giây; dữ liệu lớn được chia sẻ ngoài Git. **Phương án bị loại**: đưa toàn bộ `processed_v2` lên Git làm phình repository và có nguy cơ phân phối lại dữ liệu CERT | 2026-11-29 |
