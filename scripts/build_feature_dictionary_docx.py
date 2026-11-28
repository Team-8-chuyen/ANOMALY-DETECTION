"""Build the SPEC-003 processed-data dictionary for the modelling team."""
from __future__ import annotations

from pathlib import Path
import sys

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from itd.features.count_features_v2 import (  # noqa: E402
    CROSS_V2, DEVICE_V2, EMAIL_V2, FEATURE_NAMES_V2, FILE_V2,
    HISTORY_V2, HTTP_V2, LOGON_V2,
)
from itd.features.sequence_tokens_v2 import SEQUENCE_FIELDS_V2  # noqa: E402


OUTPUT = ROOT / "docs" / "Dac_ta_du_lieu_tien_xu_ly_SPEC003.docx"

GROUPS = [
    ("Logon", LOGON_V2), ("Device", DEVICE_V2), ("File", FILE_V2),
    ("HTTP", HTTP_V2), ("Email", EMAIL_V2),
    ("Cross source", CROSS_V2), ("History", HISTORY_V2),
]

LABELS = {
    "logon_count": "Số sự kiện đăng nhập", "logoff_count": "Số sự kiện đăng xuất",
    "distinct_logon_pc_count": "Số PC đăng nhập khác nhau", "after_hour_logon_count": "Số đăng nhập ngoài giờ",
    "foreign_pc_logon_count": "Số đăng nhập trên PC không quen thuộc", "foreign_pc_logon_ratio": "Tỷ lệ đăng nhập trên PC lạ",
    "new_pc_logon_count_30d": "Số PC đăng nhập chưa xuất hiện trong 30 ngày trước",
    "first_logon_time_deviation_30d": "Độ lệch thời điểm đăng nhập đầu tiên",
    "last_logoff_time_deviation_30d": "Độ lệch thời điểm đăng xuất cuối cùng",
    "work_span_minutes": "Khoảng thời gian từ hoạt động đầu đến cuối trong ngày",
    "total_session_minutes": "Tổng thời lượng phiên đăng nhập",
    "connect_count": "Số lần kết nối thiết bị", "disconnect_count": "Số lần ngắt thiết bị",
    "device_session_count": "Số phiên thiết bị ghép nối hoàn chỉnh", "device_active_minutes_total": "Tổng phút thiết bị hoạt động",
    "device_distinct_pc_count": "Số PC có hoạt động thiết bị", "after_hour_connect_count": "Số kết nối thiết bị ngoài giờ",
    "foreign_pc_connect_count": "Số kết nối thiết bị trên PC lạ", "foreign_pc_connect_ratio": "Tỷ lệ kết nối thiết bị trên PC lạ",
    "new_device_pc_count_30d": "Số PC kết nối thiết bị mới trong 30 ngày",
    "file_during_device_session_count": "Số thao tác file trong phiên thiết bị",
    "file_during_device_session_ratio": "Tỷ lệ thao tác file nằm trong phiên thiết bị",
    "device_file_burst_count_5m": "Số cụm thao tác file trong phiên thiết bị, ngắt cụm khi gap lớn hơn 5 phút",
    "file_event_count": "Số sự kiện file", "distinct_filename_count": "Số tên file băm khác nhau",
    "distinct_extension_count": "Số phần mở rộng khác nhau", "extension_entropy": "Entropy phân bố phần mở rộng file",
    "repeated_filename_count": "Số lần tên file xuất hiện lặp", "after_hour_file_count": "Số thao tác file ngoài giờ",
    "foreign_pc_file_ratio": "Tỷ lệ thao tác file trên PC lạ", "file_burst_count_5m": "Số cụm thao tác file theo ngưỡng 5 phút",
    "rare_extension_count_30d": "Số thao tác có phần mở rộng xuất hiện tối đa một lần trong lịch sử 30 ngày",
    "new_extension_count_30d": "Số phần mở rộng chưa xuất hiện trong 30 ngày trước",
    "http_request_count": "Số HTTP request", "distinct_url_count": "Số URL băm khác nhau",
    "distinct_hostname_count": "Số hostname khác nhau", "distinct_path_count": "Số URL path băm khác nhau",
    "repeated_url_count": "Số request URL lặp", "repeated_hostname_count": "Số request hostname lặp",
    "new_hostname_count_7d": "Số hostname mới so với 7 ngày trước", "new_hostname_count_30d": "Số hostname mới so với 30 ngày trước",
    "new_hostname_ratio_30d": "Tỷ lệ request đến hostname mới", "rare_hostname_request_count_30d": "Số request đến hostname có tần suất quá khứ tối đa một",
    "rare_hostname_ratio_30d": "Tỷ lệ request đến hostname hiếm",
    "hostname_frequency_deviation_30d": "Độ tăng tần suất hostname so với mức trung bình 30 ngày",
    "hostname_revisit_streak_30d": "Chuỗi ngày liên tiếp dài nhất có truy cập lại hostname hiện tại",
    "email_sent_count": "Số email gửi", "recipient_total_count": "Tổng số người nhận To, Cc và Bcc",
    "unique_recipient_count": "Số người nhận duy nhất", "external_recipient_total": "Tổng người nhận ngoài tổ chức",
    "external_recipient_ratio": "Tỷ lệ người nhận ngoài tổ chức",
    "new_external_recipient_count_7d": "Số người nhận ngoài mới so với 7 ngày trước",
    "new_external_recipient_count_30d": "Số người nhận ngoài mới so với 30 ngày trước",
    "mass_email_count": "Số email có số người nhận vượt Q99 của baseline quá khứ",
    "foreign_pc_email_count": "Số email gửi từ PC lạ", "new_recipient_ratio_30d": "Tỷ lệ người nhận mới trong 30 ngày",
    "attachment_email_count": "Số email có tệp đính kèm", "total_event_count": "Tổng số event từ năm nguồn",
    "active_source_count": "Số nguồn có hoạt động trong ngày", "source_transition_count": "Số lần chuyển loại nguồn liên tiếp",
    "source_transition_entropy": "Entropy của phân bố chuyển nguồn", "inter_event_gap_p95_minutes": "Phân vị 95 của khoảng cách giữa event",
    "device_then_file_count_30m": "Số cặp Device trước File trong 30 phút",
    "file_then_http_count_30m": "Số cặp File trước HTTP trong 30 phút",
    "http_then_external_email_count_24h": "Số cặp HTTP trước email ngoài tổ chức trong 24 giờ",
    "foreign_logon_then_email_count_24h": "Số cặp đăng nhập PC lạ trước email trong 24 giờ",
    "device_file_http_motif_count_7d": "Cường độ motif Device rồi File rồi HTTP trong 7 ngày lịch",
    "foreign_pc_mass_email_motif_count": "Tương tác giữa email từ PC lạ và mass email",
    "multi_source_escalation_7d_30d": "Xu hướng tăng chung của Device, File, HTTP và Email",
    "active_days_last_7": "Số ngày hoạt động trong 7 ngày trước", "active_days_last_30": "Số ngày hoạt động trong 30 ngày trước",
    "total_events_mean_7d": "Trung bình total_event_count trong 7 ngày trước",
    "total_events_mean_30d": "Trung bình total_event_count trong 30 ngày trước",
    "total_events_std_30d": "Độ lệch chuẩn total_event_count trong 30 ngày trước",
    "short_long_activity_ratio": "Tỷ lệ cường độ hoạt động ngắn hạn và dài hạn",
    "days_since_last_active_day": "Số ngày từ ngày hoạt động gần nhất", "days_in_current_role": "Số ngày đã ở vai trò LDAP hiện tại",
}


def detail(name: str) -> tuple[str, str]:
    meaning = LABELS.get(name, name.replace("_", " "))
    if name.endswith("_deviation_30d"):
        raw = name.removesuffix("_deviation_30d")
        return meaning, f"log1p(max(0, (x - median(B)) / (Q75(B) - Q25(B) + 1))); x là {raw}; B chọn theo Personal → Role → Global trên [D-30,D)."
    if name.endswith("_trend_7d_30d"):
        return meaning, "ln((mean(x[D-7,D)) + 1) / (mean(x[D-30,D)) + 1)); không dùng ngày D."
    if name.endswith("_ratio") or "_ratio_" in name:
        numerator = name.replace("_ratio_30d", "").replace("_ratio", "")
        return meaning, f"Tử số liên quan {numerator} / tổng số sự kiện tương ứng; mẫu số bằng 0 thì trả 0."
    if name.endswith("_entropy"):
        return meaning, "H = -Σ pᵢ ln(pᵢ), với pᵢ là tỷ trọng từng giá trị/category trong user-day."
    if name == "short_long_activity_ratio":
        return meaning, "(total_events_mean_7d + 1) / (total_events_mean_30d + 1)."
    if name == "hostname_frequency_deviation_30d":
        return meaning, "Với mỗi hostname h: log1p(max(0, count_D(h) - mean_daily_[D-30,D)(h))); lấy trung bình có trọng số theo count_D(h)."
    if name == "device_file_http_motif_count_7d":
        return meaning, "min(Σ device_then_file_count_30m, Σ file_then_http_count_30m) trên [D-6,D]."
    if name == "foreign_pc_mass_email_motif_count":
        return meaning, "foreign_pc_email_count × mass_email_count."
    if name == "multi_source_escalation_7d_30d":
        return meaning, "Mean của bốn trend 7d/30d: Device, File, HTTP và Email."
    if name == "mass_email_count":
        return meaning, "Đếm email tại D có recipient_count > Q99(B); B chỉ lấy quá khứ và dùng fallback Personal → Role → Global."
    if name == "extension_entropy":
        return meaning, "-Σ p(ext) ln p(ext), tính trên các file event trong ngày."
    if name == "inter_event_gap_p95_minutes":
        return meaning, "Q95 của (timestampᵢ - timestampᵢ₋₁) theo phút sau khi sắp thời gian trong user-day."
    if name.startswith("active_days_last_"):
        window = "7" if name.endswith("_7") else "30"
        return meaning, f"Số user-day có hoạt động trong [D-{window},D)."
    if name.startswith("total_events_mean_"):
        window = "7" if "7d" in name else "30"
        return meaning, f"mean(total_event_count) trên [D-{window},D)."
    if name == "total_events_std_30d":
        return meaning, "Độ lệch chuẩn tổng thể (ddof=0) của total_event_count trên [D-30,D)."
    if name == "days_since_last_active_day":
        return meaning, "D - max(day_history) trong cửa sổ 30 ngày; thiếu lịch sử trả 0."
    if name == "days_in_current_role":
        return meaning, "Số ngày từ snapshot LDAP bắt đầu vai trò hiện tại đến D, dùng LDAP as-of D."
    if name.endswith("_count") or "_count_" in name:
        return meaning, "Đếm số sự kiện/đối tượng thỏa điều kiện trong user-day; cửa sổ lịch sử ghi ngay trong tên biến."
    if name.endswith("_minutes") or "_minutes_" in name:
        return meaning, "Khoảng thời gian theo phút từ các timestamp đã ghép/sắp thứ tự trong user-day."
    return meaning, "Tính trực tiếp từ event của user-day theo định nghĩa; giá trị thiếu được đưa về 0 và đi kèm mask."


SEQ = {
    "event_token": ("Loại event sau chuẩn hóa", "Categorical: LOGON, LOGOFF, DEVICE_CONNECT, DEVICE_DISCONNECT, FILE, HTTP, EMAIL và token biên ngày."),
    "time_sin": ("Thành phần sin của thời gian trong ngày", "sin(2π × minute_of_day / 1440)."),
    "time_cos": ("Thành phần cos của thời gian trong ngày", "cos(2π × minute_of_day / 1440)."),
    "gap_log1p": ("Khoảng cách với token trước", "log1p(max(0, gap_minutes)); token đầu ngày nhận 0."),
    "gap_bucket": ("Nhóm khoảng cách thời gian", "digitize(gap_minutes, [0,1,5,15,60,240], right=True)."),
    "calendar_context": ("Ngữ cảnh lịch", "Categorical từ canonical event, gồm trong giờ/ngoài giờ và ngữ cảnh lịch tương ứng."),
    "pc_context": ("Ngữ cảnh PC", "Categorical OWN, FOREIGN hoặc MISSING theo lịch sử PC quá khứ."),
    "pc_bucket_id": ("ID PC ẩn danh", "(SHA256('pc:' + normalized_pc) mod 2048 + 1) / 2048; thiếu nhận 0."),
    "pc_novelty_30d": ("Mức mới của PC", "Mean[frequency_[D-30,D)(pc) = 0]; với một PC là 0 hoặc 1."),
    "pc_role_rarity_30d": ("Độ hiếm PC trong cùng role", "1 / (1 + n), n là số user khác cùng role dùng PC trong [D-30,D)."),
    "run_count_log1p": ("Cường độ run nén", "log1p(số event trong run)."),
    "run_span_log1p": ("Thời lượng run nén", "log1p(max_timestamp - min_timestamp theo phút)."),
    "file_extension_bucket_id": ("Bucket phần mở rộng file", "SHA256 namespace extension, modulo 2048, chuẩn hóa /2048; chỉ áp dụng FILE."),
    "file_extension_novelty_30d": ("Phần mở rộng file mới", "1 nếu extension chưa xuất hiện trong [D-30,D), ngược lại 0; chỉ FILE."),
    "hostname_bucket_id": ("Bucket hostname", "SHA256 namespace host, modulo 2048, chuẩn hóa /2048; chỉ HTTP."),
    "hostname_novelty_30d": ("Hostname mới", "1 nếu hostname chưa xuất hiện trong [D-30,D), ngược lại 0; chỉ HTTP."),
    "hostname_frequency_log1p_30d": ("Tần suất hostname quá khứ", "log1p(số lần hostname xuất hiện trong [D-30,D)); chỉ HTTP."),
    "hostname_revisit_gap_log1p": ("Khoảng cách lần truy cập hostname gần nhất", "log1p(phút từ lần xuất hiện gần nhất trước D); chưa từng thấy nhận 0 và mask lịch sử false."),
    "recipient_set_bucket_id": ("Bucket tập người nhận", "Sort recipient hashes, nối chuỗi rồi SHA256 namespace recipient, modulo 2048, /2048; chỉ EMAIL."),
    "recipient_count_log1p": ("Số người nhận", "log1p(To + Cc + Bcc); chỉ EMAIL."),
    "external_recipient_ratio": ("Tỷ lệ người nhận ngoài", "external_count / recipient_count; mẫu số 0 trả 0."),
    "recipient_novelty_ratio_30d": ("Tỷ lệ người nhận mới", "Mean[frequency_[D-30,D)(recipient) = 0] trên tập recipient của email."),
    "recipient_rarity_mean_30d": ("Độ hiếm trung bình người nhận", "Mean[1/(1+past_frequency(recipient))] trên recipient của email."),
    "sender_context": ("Ngữ cảnh người gửi", "Categorical INTERNAL, EXTERNAL hoặc MISSING; chỉ EMAIL."),
}


def set_cell_shading(cell, fill: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd")) or OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    if shd.getparent() is None:
        tc_pr.append(shd)


def set_repeat_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def prevent_row_split(row):
    """Keep a data-dictionary row together when Word paginates a table."""
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:cantSplit")) is None:
        tr_pr.append(OxmlElement("w:cantSplit"))


def format_table(table, widths):
    table.autofit = False
    table.style = "Table Grid"
    for c, width in zip(table.rows[0].cells, widths):
        c.width = Inches(width)
    set_repeat_header(table.rows[0])
    for i, row in enumerate(table.rows):
        prevent_row_split(row)
        for j, cell in enumerate(row.cells):
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if i == 0:
                set_cell_shading(cell, "1F4E78")
            elif i % 2 == 0:
                set_cell_shading(cell, "EAF2F8")
            for p in cell.paragraphs:
                p.paragraph_format.space_after = Pt(1.5)
                p.paragraph_format.space_before = Pt(1.5)
                p.paragraph_format.line_spacing = 1.0
                if j == 0:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                for run in p.runs:
                    run.font.name = "Arial"
                    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Arial")
                    run.font.size = Pt(7.5 if i else 8)
                    if i == 0:
                        run.font.bold = True
                        run.font.color.rgb = RGBColor(255, 255, 255)


def add_table(doc, headers, rows, widths):
    table = doc.add_table(rows=1, cols=len(headers))
    for cell, text in zip(table.rows[0].cells, headers):
        cell.text = text
    for values in rows:
        cells = table.add_row().cells
        for cell, value in zip(cells, values):
            cell.text = str(value)
    format_table(table, widths)
    return table


def configure_styles(doc):
    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Arial"; normal.font.size = Pt(10)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.12
    for name, size in (("Title", 22), ("Subtitle", 11), ("Heading 1", 15), ("Heading 2", 12), ("Heading 3", 10.5)):
        style = styles[name]
        style.font.name = "Arial"; style.font.size = Pt(size); style.font.color.rgb = RGBColor(0, 0, 0)
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")
        if name.startswith("Heading"):
            style.font.bold = True
            style.paragraph_format.keep_with_next = True
            style.paragraph_format.space_before = Pt(10)
            style.paragraph_format.space_after = Pt(4)


def add_bullet(doc, text):
    doc.add_paragraph(text, style="List Bullet")


def build():
    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5); section.page_height = Inches(11)
    section.top_margin = Inches(.65); section.bottom_margin = Inches(.65)
    section.left_margin = Inches(.65); section.right_margin = Inches(.65)
    configure_styles(doc)

    title = doc.add_paragraph(style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.add_run("Đặc tả dữ liệu tiền xử lý SPEC 003")
    subtitle = doc.add_paragraph(style="Subtitle")
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle.add_run("Từ dữ liệu CERT r4.2 đến đầu vào Behaviour và Sequence cho mô hình")
    meta = doc.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    meta.add_run("Phiên bản 1.0  |  Ngày 29 tháng 11 năm 2026  |  Đối tượng đọc: nhóm xây dựng và đánh giá model").italic = True

    doc.add_heading("Mục đích và kết luận sử dụng", level=1)
    doc.add_paragraph(
        "Tài liệu này là data dictionary của bộ processed_v2. Nó giải thích chính xác mỗi cột được tạo từ log nào, "
        "cửa sổ thời gian nào và công thức nào. Đơn vị dự đoán là user-day. Nhánh Behaviour cung cấp một vector "
        "100 chiều kèm 100 mask; nhánh Sequence cung cấp chuỗi event 24 trường, sau đó loader ghép ngữ cảnh bảy "
        "ngày lịch. Dữ liệu answers không tham gia tạo đặc trưng và chỉ được phép dùng ở bước đánh giá."
    )

    doc.add_heading("Tóm tắt bộ dữ liệu hoàn chỉnh", level=1)
    add_table(doc, ["Hạng mục", "Giá trị", "Ghi chú"], [
        ("Đơn vị Behaviour", "user và day", "Một dòng cho mỗi người dùng có hoạt động trong ngày"),
        ("Số dòng Behaviour", "330.452", "Manifest full, partial=false"),
        ("Số đặc trưng Behaviour", "100 f-columns và 100 m-columns", "f001–f100; m001–m100"),
        ("Số dòng Sequence", "12.523.202", "Event/run sau nén"),
        ("Số trường Sequence", "24", "Kèm user, day, event_index và attribute_mask"),
        ("Cửa sổ lịch sử", "30 ngày", "[D-30,D), loại ngày hiện tại"),
        ("Ngữ cảnh model Sequence", "7 ngày lịch", "[D-6,D], score chỉ lấy token ngày D"),
        ("Đầu ra", "data/processed_v2", "user_day_features, user_day_sequences, manifests"),
    ], [1.55, 1.75, 3.75])

    doc.add_heading("Nguồn dữ liệu và khóa liên kết", level=1)
    add_bullet(doc, "Năm nguồn event: logon, device, file, HTTP và email từ canonical Parquet của CERT r4.2.")
    add_bullet(doc, "LDAP được gắn theo snapshot gần nhất không muộn hơn ngày D để xác định role và số ngày trong role.")
    add_bullet(doc, "Khóa Behaviour là (user, day). Khóa Sequence là (user, day, event_index).")
    add_bullet(doc, "Timestamp được sắp tăng dần trong từng user-day; event_id phá hòa khi timestamp bằng nhau.")
    add_bullet(doc, "Raw log, canonical event và answers không bị sửa; manifest xác nhận raw_or_canonical_modified=false.")

    doc.add_heading("Quy tắc chống leakage và baseline", level=1)
    doc.add_paragraph("Tại ngày D, mọi thống kê lịch sử chỉ dùng [D-30,D). Baseline B được chọn theo thứ tự:")
    add_table(doc, ["Tầng", "Điều kiện", "Pool dùng để tính"], [
        ("Personal", "Ít nhất 20 active user-day", "Lịch sử của chính user"),
        ("Role", "Personal thiếu; ít nhất 5 user khác và 100 user-day", "User cùng role LDAP, loại user đang chấm"),
        ("Global", "Role không đủ", "Toàn tổ chức, loại user đang chấm"),
    ], [1.25, 2.4, 3.4])
    doc.add_paragraph("Độ lệch robust dương dùng chung:")
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("deviation(x,B) = log1p(max(0, (x - median(B)) / (Q75(B) - Q25(B) + 1)))").bold = True
    doc.add_paragraph("Xu hướng ngắn hạn so với dài hạn:")
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("trend7/30 = ln((mean(x[D-7,D)) + 1) / (mean(x[D-30,D)) + 1))").bold = True

    doc.add_heading("Schema nhánh Behaviour", level=1)
    doc.add_paragraph(
        "File user_day_features/bucket-NNN.parquet gồm user, day, f001–f100 và m001–m100. "
        "mNNN=true khi giá trị fNNN hữu hạn. Dữ liệu số không hữu hạn được đưa về 0 trước khi ghi; model phải dùng mask "
        "để phân biệt giá trị 0 thật với trường không áp dụng. Bảng sau là ánh xạ chuẩn, không được tự sắp xếp lại cột."
    )
    index = {name: i for i, name in enumerate(FEATURE_NAMES_V2, 1)}
    for group_name, names in GROUPS:
        doc.add_heading(f"Nhóm {group_name}", level=2)
        rows = []
        for name in names:
            i = index[name]; meaning, formula = detail(name)
            rows.append((f"f{i:03d}\nm{i:03d}", name, meaning, formula))
        add_table(doc, ["Cột", "Tên logic", "Ý nghĩa", "Cách tính"], rows, [.65, 1.65, 2.05, 2.7])

    doc.add_heading("Schema nhánh Sequence", level=1)
    doc.add_paragraph(
        "Mỗi dòng biểu diễn một run event sau nén. Các event liên tiếp được gộp khi cùng user-day, event_token, PC "
        "và gap không quá 5 phút. run_count giữ số event gốc; run_span giữ thời lượng. Với entity không đồng nhất trong "
        "run, giá trị categorical được đặt MIXED trước khi hashing."
    )
    seq_rows = []
    for i, name in enumerate(SEQUENCE_FIELDS_V2, 1):
        meaning, formula = SEQ[name]
        applies = "Tất cả" if i <= 12 else ("FILE" if i <= 14 else "HTTP" if i <= 18 else "EMAIL")
        seq_rows.append((i, name, applies, meaning, formula))
    add_table(doc, ["STT", "Trường", "Áp dụng", "Ý nghĩa", "Cách tính"], seq_rows, [.4, 1.45, .6, 1.75, 2.85])

    doc.add_heading("Attribute mask và token biên ngày", level=2)
    add_bullet(doc, "attribute_mask là JSON array 24 boolean theo đúng thứ tự trường trong bảng trên.")
    add_bullet(doc, "12 trường chung được bật cho mọi event; nhóm FILE, HTTP hoặc EMAIL chỉ bật trường chuyên biệt tương ứng.")
    add_bullet(doc, "Nếu thiếu PC thì pc_bucket_id, pc_novelty_30d và pc_role_rarity_30d bị mask false.")
    add_bullet(doc, "DAY_START và DAY_END đánh dấu ranh giới ngày; thuộc tính không áp dụng nhận 0 hoặc MISSING và mask false.")

    doc.add_heading("Cách loader tạo mẫu bảy ngày", level=1)
    for text in [
        "Với target user-day D, loader lấy token trong [D-6,D] và chèn DAY_START, DAY_END cho từng ngày lịch.",
        "Token ngày D được chia thành các target chunk tối đa max_len; context gần nhất từ D-6 đến D-1 được prepend khi còn chỗ.",
        "Mỗi target token xuất hiện đúng một lần; context có thể được lặp giữa các chunk.",
        "Model học tái tạo trên token không padding, nhưng anomaly score user-day chỉ tổng hợp lỗi của target token ngày D.",
        "max_len được chọn train-only từ 64, 128 hoặc 256 theo p99 chiều dài train; smoke hiện chọn 128.",
    ]:
        add_bullet(doc, text)

    doc.add_heading("Chuẩn bị đầu vào cho model", level=1)
    add_table(doc, ["Nhánh", "Đầu vào", "Xử lý train-only", "Không được làm"], [
        ("Behaviour", "f001–f100 và m001–m100", "Fit scaler/median trên train; giữ thứ tự registry", "Fit scaler trên validation/test hoặc bỏ mask"),
        ("Sequence", "24 trường, attribute_mask và target_mask", "Fit vocabulary/scaler/max_len trên train", "Tính score từ context token hoặc đổi hashing"),
        ("Fusion", "Hai reconstruction error độc lập", "Robust-z từng nhánh rồi alpha=0,5", "Ghép raw feature trước model hoặc chọn alpha bằng test label"),
    ], [1.0, 1.9, 2.2, 2.0])

    doc.add_heading("Kiểm tra bắt buộc trước khi train", level=1)
    checks = [
        "manifest spec003_manifest.json có partial=false, feature_count=100 và sequence_fields=24.",
        "Tổng số dòng khớp 330.452 Behaviour và 12.523.202 Sequence.",
        "Không đọc .user_checkpoints làm đầu vào model; đây chỉ là dữ liệu resume.",
        "Chạy prepare_model_data.py với --processed-root data/processed_v2 để tạo artifact scaler, vocab, split và model_windows.",
        "Không dùng answers để fit, tune, chọn threshold hoặc tạo feature; answers chỉ dùng ở evaluation được phê duyệt.",
        "Ghi lại config, seed, checksum manifest và commit Git cho mỗi run để có thể tái lập.",
    ]
    for text in checks:
        add_bullet(doc, text)

    doc.add_heading("Tệp code là nguồn chuẩn", level=1)
    doc.add_paragraph(
        "Khi tài liệu và code khác nhau, dừng pipeline và đối chiếu SPEC-003 trước khi train. Registry và công thức được cài tại: "
        "src/itd/features/count_features_v2.py, sequence_tokens_v2.py, entity_history.py, tier_baselines.py và motifs.py. "
        "CLI tái tạo là scripts/rebuild_context_features.py; loader model nằm tại src/itd/training/loaders.py."
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()
