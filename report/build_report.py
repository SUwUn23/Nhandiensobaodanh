# -*- coding: utf-8 -*-
"""Dựng báo cáo DOCX tiếng Việt cho đồ án nhận diện số báo danh.

Chạy: python report/build_report.py
Đầu ra: report/BaoCao_NhanDienSoBaoDanh.docx
Số liệu được đọc trực tiếp từ outputs/eval_report.json, outputs/sample_sbd.json,
outputs/demo_page.json để báo cáo luôn khớp với lần đo thực tế.
"""

import json
import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
FIG = ROOT / "report" / "figures"
OUT = ROOT / "report" / "BaoCao_NhanDienSoBaoDanh.docx"

TNR = "Times New Roman"
CONSOLAS = "Consolas"

rep = json.loads((ROOT / "outputs" / "eval_report.json").read_text(encoding="utf-8"))
smp = json.loads((ROOT / "outputs" / "sample_sbd.json").read_text(encoding="utf-8"))
pg = json.loads((ROOT / "outputs" / "demo_page.json").read_text(encoding="utf-8"))
real = json.loads((ROOT / "outputs" / "eval_real_report.json").read_text(encoding="utf-8"))
real_hold = json.loads((ROOT / "outputs" / "eval_real_holdout_report.json").read_text(encoding="utf-8"))
real_hard = json.loads((ROOT / "outputs" / "eval_real_hard_report.json").read_text(encoding="utf-8"))
real_hard2 = json.loads((ROOT / "outputs" / "eval_real_hard2_report.json").read_text(encoding="utf-8"))
real_stress = json.loads((ROOT / "outputs" / "eval_real_stress_report.json").read_text(encoding="utf-8"))
bench = json.loads((ROOT / "outputs" / "benchmark_pages.json").read_text(encoding="utf-8"))
OV = rep["overall"]
MG = rep["score_margins"]
CATS = {c["category"]: c for c in rep["by_category"]}


def fnum(x, nd=2):
    """Định dạng số kiểu Việt Nam: dấu phẩy thập phân, dấu chấm phân nhóm."""
    s = f"{x:,.{nd}f}"
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


# ============================================================================
# Tiện ích thao tác DOCX
# ============================================================================

def set_run_font(run, name=TNR, size=None, bold=None, italic=None, color=None,
                 sub=False, sup=False):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color is not None:
        run.font.color.rgb = RGBColor(*color)
    if sub:
        run.font.subscript = True
    if sup:
        run.font.superscript = True
    return run


TOKEN_RE = re.compile(r"(\*\*|`|_\{|\^\{)")


def add_rich(par, text, size=None, font=TNR, italic=False, bold=False, color=None):
    """Thêm văn bản có markup đơn giản: **in đậm**, `mã`, _{chỉ số dưới}, ^{chỉ số trên}."""
    pos = 0
    cur_bold = bold
    cur_italic = italic
    while pos < len(text):
        m = TOKEN_RE.search(text, pos)
        if not m:
            set_run_font(par.add_run(text[pos:]), font, size, cur_bold, cur_italic, color)
            break
        if m.start() > pos:
            set_run_font(par.add_run(text[pos:m.start()]), font, size, cur_bold, cur_italic, color)
        tok = m.group(1)
        if tok == "**":
            cur_bold = not cur_bold
            pos = m.end()
        elif tok == "`":
            j = text.find("`", m.end())
            if j == -1:
                set_run_font(par.add_run(text[m.start():]), font, size, cur_bold, cur_italic, color)
                break
            set_run_font(par.add_run(text[m.end():j]), CONSOLAS, (size or 13) - 1.5,
                         cur_bold, cur_italic, (120, 30, 30))
            pos = j + 1
        else:  # _{ hoặc ^{
            j = text.find("}", m.end())
            if j == -1:
                set_run_font(par.add_run(text[m.start():]), font, size, cur_bold, cur_italic, color)
                break
            set_run_font(par.add_run(text[m.end():j]), font, size, cur_bold, cur_italic, color,
                         sub=(tok == "_{"), sup=(tok == "^{"))
            pos = j + 1


def add_field(par, instr, placeholder="", size=12, font=TNR):
    """Chèn field của Word (PAGE, TOC...)."""
    r1 = par.add_run()
    fld = OxmlElement("w:fldChar")
    fld.set(qn("w:fldCharType"), "begin")
    fld.set(qn("w:dirty"), "true")
    r1._r.append(fld)
    r2 = par.add_run()
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = f" {instr} "
    r2._r.append(it)
    r3 = par.add_run()
    fld = OxmlElement("w:fldChar")
    fld.set(qn("w:fldCharType"), "separate")
    r3._r.append(fld)
    if placeholder:
        set_run_font(par.add_run(placeholder), font, size, italic=True, color=(110, 110, 110))
    r5 = par.add_run()
    fld = OxmlElement("w:fldChar")
    fld.set(qn("w:fldCharType"), "end")
    r5._r.append(fld)


def shade_cell(cell, hex_fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def shade_par(par, hex_fill="F3F3F3"):
    pPr = par._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    pPr.append(shd)


# ============================================================================
# Khởi tạo tài liệu và các style
# ============================================================================

doc = Document()
sec = doc.sections[0]
sec.page_width = Cm(21.0)
sec.page_height = Cm(29.7)
sec.top_margin = Cm(2.2)
sec.bottom_margin = Cm(2.0)
sec.left_margin = Cm(2.8)
sec.right_margin = Cm(1.8)
sec.header_distance = Cm(1.0)
sec.footer_distance = Cm(1.0)


def style_font(style, name=TNR, size=13, bold=False, italic=False, color=(0, 0, 0)):
    style.font.name = name
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.italic = italic
    style.font.color.rgb = RGBColor(*color)
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), name)


# Normal
st = doc.styles["Normal"]
style_font(st, TNR, 12)
pf = st.paragraph_format
pf.line_spacing = 1.15
pf.space_after = Pt(2)
pf.space_before = Pt(0)
pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

# Heading 1..3 (dùng style tích hợp để TOC tự động thu thập)
for name, size, align, before, after, page_break in (
    ("Heading 1", 14.5, WD_ALIGN_PARAGRAPH.CENTER, 0, 8, True),
    ("Heading 2", 13, WD_ALIGN_PARAGRAPH.LEFT, 8, 3, False),
    ("Heading 3", 12.5, WD_ALIGN_PARAGRAPH.LEFT, 5, 2, False),
):
    s = doc.styles[name]
    style_font(s, TNR, size, bold=True, italic=(name == "Heading 3"))
    p = s.paragraph_format
    p.alignment = align
    p.space_before = Pt(before)
    p.space_after = Pt(after)
    p.line_spacing = 1.2
    p.keep_with_next = True
    p.page_break_before = page_break
    p.first_line_indent = Cm(0)

# Style chú thích hình/bảng
cap = doc.styles.add_style("Caption VN", 1)  # 1 = paragraph
cap.base_style = doc.styles["Normal"]
style_font(cap, TNR, 11.5, italic=True)
cap.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
cap.paragraph_format.space_before = Pt(3)
cap.paragraph_format.space_after = Pt(5)
cap.paragraph_format.line_spacing = 1.15
cap.paragraph_format.first_line_indent = Cm(0)

# Style mã nguồn
code_st = doc.styles.add_style("Code VN", 1)
code_st.base_style = doc.styles["Normal"]
style_font(code_st, CONSOLAS, 8.5)
code_st.paragraph_format.line_spacing = 1.0
code_st.paragraph_format.space_before = Pt(0)
code_st.paragraph_format.space_after = Pt(0)
code_st.paragraph_format.left_indent = Cm(0.3)
code_st.paragraph_format.first_line_indent = Cm(0)
code_st.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT

# ============================================================================
# Hàm dựng nội dung
# ============================================================================

def h1(text, page_break=True):
    p = doc.add_heading(level=1)
    p.paragraph_format.page_break_before = page_break
    add_rich(p, text, size=14.5, bold=True)
    return p


def h2(text):
    p = doc.add_heading(level=2)
    add_rich(p, text, size=13, bold=True)
    return p


def h3(text):
    p = doc.add_heading(level=3)
    add_rich(p, text, size=12.5, bold=True, italic=True)
    return p


def para(text, indent=True, align=WD_ALIGN_PARAGRAPH.JUSTIFY, size=12, space_after=3,
         italic=False, keep_next=False):
    p = doc.add_paragraph()
    p.paragraph_format.alignment = align
    p.paragraph_format.first_line_indent = Cm(1.0) if indent else Cm(0)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.keep_with_next = keep_next
    add_rich(p, text, size=size, italic=italic)
    return p


def bullet(text, size=12):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(1.0)
    p.paragraph_format.first_line_indent = Cm(-0.45)
    p.paragraph_format.space_after = Pt(1)
    p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    set_run_font(p.add_run("•\t"), TNR, size)
    add_rich(p, text, size=size)
    return p


def numbered(idx, text, size=12):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(1.0)
    p.paragraph_format.first_line_indent = Cm(-0.55)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    set_run_font(p.add_run(f"{idx}.\t"), TNR, size)
    add_rich(p, text, size=size)
    return p


def figure(path, caption, width_cm, size=12):
    p = doc.add_paragraph()
    p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(path), width=Cm(width_cm))
    c = doc.add_paragraph(style="Caption VN")
    add_rich(c, caption, size=size, italic=True)


def figure_pair(path1, cap1, path2, cap2, width_cm=7.0, size=11.5):
    """Hai hình đặt cạnh nhau (bảng 2 cột không viền) để tiết kiệm chiều cao trang."""
    t = doc.add_table(rows=2, cols=2)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for j, (path, caption) in enumerate(((path1, cap1), (path2, cap2))):
        cell = t.rows[0].cells[j]
        cell.width = Cm(width_cm + 0.8)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.keep_with_next = True
        p.add_run().add_picture(str(path), width=Cm(width_cm))
        c = t.rows[1].cells[j]
        c.width = Cm(width_cm + 0.8)
        cp = c.paragraphs[0]
        cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cp.paragraph_format.first_line_indent = Cm(0)
        cp.paragraph_format.space_after = Pt(6)
        cp.paragraph_format.line_spacing = 1.1
        add_rich(cp, caption, size=size, italic=True)
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(2)
    sp.paragraph_format.line_spacing = 1.0
    set_run_font(sp.add_run(""), TNR, 5)


def table(caption, headers, rows, widths, align=None, size=11, header_fill="DCE6F1"):
    """align: danh sách 'l'/'c' cho từng cột."""
    c = doc.add_paragraph(style="Caption VN")
    c.paragraph_format.keep_with_next = True
    c.paragraph_format.space_before = Pt(8)
    c.paragraph_format.space_after = Pt(3)
    add_rich(c, caption, size=12, italic=True)

    t = doc.add_table(rows=1 + len(rows), cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    align = align or ["l"] * len(headers)
    for j, htxt in enumerate(headers):
        cell = t.rows[0].cells[j]
        cell.width = Cm(widths[j])
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        shade_cell(cell, header_fill)
        p = cell.paragraphs[0]
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.line_spacing = 1.15
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.first_line_indent = Cm(0)
        add_rich(p, htxt, size=size, bold=True)
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            cell = t.rows[i + 1].cells[j]
            cell.width = Cm(widths[j])
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            p.paragraph_format.alignment = (WD_ALIGN_PARAGRAPH.CENTER if align[j] == "c"
                                            else WD_ALIGN_PARAGRAPH.LEFT)
            p.paragraph_format.line_spacing = 1.15
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.first_line_indent = Cm(0)
            add_rich(p, str(val), size=size)
    # Giữ các hàng của bảng không bị tách sang trang
    for ri, row in enumerate(t.rows):
        trPr = row._tr.get_or_add_trPr()
        cant = OxmlElement("w:cantSplit")
        trPr.append(cant)
        if ri < len(t.rows) - 1:
            for cell in row.cells:
                for pp in cell.paragraphs:
                    pp.paragraph_format.keep_with_next = True
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(2)
    sp.paragraph_format.line_spacing = 1.0
    set_run_font(sp.add_run(""), TNR, 6)
    return t


def equation(formula, number, size=12):
    """Công thức căn giữa kèm số hiệu căn phải bằng tab stop."""
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.25
    p.paragraph_format.tab_stops.add_tab_stop(Cm(7.6), WD_TAB_ALIGNMENT.CENTER)
    p.paragraph_format.tab_stops.add_tab_stop(Cm(15.8), WD_TAB_ALIGNMENT.RIGHT)
    set_run_font(p.add_run("\t"), TNR, size)
    add_rich(p, formula, size=size)
    set_run_font(p.add_run(f"\t({number})"), TNR, size)
    return p


def code_block(lines):
    """Khối mã nguồn có nền xám nhạt, giữ nguyên thụt lề."""
    for ln in lines:
        p = doc.add_paragraph(style="Code VN")
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        shade_par(p)
        r = p.add_run(ln if ln else " ")
        set_run_font(r, CONSOLAS, 8.5)
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(2)
    sp.paragraph_format.line_spacing = 1.0
    set_run_font(sp.add_run(""), TNR, 5)


# ============================================================================
# TRANG BÌA
# ============================================================================

def cover():
    def center_line(text, size, bold=False, italic=False, before=0, after=0, caps=False):
        p = doc.add_paragraph()
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.line_spacing = 1.2
        p.paragraph_format.space_before = Pt(before)
        p.paragraph_format.space_after = Pt(after)
        r = p.add_run(text.upper() if caps else text)
        set_run_font(r, TNR, size, bold=bold, italic=italic)
        return p

    center_line("TRƯỜNG ĐẠI HỌC ………………………………", 14, bold=True, before=18, after=2)
    center_line("KHOA …………………………………………", 14, bold=True, after=10)
    center_line("─────────────────  ❖  ─────────────────", 12, after=40)

    center_line("BÁO CÁO ĐỒ ÁN", 16, bold=True, after=14)
    center_line("ĐỀ TÀI:", 14, bold=True, after=8)
    center_line("XÂY DỰNG MODULE NHẬN DIỆN SỐ BÁO DANH", 17, bold=True, after=2)
    center_line("TRONG PHIẾU TRẢ LỜI TRẮC NGHIỆM", 17, bold=True, after=2)
    center_line("TRONG TRƯỜNG HỢP ĐÃ TÁCH ĐƯỢC", 17, bold=True, after=2)
    center_line("VÙNG TÔ SỐ BÁO DANH", 17, bold=True, after=26)

    center_line("Môn học: ……………………………………", 13.5, after=6)
    center_line("Sinh viên thực hiện: ……………………………………", 13.5, after=6)
    center_line("Lớp: ……………………………………", 13.5, after=6)
    center_line("Giảng viên hướng dẫn: ……………………………………", 13.5, after=6)

    center_line("", 13, after=60)
    center_line("Năm 2026", 14, bold=True, after=0)


cover()

# Header + footer (trang bìa không hiển thị)
sec.different_first_page_header_footer = True
hdr = sec.header.paragraphs[0]
hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
set_run_font(hdr.add_run("Báo cáo đồ án – Nhận diện số báo danh trên phiếu trả lời trắc nghiệm"),
             TNR, 9.5, italic=True, color=(110, 110, 110))
pPr = hdr._p.get_or_add_pPr()
pbdr = OxmlElement("w:pBdr")
bottom = OxmlElement("w:bottom")
bottom.set(qn("w:val"), "single")
bottom.set(qn("w:sz"), "4")
bottom.set(qn("w:space"), "2")
bottom.set(qn("w:color"), "999999")
pbdr.append(bottom)
pPr.append(pbdr)

ftr = sec.footer.paragraphs[0]
ftr.alignment = WD_ALIGN_PARAGRAPH.CENTER
set_run_font(ftr.add_run("Trang "), TNR, 11)
add_field(ftr, "PAGE", "1", size=11)

# ============================================================================
# MỤC LỤC
# ============================================================================

p = doc.add_paragraph()
p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.space_before = Pt(0)
p.paragraph_format.space_after = Pt(10)
p.paragraph_format.page_break_before = True
p.paragraph_format.first_line_indent = Cm(0)
set_run_font(p.add_run("MỤC LỤC"), TNR, 16, bold=True)

toc_p = doc.add_paragraph()
toc_p.paragraph_format.first_line_indent = Cm(0)
toc_p.paragraph_format.line_spacing = 1.3
add_field(toc_p, 'TOC \\o "1-2" \\h \\z \\u',
          "Mục lục tự động của Word: bấm chuột phải vào đây → Update Field (hoặc Ctrl+A rồi F9) để cập nhật số trang.",
          size=11.5)

# Bật tự động cập nhật field khi mở tài liệu trong Word
settings = doc.settings.element
uf = OxmlElement("w:updateFields")
uf.set(qn("w:val"), "true")
settings.append(uf)

# Danh mục từ viết tắt (sang trang mới)
p = doc.add_paragraph()
p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.paragraph_format.page_break_before = False
p.paragraph_format.space_before = Pt(14)
p.paragraph_format.space_after = Pt(8)
p.paragraph_format.first_line_indent = Cm(0)
p.paragraph_format.keep_with_next = True
set_run_font(p.add_run("DANH MỤC TỪ VIẾT TẮT"), TNR, 14, bold=True)

table("Bảng 0.1. Các từ viết tắt dùng trong báo cáo",
      ["Từ viết tắt", "Nguyên nghĩa / Diễn giải"],
      [["SBD", "Số báo danh – dãy chữ số định danh thí sinh trên phiếu trả lời trắc nghiệm"],
       ["OMR", "Optical Mark Recognition – nhận dạng dấu tô quang học"],
       ["A4", "Khổ giấy tiêu chuẩn 210 mm × 297 mm (trong thư viện OpenCV: 1240 × 1754 điểm ảnh)"],
       ["ROI", "Region of Interest – vùng quan tâm trên ảnh"],
       ["CC", "Connected Components – thành phần liên thông"],
       ["NMS", "Non-Maximum Suppression – khử trùng theo nguyên tắc giữ cực đại"],
       ["CV", "Coefficient of Variation – hệ số biến thiên (độ lệch chuẩn / trung bình)"],
       ["Otsu", "Phương pháp chọn ngưỡng nhị phân tự động của Nobuyuki Otsu (1979)"]],
      [3.2, 12.6], align=["c", "l"], size=11)

# ============================================================================
# MỞ ĐẦU
# ============================================================================

h1("MỞ ĐẦU", page_break=False)
para("Trong các kỳ thi trắc nghiệm quy mô lớn, phiếu trả lời của thí sinh được thu nhận và "
     "chấm bằng máy (OMR). Bên cạnh phần trả lời các câu hỏi, mỗi phiếu còn có một vùng "
     "quan trọng: vùng ghi **số báo danh (SBD)** – dãy chữ số được thí sinh tô vào các bong "
     "bóng theo từng cột. Việc nhận diện đúng vùng này là điều kiện tiên quyết để ghép phiếu "
     "với đúng thí sinh; chỉ cần nhầm một chữ số là toàn bộ kết quả bài thi bị gán sai người.")
para("Đề tài đặt ra bài toán ở mức độ vừa sức với một đồ án môn học xử lý ảnh: xây dựng một "
     "**module phần mềm** bằng Python và thư viện OpenCV, nhận đầu vào là ảnh vùng số báo danh "
     "(trường hợp đã tách được vùng tô SBD) và trả ra chuỗi số báo danh. Module phải đáp ứng ba "
     "yêu cầu của đề: (a) xác định vị trí các vùng được đánh dấu (tọa độ); (b) xuất chuỗi số báo "
     "danh dạng ký tự; (c) tự động cắt vùng số báo danh từ ảnh chụp toàn bộ tờ giấy thi.")
para("Báo cáo gồm năm chương: **Chương 1** – cơ sở lý thuyết xử lý ảnh và OpenCV; **Chương 2** – phân "
     "tích ảnh mẫu và thiết kế giải thuật cho ba yêu cầu; **Chương 3** – cài đặt module; **Chương 4** – "
     "bộ dữ liệu kiểm thử và kết quả đo; **Chương 5** – kết luận và hướng phát triển.")

# ============================================================================
# CHƯƠNG 1
# ============================================================================

h1("CHƯƠNG 1. CƠ SỞ LÝ THUYẾT")

h2("1.1. Ảnh số và biểu diễn ảnh")
para("Ảnh số là một ma trận điểm ảnh (pixel). Ảnh màu thông thường được lưu theo ba kênh màu "
     "(trong OpenCV là thứ tự BGR: xanh lam, xanh lục, đỏ); mỗi pixel có ba giá trị nguyên trong "
     "khoảng 0–255. Ảnh xám chỉ có một kênh, mỗi pixel là một mức sáng. Từ ảnh màu, ảnh xám được "
     "tính theo công thức chuyển đổi chuẩn (ITU-R BT.601), là công thức mà hàm "
     "`cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)` của OpenCV cài đặt:")
equation("Y = 0,299·R + 0,587·G + 0,114·B", "1.1")
para("Trong đồ án, ảnh đầu vào được đọc qua `cv2.imdecode` (kèm `np.fromfile` để đọc được đường "
     "dẫn có ký tự tiếng Việt trên Windows), sau đó chuyển về ảnh xám một kênh để phần lớn các "
     "phép toán chỉ phải xử lý một ma trận thay vì ba. Việc chuyển sang ảnh xám là hợp lý vì thông "
     "tin cần khai thác – độ tối của nét in so với nền giấy – không phụ thuộc màu sắc.")

h2("1.2. Lọc nhiễu ảnh")
para("Ảnh chụp hoặc quét thường chứa nhiễu (nhiễu cảm biến, nhiễu nén JPEG). Bộ lọc Gauss làm mịn "
     "ảnh bằng cách thay mỗi pixel bằng trung bình có trọng số của lân cận, với trọng số giảm theo "
     "khoảng cách theo hàm Gauss hai chiều:")
equation("G(x, y) = (1 / (2πσ^{2})) · exp( −(x^{2} + y^{2}) / (2σ^{2}) )", "1.2")
para("Bộ lọc trung vị thay mỗi pixel bằng giá trị trung vị của cửa sổ lân cận; khác với lọc trung "
     "bình, nó loại bỏ được các điểm nhiễu cực trị (muối tiêu) mà vẫn giữ tương đối sắc cạnh. "
     "Trong module, lọc Gauss (σ nhỏ) được dùng để làm liền nét các đường kẻ mảnh trước khi lọc "
     "hình thái, còn lọc trung vị cửa sổ lớn được dùng cho một mục đích khác: ước lượng nền giấy "
     "(mục 1.3).")

h2("1.3. Chuẩn hóa ánh sáng")
para("Cùng một tờ giấy trắng nhưng chỗ sáng, chỗ tối do bóng đổ hoặc gradient đèn. Mô hình đơn "
     "giản là ảnh quan sát bằng tích của thành phần phản xạ (thông tin giấy mực) và thành phần "
     "chiếu sáng:")
equation("I(x, y) = R(x, y) · L(x, y)   ⇒   Î(x, y) = I(x, y) / B(x, y)", "1.3")
para("trong đó B(x, y) là ước lượng của thành phần chiếu sáng (mức sáng của nền giấy tại từng vị "
     "trí), còn Î(x, y) là ảnh chuẩn hóa: trên nền giấy Î ≈ 1, còn nét in và ô tô có Î < 1. "
     "Điểm mấu chốt là cách ước lượng B. Đồ án dùng **bộ lọc trung vị cửa sổ lớn** (kích thước "
     "khoảng 16% cạnh ngắn của ảnh, luôn lớn hơn nhiều so với bong bóng và nét chữ). Vì nền giấy "
     "chiếm đa số pixel trong cửa sổ, giá trị trung vị xấp xỉ mức sáng giấy tại vùng đó; sau đó "
     "làm trơn nhẹ bằng lọc Gauss. Cách làm này đã thay thế phép đóng hình thái dùng ở bản thử "
     "nghiệm đầu tiên: phép đóng bị thiên lệch lên phía vùng sáng nhất trong cửa sổ, khiến phần "
     "giấy bên trong bảng (vốn tối hơn nền xung quanh) vẫn còn độ lệch nền khoảng 0,03–0,04 và "
     "gây nhiễu cho bước tìm đường kẻ.")

h2("1.4. Nhị phân hóa ảnh và ngưỡng Otsu")
para("Nhị phân hóa biến ảnh xám thành ảnh hai mức: pixel tối hơn ngưỡng t được gán 1 (thuộc đối "
     "tượng), còn lại gán 0. Chọn ngưỡng bằng tay dễ sai khi ảnh thay đổi độ sáng. Phương pháp Otsu "
     "tự động chọn ngưỡng t sao cho hai lớp tối/sáng tách nhau tốt nhất, tức tối đa hóa phương sai "
     "giữa hai lớp:")
equation("σ_{B}^{2}(t) = ω_{0}(t)·ω_{1}(t)·[ μ_{0}(t) − μ_{1}(t) ]^{2}", "1.4")
para("với ω_{0}, ω_{1} là tỉ lệ pixel thuộc hai lớp và μ_{0}, μ_{1} là giá trị trung bình của "
     "chúng khi cắt tại t. Trong đồ án, Otsu được dùng ở **phần (b)**: thay vì nhị phân hóa ảnh, "
     "mỗi ô của lưới được quy về một điểm số độ tối trong khoảng 0–1, rồi ngưỡng Otsu được tính "
     "trên 60 điểm số đó (mục 2.4). Cách dùng này bền hơn nhị phân hóa từng pixel vì nó tận dụng "
     "thông tin của cả lưới và tự thích nghi với từng ảnh.")

h2("1.5. Phép toán hình thái học")
para("Hình thái học (morphology) thao tác trên ảnh nhị phân hoặc ảnh mức xám bằng một phần tử cấu "
     "trúc B. Hai phép cơ sở là co (erosion) và giãn (dilation); từ đó định nghĩa phép mở (opening) "
     "và phép đóng (closing):")
equation("A ⊖ B = { z | B_{z} ⊆ A },   A ⊕ B = { z | B̂_{z} ∩ A ≠ ∅ },   A ∘ B = (A ⊖ B) ⊕ B", "1.5")
para("Phép mở (co rồi giãn) loại bỏ các đối tượng nhỏ hơn phần tử cấu trúc. Nếu chọn phần tử cấu "
     "trúc là một đoạn thẳng nằm ngang dài L pixel, phép mở chỉ giữ lại các cấu trúc **kéo dài "
     "theo chiều ngang ít nhất L pixel** – đó chính là các đường kẻ ngang của bảng; còn bong bóng "
     "tròn, chữ số in và ô tô (kích thước nhỏ hơn nhiều) bị xóa. Tương tự với đoạn thẳng đứng dài "
     "L để lọc đường kẻ dọc. Đây là ý tưởng trung tâm của bước lọc đường kẻ trong mục 2.3.3.")

h2("1.6. Hình chiếu và khử nền top-hat một chiều")
para("Với ảnh độ tối c(x, y) = paper − Î(x, y) (0 trên nền giấy, dương ở nét in), hình chiếu dọc "
     "và ngang là trung bình độ tối theo từng cột và từng hàng:")
equation("V(x) = (1/H) · Σ_{y} c(x, y),      H(y) = (1/W) · Σ_{x} c(x, y)", "1.6")
para("Mạng đường kẻ tạo trên V(x) và H(y) những đỉnh nhọn tuần hoàn: 7 đỉnh ứng với 7 đường dọc "
     "(6 cột) và 11 đỉnh ứng với 11 đường ngang (10 hàng). Tuy nhiên đường kẻ rất mảnh nên đỉnh "
     "chỉ nhô lên khoảng 0,04–0,06 đơn vị so với nền, trong khi nền còn trôi nhẹ theo vị trí. "
     "Phép top-hat một chiều loại bỏ nền trôi này bằng cách trừ đi bao dưới hình thái của tín hiệu "
     "với cửa sổ trượt rộng W (xấp xỉ nửa chu kỳ lưới):")
equation("p′(t) = p(t) − (p ∘ b_{W})(t),   với  b_{W} là đoạn thẳng dài W pixel", "1.7")
para("Sau top-hat, nền gần như bằng 0 và chỉ còn các đỉnh đường kẻ, thuận lợi cho bước khớp lược đồ.")

h2("1.7. Contour, thành phần liên thông và mô men ảnh")
para("`cv2.findContours` trích đường bao các đối tượng trong ảnh nhị phân. Với một đối tượng, "
     "diện tích A (contourArea) và chu vi P (arcLength) cho phép tính độ tròn:")
equation("circ = 4πA / P^{2}   (circ = 1 với đường tròn lý tưởng)", "1.8")
para("Tọa độ trọng tâm của contour được tính từ mô men ảnh bậc 1: x_{c} = m_{10}/m_{00}, "
     "y_{c} = m_{01}/m_{00} (hàm `cv2.moments`). `cv2.connectedComponentsWithStats` gom các pixel "
     "liền kề thành từng thành phần liên thông và trả về khung bao (bounding box), diện tích – "
     "được dùng ở phần (c) để tìm khung bảng ứng viên. Các khái niệm này phục vụ phương pháp dự "
     "phòng (contour bong bóng) và bước dò bảng trên ảnh toàn trang.")

h2("1.8. Biến đổi hình học")
para("Ảnh chụp có thể bị nghiêng. Phép quay ảnh quanh tâm (c_x, c_y) một góc α được biểu diễn "
     "bằng ma trận affine:")
equation("[x′; y′] = [[cos α, sin α], [−sin α, cos α]] · [x − c_{x}; y − c_{y}] + [c_{x}; c_{y}]", "1.9")
para("OpenCV cài đặt sẵn qua `cv2.getRotationMatrix2D((cx, cy), angle, 1.0)` và áp dụng bằng "
     "`cv2.warpAffine`. Ma trận nghịch đảo (`cv2.invertAffineTransform`) cho phép ánh xạ ngược tọa "
     "độ các ô từ ảnh đã hiệu chỉnh về ảnh gốc – nhờ vậy module luôn trả tọa độ theo hệ tọa độ ảnh "
     "đầu vào mà người dùng cung cấp.")

h2("1.9. Thư viện OpenCV và Python")
para("OpenCV là thư viện mã nguồn mở phổ biến cho xử lý ảnh với giao diện Python đầy đủ; NumPy là "
     "nền tảng tính toán mảng bên dưới. Bảng 1.1 liệt kê các hàm OpenCV mà module sử dụng.")
table("Bảng 1.1. Các hàm OpenCV được sử dụng trong module",
      ["Hàm / API", "Vai trò trong module"],
      [["`cv2.cvtColor`", "Chuyển ảnh màu sang ảnh xám, chuyển đổi không gian màu khi cần"],
       ["`cv2.medianBlur`, `cv2.GaussianBlur`", "Ước lượng nền giấy (cửa sổ lớn); làm trơn nhẹ trước khi lọc đường kẻ"],
       ["`cv2.morphologyEx` (MORPH_OPEN)", "Mở hình thái với phần tử cấu trúc ngang/dọc dài để giữ đường kẻ, loại bong bóng và chữ"],
       ["`cv2.findContours` (RETR_CCOMP)", "Trích contour bong bóng ở phương pháp dự phòng, bỏ qua contour là lỗ"],
       ["`cv2.connectedComponentsWithStats`", "Gom thành phần liên thông trên bản đồ đường kẻ để tìm khung bảng ở ảnh toàn trang"],
       ["`cv2.getRotationMatrix2D`, `cv2.warpAffine`", "Tạo ma trận quay quanh tâm và hiệu chỉnh nghiêng ảnh"],
       ["`cv2.invertAffineTransform`", "Ánh xạ ngược tọa độ ô từ ảnh đã hiệu chỉnh về ảnh gốc"],
       ["`cv2.moments`, `cv2.contourArea`, `cv2.arcLength`", "Tính trọng tâm, diện tích, chu vi và độ tròn của contour"]],
      [5.6, 10.2], align=["l", "l"], size=10.5)
para("Các thư viện phụ trợ: **NumPy** (tính toán mảng, nội suy tuyến tính `np.interp`, cắt ngưỡng), "
     "**Pillow** (vẽ hình minh họa và ghép bảng ảnh cho báo cáo). Module không dùng học máy hay "
     "mạng nơ-ron: toàn bộ giải thuật là xử lý ảnh cổ điển, có thể giải thích từng bước.")

# ============================================================================
# CHƯƠNG 2
# ============================================================================

h1("CHƯƠNG 2. PHÂN TÍCH BÀI TOÁN VÀ THIẾT KẾ GIẢI THUẬT")

h2("2.1. Phát biểu bài toán và phân tích ảnh mẫu")
para("**Đầu vào:** ảnh chụp vùng số báo danh của phiếu trả lời trắc nghiệm (đã tách khỏi tờ phiếu) "
     "hoặc ảnh chụp toàn bộ tờ phiếu khổ A4 dọc. **Đầu ra:** chuỗi số báo danh 6 ký tự (giữ số 0 "
     "đứng đầu), tọa độ khung bao của 6 ô được tô trên ảnh gốc, điểm số từng ô và danh sách cảnh "
     "báo nếu có bất thường.")
para("Hình 2.1 là ảnh mẫu của đề. Quan sát trực tiếp và đo trên ảnh cho thấy các đặc điểm sau:")
bullet("Lưới gồm **6 cột × 10 hàng**; mỗi hàng là một chữ số từ 0 (hàng trên cùng) đến 9 (hàng "
       "dưới cùng), các bong bóng trong cùng hàng in sẵn chính chữ số của hàng đó. Số báo danh đọc "
       "theo cột từ trái sang phải, cột trái là hàng cao nhất.")
bullet("Mỗi cột có đúng một ô được tô. Trên ảnh mẫu: hàng 0 cột 1–3, hàng 1 cột 5, hàng 3 cột 4, "
       "hàng 9 cột 6 ⇒ số báo danh **000319**.")
bullet("Ảnh mẫu có kích thước nhỏ (117 × 272 điểm ảnh khi cắt sát lưới kèm lề; bong bóng đường kính "
       "chỉ khoảng 10–11 điểm ảnh, chữ số in bên trong chỉ 4–5 điểm ảnh). Ở độ phân giải này, việc "
       "đọc chữ số in bằng OCR là không đáng tin cậy; thông tin về chữ số phải lấy từ **thứ tự hàng** "
       "của ô được tô, không cần đọc chữ in.")
bullet("Ô được tô là một khối xám đậm phủ kín bong bóng (giá trị xám trung bình khoảng 150–190 so "
       "với nền giấy khoảng 235–250); ô trống chỉ có nét chữ mảnh nên phần lớn diện tích bên trong "
       "vẫn sáng. Do đó phân biệt tô/không tô bằng **độ tối trung bình trong lòng bong bóng**.")
bullet("Lưới được kẻ bằng các đường mảnh màu hồng nhạt; bong bóng là các vòng tròn mảnh nằm gọn "
       "trong từng ô, không chạm đường kẻ.")
para("Bảng 2.1 tóm tắt các thông số hình học mà module đo được trên ảnh mẫu sau khi xử lý (tọa độ "
     "quy về ảnh gốc 117 × 272).")
g = smp["grid"]
table("Bảng 2.1. Thông số hình học đo được trên ảnh mẫu",
      ["Thông số", "Giá trị", "Ghi chú"],
      [["Kích thước ảnh vùng SBD", f"{smp['image_size'][0]} × {smp['image_size'][1]} px", "Ảnh cắt sát lưới kèm lề ~6 px"],
       ["Số cột × số hàng", f"{g['cols']} × {g['rows']}", "Cấu hình được (mặc định 6 × 10)"],
       ["Khoảng cách cột (ảnh gốc)", f"{fnum(g['dx'] / g['scale'], 2)} px", f"Đo trên ảnh phóng to nội bộ {g['scale']:.0f}×: {fnum(g['dx'], 2)} px"],
       ["Khoảng cách hàng (ảnh gốc)", f"{fnum(g['dy'] / g['scale'], 2)} px", f"Trên ảnh phóng to: {fnum(g['dy'], 2)} px"],
       ["Bán kính bong bóng ước lượng", f"{fnum(g['radius'] / g['scale'], 2)} px", "R = 0,30 × min(dx, dy)"],
       ["Hệ số biến thiên khoảng cách", fnum(g["spacing_cv"], 4), "Càng nhỏ lưới càng đều"],
       ["Độ tương phản đường kẻ", fnum(g["line_contrast"], 3), "Thang 0–1, càng lớn càng rõ"],
       ["Số ô có bằng chứng vòng bong bóng", f"{g['support']}/{g['cols'] * g['rows']}", "Vành khuyên tối hơn giấy"],
       ["Ngưỡng phân loại Otsu", fnum(smp["threshold"], 4), "Tính trên 60 điểm số"],
       ["Số báo danh nhận được", f"**{smp['sbd']}**", "Khớp ảnh mẫu"]],
      [5.6, 4.6, 5.6], align=["l", "c", "l"], size=10.5)
figure(FIG / "fig01_sample.png", "Hình 2.1. Ảnh mẫu vùng số báo danh (phóng to 3 lần): lưới 6×10, "
       "các ô được tô đậm tại hàng 0 (cột 1–3), hàng 1 (cột 5), hàng 3 (cột 4), hàng 9 (cột 6) "
       "tương ứng số báo danh 000319", 4.6)

h2("2.2. Kiến trúc tổng thể của module")
para("Module được tổ chức theo đúng ba yêu cầu của đề (Hình 2.2). Với ảnh toàn trang, **phần (c)** "
     "chạy trước để dò khung bảng chứa lưới SBD rồi cắt vùng; với ảnh vùng SBD, module đi thẳng vào "
     "pipeline chính gồm **phần (a)** (định vị lưới: tâm 60 ô) và **phần (b)** (chấm điểm, phân loại "
     "ô được tô, xuất chuỗi SBD và cảnh báo).")
para("Chế độ chạy `auto` (mặc định) tự phân biệt ảnh vùng và ảnh toàn trang: nếu ảnh lớn dạng trang "
     "giấy dọc (cạnh ngắn ≥ 700 px và cao hơn rộng ít nhất 1,1 lần) thì ưu tiên dò toàn trang; "
     "ngược lại thử chế độ vùng trước, và nếu lưới phát hiện được chỉ chiếm dưới 45% diện tích ảnh "
     "thì coi đó là ảnh toàn trang và chuyển sang dò vùng. Cơ chế này cho phép người dùng chỉ cần "
     "đưa ảnh vào mà không phải chọn chế độ.")
figure(FIG / "fig02_pipeline.png", "Hình 2.2. Sơ đồ pipeline: nhánh (c) dò vùng SBD trên ảnh toàn "
       "trang; nhánh (a)+(b) định vị lưới 6×10, chấm điểm và xuất chuỗi số báo danh", 12.2)

h2("2.3. Phần (a): định vị lưới số báo danh")
para("Mục tiêu của phần (a) là xác định tâm (x, y) của 60 ô trong lưới. Từ các tâm này, mọi bước "
     "sau chỉ việc lấy mẫu độ tối tại từng ô. Giải thuật gồm năm bước liên tiếp.")

h3("2.3.1. Chuẩn hóa ánh sáng")
para("Ảnh xám được chuẩn hóa theo mục 1.3: nền giấy B(x, y) ước lượng bằng lọc trung vị cửa sổ "
     "kích thước k = max(15, 0,16 × min(H, W)) (làm tròn lên số lẻ), sau đó làm trơn Gauss với "
     "σ = max(1,5; k/8). Với ảnh lớn, phép lọc trung vị được thực hiện trên ảnh thu nhỏ (tỉ lệ "
     "chọn sao cho cửa sổ còn khoảng 31 điểm ảnh) rồi phóng trả về kích thước cũ để giữ tốc độ. "
     "Ảnh chuẩn hóa Î = clip(I / B, 0; 1,3); mức sáng giấy được ước lượng là phân vị 75 của Î "
     "(kí hiệu paper).")

h3("2.3.2. Ước lượng góc nghiêng và hiệu chỉnh")
para("Ảnh có thể bị nghiêng tới ±5° (theo yêu cầu chịu đựng đã đặt ra). Góc nghiêng được ước lượng "
     "bằng cách **quét góc**: với mỗi góc ứng viên α trong khoảng −6° đến +6°, xoay ảnh độ tối "
     "rồi đo độ \"sắc\" của hình chiếu dọc và ngang bằng tổng bình phương sai phân:")
equation("E(α) = Σ_{x} [ΔV_{α}(x)]^{2} + Σ_{y} [ΔH_{α}(y)]^{2}", "2.1")
para("Khi các đường kẻ thẳng hàng với trục tọa độ, hình chiếu có các đỉnh nhọn nhất nên E(α) đạt "
     "cực đại. Quét thô bước 0,5° rồi tinh chỉnh bước 0,1° quanh góc tốt nhất (trên ảnh thu nhỏ còn "
     "tối đa 360 điểm ảnh để nhanh). Sau khi xoay ảnh theo góc α, module ước lượng lại góc còn dư "
     "và lặp đến khi |α| < 0,1° (tối đa 4 vòng). Ma trận quay được tích lũy (hợp thành) để cuối "
     "cùng ánh xạ ngược tọa độ về ảnh gốc.")

h3("2.3.3. Lọc đường kẻ dài và tính hình chiếu")
para("Đây là bước quyết định của phương pháp. Ảnh độ tối c = clip(paper − Î, 0; 0,6) được làm trơn "
     "nhẹ (Gauss σ = 1) rồi áp dụng phép mở hình thái với hai phần tử cấu trúc: đoạn ngang dài "
     "L_{h} = max(9; 0,22·W) và đoạn dọc dài L_{v} = max(9; 0,22·H). Bong bóng (đường kính ≈ 0,6 "
     "lần bước cột) và chữ số in đều nhỏ hơn L nên bị xóa; chỉ còn mạng đường kẻ. Hình chiếu ngang "
     "lấy trung bình theo cột của ảnh mở dọc (cho V(x)), hình chiếu dọc lấy trung bình theo hàng "
     "của ảnh mở ngang (cho H(y)). Cuối cùng khử nền trôi bằng top-hat một chiều với cửa sổ "
     "W = 0,55·L / (số đường) cho từng tín hiệu.")
para("Hình 2.3 minh họa các bước trung gian thực tế trên ảnh mẫu: ảnh xám, ảnh chuẩn hóa ánh sáng, "
     "bằng chứng vòng bong bóng tại 60 tâm ô (vòng càng đỏ càng rõ) và lưới lý tưởng 6×10 dựng lại "
     "từ các đường kẻ.")
figure(FIG / "fig03_steps.png", "Hình 2.3. Các bước trung gian trên ảnh mẫu: (a) ảnh xám; (b) ảnh "
       "chuẩn hóa ánh sáng; (c) bằng chứng vòng bong bóng tại các tâm ô; (d) lưới 6×10 và chỉ số "
       "hàng dựng từ đường kẻ", 10.6)

h3("2.3.4. Khớp lược đồ (comb) để định vị đường kẻ")
para("Với profile p′(t) đã khử nền, module tìm một **cấp số cộng** gồm n+1 vị trí cách đều nhau "
     "o + kT (k = 0..n) – gọi là lược đồ (comb) – sao cho tổng độ tối tại các vị trí đường kẻ trừ "
     "tổng tại các trung điểm liền kề đạt cực đại:")
equation("S(T, o) = Σ_{k=0}^{n} p′(o + kT) − Σ_{k=0}^{n−1} p′(o + (k + ½)T)", "2.2")
para("Số đường n + 1 bằng 7 cho phương dọc (6 cột) và 11 cho phương ngang (10 hàng). Số hạng thứ "
     "hai đóng vai trò phạt: trung điểm giữa hai đường kẻ là tâm ô – nơi vòng bong bóng chỉ tối "
     "hơn giấy chút ít; nếu lược chọn sai chu kỳ (ví dụ T/2, rơi vào cả đường kẻ lẫn tâm ô) thì "
     "điểm bị trừ mạnh. Phép tìm kiếm duyệt T từ 6 điểm ảnh đến (L−1)/n với bước thô (T_{max}/260, "
     "tối thiểu 0,2), sau đó tinh chỉnh cục bộ quanh T tốt nhất với bước nhỏ hơn; với mỗi T, mọi "
     "vị trí bắt đầu o được đánh giá đồng thời bằng phép nội suy tuyến tính vector hóa của NumPy. "
     "Sau khi chọn được (T, o), từng đường kẻ được tinh chỉnh về trọng tâm độ tối trong cửa sổ "
     "±T/4 để đạt độ chính xác dưới điểm ảnh.")
para("Điểm S(T, o) còn cộng thêm số hạng phạt mạnh vị trí yếu nhất 1,5 × min_k p′(o + kT): lược "
     "đúng phải có MỌI đường kẻ đều nổi; trên ảnh thật có bảng “Mã đề” cùng chu kỳ bên cạnh, lược lệch "
     "pha trùm qua bảng Mã đề có tổng lớn hơn chút ít nhưng có một đường kẻ rơi vào khoảng trống "
     "(giá trị ~0) nên bị phạt và thua lược SBD thật (mục 4.6).")
para("Một lưới chỉ được chấp nhận khi thỏa cả bốn điều kiện kiểm chứng: (i) độ tương phản đường kẻ "
     "(trung vị độ tối tại các vị trí lược trừ nền, chuẩn hóa theo phân vị 95) ≥ 0,50; (ii) hệ số "
     "biến thiên khoảng cách giữa các đường ≤ 0,15; (iii) đường kẻ phải tối hơn rõ rệt so với tâm "
     "ô (trung vị độ tối tại đường > 1,05 lần tại trung điểm); (iv) tỉ lệ ô dx/dy nằm trong [0,50; "
     "1,45] – đo trên 160 ảnh, lưới SBD đúng có dx/dy trong 0,66–1,02, nên điều kiện này loại lưới "
     "“nửa chu kỳ” trùm qua bảng Mã đề 3 cột (dx/dy ≈ 0,34) và lưới “gấp đôi chu kỳ” (dx/dy ≈ 1,85) "
     "từng gây đọc nhầm bảng Mã đề thành 6 cột. Tâm ô là trung điểm hai đường kẻ "
     "liền kề; khoảng cách cột dx, hàng dy là trung bình sai phân các tâm; bán kính bong bóng ước "
     "lượng R = 0,30 × min(dx, dy) – phản ánh quan sát trên ảnh mẫu rằng đường kính bong bóng "
     "xấp xỉ 0,6 lần bước cột.")

h3("2.3.5. Tâm ô, bằng chứng vòng bong bóng và phóng to nội bộ")
para("Với mỗi tâm ô, module tính **bằng chứng vòng bong bóng**: độ tối trung bình của c trên vành "
     "khuyên bán kính 0,78R–1,18R. Ô có vòng bong bóng rõ cho giá trị khoảng 0,03–0,08; nền giấy "
     "trống gần 0. Số ô có bằng chứng vượt ngưỡng 0,012 được báo cáo trong trường `support` (ảnh mẫu "
     "đạt 60/60). Bước này không dùng để chặn kết quả (bởi vòng bong bóng rất mảnh, dễ mờ khi ảnh bị "
     "nhòe mạnh) mà để kiểm chứng và hiển thị. Nếu khoảng cách ô nhỏ hơn 20 điểm ảnh, ảnh đã hiệu "
     "chỉnh được phóng to nội bộ (2–4 lần, nội suy song lập phương) trước khi chấm điểm để đĩa lấy "
     "mẫu đủ điểm ảnh; ma trận ánh xạ được nhân thêm hệ số phóng to nên tọa độ trả ra vẫn theo ảnh gốc.")

h3("2.3.6. Vì sao chọn đường kẻ làm phương pháp chính")
para("Hướng tiếp cận đầu tiên của đồ án là phát hiện **contour bong bóng** (trực giác: đối tượng "
     "cần đọc là bong bóng). Trên ảnh mẫu sạch, ở ngưỡng nhị phân thích hợp, 52–56/60 vòng bong bóng "
     "đóng kín và cho contour tròn. Nhưng khi ảnh nhòe, nhiễu hoặc nén JPEG, nét vòng mảnh bị đứt "
     "thành cung hoặc phình ra dính vào đường kẻ lưới; phép mở contour khi đó chỉ còn nhận ra các chữ "
     "số in tròn (nhỏ hơn bong bóng) hoặc cả mạng lưới thành một contour khổng lồ. Trên cùng bộ 100 "
     "ảnh của Chương 4, phiên bản chỉ dùng contour bong bóng chỉ đạt **8/100 ảnh** đúng toàn bộ tiêu "
     "chí, **46/590 chữ số** và **6/90 chuỗi**. Ngược lại, đường kẻ lưới dù mảnh nhưng **liên tục và "
     "kéo dài** nên phép mở hình thái lọc được chúng rất bền kể cả khi ảnh nhòe mạnh.")
para("Vì vậy module chọn **đường kẻ + hình chiếu + khớp lược đồ** làm phương pháp chính, và giữ "
     "phương pháp contour bong bóng làm **dự phòng**: nếu không tìm thấy mạng đường kẻ hợp lệ, "
     "module phát hiện contour tròn trên một dải ngưỡng (paper − δ với δ ∈ {0,025…0,10}), khử trùng "
     "theo NMS (giữ contour lớn nhất tại mỗi vị trí), gom cụm tâm theo hàng/cột bằng dung sai "
     "0,45 × khoảng cách lân cận, nội suy lưới lý tưởng 6×10. Nhánh dự phòng này cũng là nơi các "
     "hàm xử lý contour/mô men ở mục 1.7 được dùng.")

h3("2.3.7. Phương pháp dự phòng thứ hai: bộ lọc vòng bong bóng (ring matched filter)")
para("Khi kiểm thử trên ảnh phiếu thật (mục 4.5), đường kẻ của một số mẫu in/quét rất mảnh và bị đứt "
     "nét nên phương pháp đường kẻ không dựng được lược đồ; phương pháp contour cũng không đủ. Module "
     "bổ sung thêm phương pháp dự phòng thứ hai dựa trực tiếp trên **vòng bong bóng**: với mỗi bán "
     "kính ứng viên r (từ 1,6% đến 7,5% cạnh ngắn của ảnh, tăng dần theo cấp số nhân 1,18), tính bản đồ "
     "phản hồi bằng bộ lọc vòng: trung bình độ tối trên vành khuyên [0,75r; 1,20r] trừ trung bình trên "
     "vành ngoài [1,35r; 1,75r]. Phản hồi đạt cực đại đúng tại tâm bong bóng (kể cả bong bóng đã tô "
     "kín) và triệt tiêu đường kẻ vì đường kẻ không có cấu trúc vành. Lấy giá trị lớn nhất theo các "
     "bán kính, chiếu bản đồ lên hai trục rồi khớp trực tiếp 6 tâm cột và 10 tâm hàng bằng lược đồ.")
para("Ba chi tiết được bổ sung để phương pháp này bền trên ảnh thật có bảng “Mã đề” đi kèm (mục 4.6): "
     "(i) **giữ nhiều ứng viên** — mỗi trục lấy 12 chu kỳ/pha khác nhau, vì các cột “Mã đề” có bong "
     "bóng tô đậm cho phản hồi vòng rất mạnh nên vài ứng viên đầu thường rơi vào đó, còn lưới SBD thật "
     "(vòng mờ hơn) có thể nằm ở ứng viên thứ 5–10; (ii) **tinh chỉnh vị trí** — với mỗi cặp ứng viên "
     "(cột × hàng) đạt tỉ lệ ô hợp lệ dx/dy ∈ [0,50; 1,40], trượt từng tâm cột/hàng trong ±0,45 chu "
     "kỳ để cực đại hóa tổng phản hồi vòng dọc theo cột/hàng, rồi khớp đường thẳng bình phương tối "
     "thiểu (lặp 4 lượt) — nhờ đó lưới không bị trôi tích lũy khi chu kỳ ước lượng ban đầu lệch nhẹ; "
     "để tiết kiệm thời gian, chỉ 8 cặp có bằng chứng thô (chưa tinh chỉnh) cao nhất được tinh chỉnh; "
     "(iii) **bằng chứng kiểm chứng** — gọi w là giá trị nhỏ nhất trong các trung vị theo cột và theo "
     "hàng của bản đồ tại 60 tâm ô (mọi cột và mọi hàng đều phải có vòng – lưới 6 cột “khớp” lên lưới "
     "3 cột kiểu Mã đề sẽ có 3 cột trống nên bị loại) và m là trung vị tại các điểm giữa hai tâm liền "
     "kề (nửa bước); phương án được chọn có w − m lớn nhất và phải thỏa w ≥ 0,025, w − m ≥ 0,012, "
     "lưới chiếm ≥ 22% diện tích ảnh (khi nhận diện vùng SBD cắt từ trang thì bỏ điều kiện diện tích). "
     "Ngoài ra, bước khử nền top-hat 1D trên hình chiếu dùng cửa sổ W = 0,30 × cạnh / số tâm (thay vì "
     "0,55 như ban đầu): phép mở hình thái chỉ giữ đỉnh nếu cửa sổ NHỎ hơn bước cột/hàng thật; khi ảnh "
     "vùng SBD có kèm bảng “Mã đề”, lưới chỉ chiếm ~40–50% bề rộng ảnh (nhất là ảnh thu nhỏ còn "
     "160–180 px) nên bước thật ≈ 0,35·W/6, cửa sổ 0,55·W/6 sẽ “ủi phẳng” cả chuỗi đỉnh và làm mất "
     "lưới SBD (mục 4.6).")

h2("2.4. Phần (b): chấm điểm ô được tô và xuất chuỗi số báo danh")
para("Với 60 tâm ô và bán kính R, mỗi ô được chấm **điểm độ tối** s_{ij} (hàng i, cột j) bằng độ "
     "sáng chuẩn hóa trung bình trong đĩa bán kính r = 0,55R quanh tâm:")
equation("s_{ij} = 1 − (1 / |D_{ij}|) · Σ_{(x,y) ∈ D_{ij}} Î(x, y)", "2.3")
para("Trong đó Î là ảnh chuẩn hóa tính riêng trên ảnh đã hiệu chỉnh nghiêng với cửa sổ trung vị "
     "k = 1,8 × 2R (lớn hơn đường kính bong bóng). Ô được tô kín cho s ≈ 0,45–0,60; ô trống chỉ có "
     "nét chữ in mảnh nên s ≈ 0,00–0,06. Hình 2.4 minh họa bản đồ nhiệt điểm của 60 ô trên ảnh mẫu.")
figure(FIG / "fig04_scores.png", "Hình 2.4. Bản đồ nhiệt điểm độ tối 60 ô trên ảnh mẫu: ô viền xanh "
       "là ô được chọn; hàng 0–9 từ trên xuống, cột 1–6 từ trái sang phải", 7.6)
para("Ngưỡng phân loại được chọn tự động bằng Otsu trên 60 điểm (công thức 1.4), sau đó kẹp vào "
     "khoảng [0,18; 0,60] để tránh trường hợp suy biến. Một ô chỉ được coi là có tô khi điểm vượt "
     "**ngưỡng hiệu dụng** bằng max(ngưỡng Otsu đã kẹp, 0,30): trên phiếu thật, chữ số in đậm bên "
     "trong bong bóng trống có thể cho điểm tới ~0,24, nên sàn 0,30 giúp các cột không tô được nhận "
     "đúng là cột trống thay vì bị gán nhầm theo nét chữ in (mục 4.5). Nếu khoảng điểm max − min của cả lưới nhỏ "
     "hơn 0,15 (không có phân bố lưỡng cực, tức không có ô nào được tô rõ) thì module không đoán "
     "bừa: mọi cột được đánh dấu cảnh báo theo cơ chế dự phòng. Với từng cột j, gọi W là ô có điểm "
     "cao nhất và R2 là ô có điểm cao thứ hai, các quy tắc được áp dụng như Bảng 2.2.")
table("Bảng 2.2. Các quy tắc phân loại và cảnh báo cho từng cột",
      ["Mã cảnh báo", "Điều kiện kích hoạt", "Chế độ lenient (mặc định)", "Chế độ strict"],
      [["`empty_column`", "Không ô nào trong cột vượt ngưỡng", "Chữ số cột = null; SBD = null (status = undetermined); chỉ lưu ô đậm nhất làm gợi ý `best_guess`", "Ném SBDReadError"],
       ["`multi_mark`", "Từ 2 ô trở lên vượt ngưỡng", "Chọn ô có điểm cao nhất (status = warning), ghi danh sách ứng viên", "Ném SBDReadError"],
       ["`near_threshold`", "Ô thắng cách ngưỡng dưới 0,08", "Giữ kết quả, gắn cờ cảnh báo", "Vẫn chỉ gắn cờ"],
       ["`low_margin`", "Ô thắng cách ô nhì dưới 0,10", "Giữ kết quả, gắn cờ cảnh báo", "Vẫn chỉ gắn cờ"]],
      [2.9, 4.3, 5.0, 3.6], align=["l", "l", "l", "l"], size=10.5)
para("Kết quả mỗi cột: nếu cột có ô vượt ngưỡng thì chữ số của cột là chỉ số hàng của ô được chọn "
     "(hàng 0 ⇒ chữ số 0, …, hàng 9 ⇒ chữ số 9); nếu cột không có ô nào vượt ngưỡng thì chữ số của cột "
     "là `null` (chưa xác định) và **chuỗi SBD là `null`** – module không ghép ô đậm nhất thành chữ số "
     "đoán. Trường `sbd_pattern` biểu diễn mẫu còn thiếu bằng ký tự ‘?’ (ví dụ 8?9678), trường `status` "
     "nhận một trong ba giá trị: `ok` (đủ 6 chữ số, không cảnh báo), `warning` (đủ 6 chữ số nhưng có "
     "cảnh báo, ví dụ multi_mark) hoặc `undetermined` (có cột trống – SBD chưa xác định). Với cột chưa "
     "xác định, mọi trường tọa độ nhận diện (`x, y, w, h, cx, cy`) và `row` đều là `null`; vị trí ô đậm "
     "nhất chỉ được lưu riêng trong `best_guess_box` như một gợi ý và **không** được khoanh trên ảnh kết "
     "quả. Khi xác định "
     "đủ, chuỗi số báo danh ghép 6 chữ số theo thứ tự cột trái → phải và giữ số 0 đứng đầu (ví dụ 000319). Tọa độ khung bao từng ô được tính bằng bán "
     "kính R quanh tâm rồi ánh xạ ngược về ảnh gốc. Hình 2.5 là ảnh kết quả trên ảnh mẫu: dải nhãn "
     "phía trên ghi số báo danh (không che nội dung ảnh; khi SBD chưa xác định, dải nhãn ghi "
     "“SBD: KHONG XAC DINH” kèm mẫu có ‘?’), khung xanh lá bao lưới, khung đỏ quanh 6 ô được tô.")
figure(FIG / "fig05_annotated.png", "Hình 2.5. Ảnh kết quả (annotated) trên ảnh mẫu: số báo danh "
       "000319, khung lưới màu xanh, khung đỏ quanh các ô được chọn", 4.0)

h2("2.5. Phần (c): dò vùng số báo danh trên ảnh toàn trang A4")
para("Ảnh toàn trang có nhiều nội dung: tiêu đề, chữ, lưới đáp án A/B/C/D và lưới SBD. Giải thuật "
     "dò vùng dựa trên cấu trúc, không dùng OCR chữ:")
numbered(1, "**Bản đồ đường kẻ dài:** chuẩn hóa ánh sáng toàn trang, tính c = paper − Î, làm trơn "
            "và mở hình thái với kernel ngang (1 × L) và dọc (L × 1), L = max(25; 0,03 × min(H, W)). "
            "Với trang A4 1240 × 1754, L = 37 điểm ảnh – lớn hơn đường kính bong bóng (khoảng 22–26) "
            "nên bong bóng rời và chữ bị loại; chỉ mạng đường kẻ của các bảng tồn tại.")
numbered(2, "**Khung bảng ứng viên:** nhị phân hóa bản đồ với ngưỡng thích nghi (0,35 × phân vị 90 "
            "của các giá trị dương, tối thiểu 0,012), giãn nở nhẹ 3 × 3 để nối nét đứt, gọi "
            "connectedComponentsWithStats. Mỗi thành phần có khung bao rộng ≥ 8% và cao ≥ 15% kích "
            "thước trang (không tính khung phủ gần hết trang) là một bảng ứng viên. Trên ảnh thật có "
            "lề/bị xoay, khung SBD và khung “Mã đề” đôi khi dính thành một thành phần: module tách "
            "khung rộng tại các **rãnh trống** theo chiều dọc (cột có mật độ đường kẻ ≤ 30% trung vị, "
            "rộng ≥ max(3; 1,2% bề rộng khung) – rãnh hẹp 4–5 px sau khi ảnh bị xoay/nhòe vẫn đủ để "
            "tách) thành từng bảng riêng, vẫn giữ khung gốc làm phương án dự phòng.")
numbered(3, "**Thử lưới và chấm điểm từng ứng viên:** sắp xếp khung theo độ gần với dáng lưới SBD "
            "(cao/rộng ≈ 0,42), cắt vùng ảnh quanh khung kèm lề và thử lần lượt phương pháp đường kẻ "
            "rồi bộ lọc vòng (phương án cho ra SBD xác định được ưu tiên và dừng sớm; chỉ thử contour "
            "khi hai phương pháp kia thất bại). Ứng viên đạt được chấm điểm tổng hợp:")
equation("Q = support/60 + 0,20·min(C_{line}, 1,5) − 2,0·CV + 0,15·𝟙_{nửa trên} + 0,10·min(tỉ lệ lấp, 1,5)", "2.4")
para("trong đó C_{line} là độ tương phản đường kẻ, CV là hệ số biến thiên khoảng cách, 𝟙 nửa trên "
     "bằng 1 nếu tâm bảng nằm ở nửa trên trang (tâm y < 0,55H – vị trí thường gặp của vùng SBD), "
     "tỉ lệ lấp là diện tích lưới chia diện tích khung bảng. Ứng viên có điểm cao nhất được chọn; "
     "các tọa độ ô nhận được sau đó được cộng độ lệch vùng cắt để trả về hệ tọa độ trang gốc. Nếu "
     "không ứng viên nào cho lưới hợp lệ, module ném lỗi GridNotFoundError kèm mô tả. Ở chế độ auto "
     "với ảnh không có dáng trang giấy, các khung chiếm ≥ 50% diện tích ảnh (kể cả lề) bị bỏ qua "
     "trước khi thử lưới để không tốn thời gian trên ảnh vùng SBD cắt sát bảng. Với ảnh nhỏ (diện tích "
     "≤ 200.000 điểm ảnh, gần như chắc chắn là ảnh vùng SBD), chế độ auto thử các phương pháp vùng "
     "(bộ lọc vòng, contour) TRƯỚC khi dò toàn trang; ảnh lớn hơn mới thử chế độ trang trước.")
para("Hình 2.6 là ảnh A4 tổng hợp dùng thử (tiêu đề, nhãn “SO BAO DANH”, lưới SBD đặt ở nửa trên "
     "bên trái và lưới đáp án 4 × 35 bong bóng ở bên phải làm nhiễu); Hình 2.7 là kết quả: khung cam "
     "là vùng SBD được cắt (bảng bbox [%d, %d, %d, %d] trên trang), góc nghiêng ước lượng %.1f°, "
     "lưới được định vị 60/60 ô và số báo danh nhận được là **%s**."
     % (pg["region"]["bbox"][0], pg["region"]["bbox"][1], pg["region"]["bbox"][2], pg["region"]["bbox"][3],
        pg["region"]["angle"], pg["sbd"]))
figure_pair(FIG / "fig07_page_original.png",
            "Hình 2.6. Ảnh A4 tổng hợp: lưới SBD ở nửa trên bên trái, lưới đáp án A/B/C/D gây nhiễu "
            "bên phải, trang nghiêng nhẹ",
            FIG / "fig08_page_annotated.png",
            "Hình 2.7. Kết quả trên ảnh A4: khung cam là vùng SBD được cắt, khung xanh là lưới 6×10, "
            "khung đỏ là 6 ô được tô", width_cm=4.8, size=9.5)

h2("2.6. Tóm tắt tham số cấu hình")
para("Toàn bộ tham số nằm trong lớp `Config` (`config.py`), đổi được mà không sửa mã thuật toán (Bảng 2.3).")
table("Bảng 2.3. Các tham số cấu hình chính của module (giá trị mặc định)",
      ["Tham số", "Giá trị", "Ý nghĩa"],
      [["`n_cols`, `n_rows`", "6, 10", "Số cột và số hàng của lưới SBD"],
       ["`line_contrast_min`; `lines_aspect_min/max`", "0,50; 0,50/1,45", "Ngưỡng tương phản và tỉ lệ ô của lưới đường kẻ"],
       ["`min_cell_spacing`, `inner_disc_factor`", "20,0 px; 0,55", "Phóng to nếu ô nhỏ hơn ngưỡng; bán kính đĩa chấm điểm"],
       ["`otsu_floor`, `otsu_cap`, `min_mark_score`", "0,18; 0,60; 0,30", "Kẹp ngưỡng Otsu và sàn điểm hiệu dụng của ô có tô"],
       ["`ring_fit_min_evidence`, `ring_fit_min_margin`, `ring_fit_min_span`", "0,025; 0,012; 0,22", "Bằng chứng vòng yếu nhất, lợi thế so với nửa bước, diện tích lưới tối thiểu"],
       ["`ring_aspect_min`, `ring_aspect_max`, `ring_refine_topk`", "0,50; 1,40; 8", "Tỉ lệ ô dx/dy hợp lệ và số cặp ứng viên được tinh chỉnh"],
       ["`ring_tophat_factor`, `auto_small_area`", "0,30; 200.000 px²", "Cửa sổ top-hat 1D của bộ lọc vòng; ngưỡng diện tích ưu tiên phương pháp vùng"]],
      [5.0, 2.8, 8.0], align=["l", "c", "l"], size=9)

# ============================================================================
# CHƯƠNG 3
# ============================================================================

h1("CHƯƠNG 3. CÀI ĐẶT CHƯƠNG TRÌNH")

h2("3.1. Tổ chức mã nguồn")
para("Chương trình được viết bằng Python 3, đóng gói thành package `sbd_reader`; thư mục dự án gồm "
     "package, thư mục kiểm thử `tests/`, thư mục ảnh mẫu `assets/`, thư mục kết quả `outputs/` và "
     "thư mục báo cáo `report/`. Bảng 3.1 mô tả chức năng từng tệp.")
table("Bảng 3.1. Tổ chức package sbd_reader và các kịch bản kèm theo",
      ["Tệp", "Chức năng chính"],
      [["`sbd_reader/config.py`", "Lớp `Config` chứa toàn bộ tham số cấu hình và giá trị mặc định"],
       ["`sbd_reader/errors.py`", "Hai ngoại lệ `SBDReadError` và `GridNotFoundError` (kế thừa SBDReadError)"],
       ["`sbd_reader/preprocess.py`", "Chuyển ảnh xám, phóng to, ước lượng nền bằng lọc trung vị, chuẩn hóa ánh sáng, nhị phân hóa, Otsu"],
       ["`sbd_reader/grid.py`", "Phần (a): chuẩn hóa, ước lượng góc và deskew, lọc đường kẻ dài, hình chiếu, khớp lược đồ `_comb_fit` (phạt mạnh đường yếu nhất); phương pháp dự phòng bộ lọc vòng bong bóng `_ringness_map`, `_refine_ring_lattice`, `_prepare_by_ringness`; phương pháp contour dự phòng"],
       ["`sbd_reader/digits.py`", "Phần (b): chấm điểm `score_cells`, phân loại Otsu `classify` với ngưỡng hiệu dụng max(Otsu, 0,30), sinh cảnh báo, `enforce_strict`"],
       ["`sbd_reader/locate.py`", "Phần (c): bản đồ đường kẻ dài, khung bảng ứng viên, chấm điểm và cắt vùng SBD"],
       ["`sbd_reader/pipeline.py`", "Hàm công khai `recognize` (điều phối auto/region/page), nạp ảnh, ánh xạ tọa độ về ảnh gốc"],
       ["`sbd_reader/visualize.py`", "Vẽ ảnh annotated (dải nhãn, khung lưới, khung ô, vùng cắt) và ảnh debug từng bước"],
       ["`sbd_reader/cli.py`, `__main__.py`", "Giao diện dòng lệnh `python -m sbd_reader`, xử lý ảnh đơn hoặc thư mục, ghi bảng tổng hợp CSV"],
       ["`demo.py`", "Chạy minh họa trên ảnh mẫu và một ảnh A4, sinh toàn bộ đầu ra mẫu"],
       ["`tests/gen_dataset.py`", "Sinh 100 ảnh kiểm thử tổng hợp kèm ground truth (`labels.json`)"],
       ["`tests/evaluate.py`", "Đo accuracy chữ số/chuỗi/cảnh báo/thời gian, xuất `eval_report.json`, `eval_summary.csv`"],
       ["`report/make_figures.py`, `build_report.py`", "Sinh hình minh họa và dựng báo cáo DOCX từ số liệu đo thực tế"]],
      [5.6, 10.2], align=["l", "l"], size=10)
para("Toàn bộ mã nguồn module và kiểm thử khoảng 2.300 dòng (chưa kể kịch bản báo cáo), chỉ phụ thuộc "
     "ba thư viện: `opencv-python-headless`, `numpy`, `pillow` (và `python-docx` cho kịch bản dựng "
     "báo cáo). Không có tham số nào được học từ dữ liệu; mọi ngưỡng đều có ý nghĩa hình học hoặc "
     "thống kê rõ ràng như trình bày ở Chương 2.")

h2("3.2. API và giao diện dòng lệnh")
para("Giao diện lập trình gồm một hàm chính `recognize(image, cfg=None, geometry_out=None)`; tham số "
     "`image` nhận đường dẫn tệp hoặc mảng `np.ndarray` (BGR hoặc xám). Hàm trả về một từ điển "
     "JSON-serializable. Ví dụ sử dụng:")
code_block([
    "from sbd_reader import Config, recognize, SBDReadError",
    "",
    "res = recognize(\"assets/sample_sbd.png\")        # chế độ auto, lenient",
    "print(res[\"sbd\"])                               # '000319'",
    "print(res[\"digits\"][0])                         # {'col': 1, 'row': 0, 'digit': 0, ...}",
    "",
    "# Chế độ strict: ném SBDReadError nếu có cột trống / tô nhiều ô",
    "res = recognize(\"anh.png\", Config(strict=True, mode=\"auto\"))",
])
para("Giao diện dòng lệnh cho phép xử lý một ảnh hoặc cả thư mục; mỗi ảnh sinh ra ba tệp kết quả và "
     "một dòng trong bảng tổng hợp `batch_summary.csv`:")
code_block([
    "python -m sbd_reader assets/sample_sbd.png --out outputs --debug",
    "python -m sbd_reader tests/dataset --out outputs/batch --mode auto",
    "python -m sbd_reader anh_mo_ho.png --out outputs --strict   # mã thoát 1 nếu lỗi",
])
para("Các tùy chọn: `--mode {auto, region, page}` chọn chế độ; `--strict` bật kiểm tra nghiêm ngặt; "
     "`--debug` lưu chuỗi ảnh trung gian `01_input.png` … `08_annotated.png` vào "
     "`<out>/debug/<tên_ảnh>/` phục vụ phân tích và làm hình cho báo cáo.")

h2("3.3. Định dạng đầu ra")
para("Mỗi lần nhận diện sinh ra ba tệp: `<tên>_annotated.png` (ảnh vẽ khung), `<tên>.txt` (chứa chuỗi "
     "số báo danh nếu xác định được, ngược lại là mẫu có ‘?’ như 8?9678 hoặc ??????) và `<tên>.json` "
     "(kết quả đầy đủ). "
     "Bảng 3.2 mô tả các trường chính của tệp JSON.")
table("Bảng 3.2. Các trường chính trong tệp JSON kết quả",
      ["Trường", "Nội dung"],
      [["`sbd`", "Chuỗi số báo danh 6 ký tự (giữ số 0 đầu); `null` nếu có ít nhất một cột trống"],
       ["`sbd_pattern`, `status`", "Mẫu hiển thị với ‘?’ ở cột chưa xác định (ví dụ 8?9678); trạng thái `ok` / `warning` / `undetermined`"],
       ["`digits`", "Danh sách 6 phần tử: `col`, `row`, `digit`, `determined`, `best_guess`, `score`, `best_guess_score`, `runner_up`, `runner_score`, `above_threshold`, khung bao nhận diện `x, y, w, h, cx, cy` (tất cả `null` nếu cột trống) và `best_guess_box` (khung ô gợi ý)"],
       ["`warnings`", "Danh sách cảnh báo: `code` (`empty_column`, `multi_mark`, `near_threshold`, `low_margin`), `col`, `message`, `candidates`, `chosen`, `score`"],
       ["`grid`", "Thông số lưới: `bbox`, `cols`, `rows`, `dx`, `dy`, `radius`, `support`, `spacing_cv`, `angle`, `scale`, `method`, `line_contrast`"],
       ["`threshold`, `effective_threshold`, `otsu_raw`, `fallback`", "Ngưỡng Otsu đã kẹp, ngưỡng hiệu dụng max(Otsu, 0,30), giá trị Otsu thô, cờ dự phòng"],
       ["`scores`", "Ma trận 10 × 6 điểm độ tối của từng ô (hàng × cột)"],
       ["`mode`, `strict`, `elapsed_ms`", "Chế độ đã chạy (`region`/`page`), cờ strict, thời gian xử lý (ms)"],
       ["`region` (chỉ chế độ page)", "Vùng SBD trên trang: `bbox`, `corners_orig`, `angle`, `support`, `spacing_cv`, `line_contrast`, `n_candidates`, `score`"]],
      [4.4, 11.4], align=["l", "l"], size=10)

h2("3.4. Xử lý ngoại lệ và hai chế độ lenient/strict")
para("Module phân biệt hai tình huống: **không định vị được lưới** (ảnh trống, ảnh không phải phiếu, "
     "ảnh quá mờ) – ném `GridNotFoundError` với thông điệp nêu rõ cả hai phương pháp đã thử và lý do "
     "thất bại; và **lưới hợp lệ nhưng dữ liệu tô mơ hồ** – trong chế độ lenient (mặc định) module "
     "vẫn trả kết quả kèm cảnh báo, còn trong chế độ strict ném `SBDReadError` chứa danh sách cột "
     "lỗi và các ô ứng viên kèm điểm. Nhờ vậy người dùng có thể chọn giữa tự động chấp nhận kết quả "
     "tốt nhất (kèm đánh dấu để soát lại) hoặc dừng hẳn để xử lý thủ công. CLI in “SBD = KHONG XAC DINH” "
     "cho ảnh chưa xác định được SBD, ghi cột `status` (`ok`/`warning`/`undetermined`/`error`) vào "
     "`batch_summary.csv`, trả mã thoát 0 khi mọi ảnh đều xác định được SBD và mã 1 nếu có ảnh chưa "
     "xác định hoặc lỗi.")

h2("3.5. Một số đoạn mã cốt lõi")
para("Đoạn 1 – lọc đường kẻ dài và khử nền top-hat một chiều (rút từ `grid.py`):")
code_block([
    "def _line_profiles(norm, paper):",
    "    h, w = norm.shape[:2]",
    "    c = np.clip(paper - norm, 0.0, 0.6).astype(np.float32)",
    "    cs = cv2.GaussianBlur(c, (0, 0), 1.0)",
    "    Lh = max(9, int(0.22 * w));  Lv = max(9, int(0.22 * h))",
    "    opened_h = cv2.morphologyEx(cs, cv2.MORPH_OPEN,",
    "        cv2.getStructuringElement(cv2.MORPH_RECT, (Lh, 1)))",
    "    opened_v = cv2.morphologyEx(cs, cv2.MORPH_OPEN,",
    "        cv2.getStructuringElement(cv2.MORPH_RECT, (1, Lv)))",
    "    return opened_v.mean(axis=0), opened_h.mean(axis=1)",
    "",
    "# _tophat1d: p' = clip(p - (p ∘ b_W), 0) với b_W là đoạn thẳng dài W pixel",
])
para("Đoạn 2 – phần chấm điểm của phép khớp lược đồ (rút gọn từ `_comb_fit` trong `grid.py`):")
code_block([
    "def eval_T(T):",
    "    o_max = int(L - 1 - (n_lines - 1) * T)",
    "    if o_max < 0: return None",
    "    os_ = np.arange(o_max + 1, dtype=np.float64)[:, None]",
    "    vals = np.interp(os_ + ks[None, :] * T, idx, ps)          # giá trị tại các đường",
    "    mid  = np.interp(os_ + (ks[None, :-1] + 0.5) * T, idx, ps) # giá trị tại tâm ô",
    "    score = vals.sum(axis=1) - mid.sum(axis=1)",
    "    i = int(np.argmax(score))",
    "    return (float(score[i]), float(T), float(os_[i, 0]), vals[i], mid[i])",
])
para("Đoạn 3 – quy tắc phân loại một cột (rút gọn từ `digits.py`): gọi `above` là danh sách hàng có "
     "điểm vượt ngưỡng. Nếu `len(above) == 0` thì chọn ô đậm nhất (hàng của điểm cực đại) và thêm "
     "cảnh báo `empty_column`; nếu `len(above) >= 2` thì chọn hàng có điểm lớn nhất trong `above` và "
     "thêm cảnh báo `multi_mark` kèm danh sách ứng viên; nếu đúng một ô thì đó là kết quả. Sau đó, "
     "nếu ô thắng cách ngưỡng dưới `near_threshold` (hoặc cách ô nhì dưới `low_margin`) thì gắn thêm "
     "cờ `near_threshold` / `low_margin`.")

# ============================================================================
# CHƯƠNG 4
# ============================================================================

h1("CHƯƠNG 4. THỰC NGHIỆM VÀ ĐÁNH GIÁ")

h2("4.1. Bộ dữ liệu kiểm thử tổng hợp")
para("Đề bài chỉ cung cấp một ảnh mẫu nên để đánh giá khách quan, đồ án xây dựng kịch bản sinh dữ "
     "liệu tổng hợp `tests/gen_dataset.py` (hạt giống ngẫu nhiên cố định 20261216) tạo ra **100 ảnh** "
     "kèm nhãn ground truth. Các ảnh vùng SBD được sinh từ ảnh mẫu bằng cách thay đổi ô tô (dán blob "
     "tô thật lấy từ ảnh mẫu vào ô đích, xóa ô cũ bằng bong bóng trống cùng hàng) rồi áp dụng tổ hợp "
     "biến đổi: xoay ±5°, nhòe Gauss σ tới 0,9, nhiễu Gauss tới 7 mức xám, đổi độ tương phản/độ sáng, "
     "gradient sáng tối ±18%, co giãn tỉ lệ 0,75–1,6 lần và nén JPEG chất lượng 50–92. Bảng 4.1 mô tả "
     "sáu nhóm ảnh; Hình 4.1 minh họa một số ảnh tiêu biểu.")
table("Bảng 4.1. Cấu trúc bộ dữ liệu kiểm thử tổng hợp (100 ảnh)",
      ["Nhóm", "Số ảnh", "Nội dung sinh ảnh", "Ground truth"],
      [["variant", str(CATS["variant"]["n"]), "Ảnh mẫu gốc (SBD 000319) + tổ hợp biến đổi hình học/quang học", "SBD 000319, không cảnh báo"],
       ["random_sbd", str(CATS["random_sbd"]["n"]), "Đổi ô tô để sinh SBD ngẫu nhiên 6 chữ số (kể cả số 0 đầu) + biến đổi", "SBD tương ứng"],
       ["partial", str(CATS["partial"]["n"]), "Tô nhạt (hệ số 0,80–1,0) và/hoặc tô không kín (~70% diện tích bong bóng) + biến đổi", "SBD tương ứng"],
       ["multi", str(CATS["multi"]["n"]), "Một cột tô 2 ô: ô đúng đậm hơn (hệ số 1,20), ô sai nhạt hơn (0,85)", "SBD + cảnh báo multi_mark (ô đậm hơn)"],
       ["empty", str(CATS["empty"]["n"]), "Một cột không tô ô nào", "SBD = null (cột trống), 5 chữ số còn lại + cảnh báo empty_column"],
       ["page", str(CATS["page"]["n"]), "Ảnh A4 1240×1754 ghép lưới SBD (phóng 1,8–2,6 lần) + tiêu đề + lưới đáp án A/B/C/D gây nhiễu + nghiêng, nhòe, nhiễu, JPEG", "SBD tương ứng, chế độ page"]],
      [2.1, 1.3, 7.6, 4.8], align=["l", "c", "l", "l"], size=10)
figure(FIG / "fig09_dataset_examples.png", "Hình 4.1. Ví dụ ảnh kiểm thử thuộc bốn nhóm: biến thể kèm "
       "SBD ngẫu nhiên, tô nhạt/tô không kín, cột tô 2 ô (multi_mark), cột trống (empty_column)",
       9.6)

h2("4.2. Kết quả đo")
para("Kịch bản `tests/evaluate.py` chạy module ở chế độ mặc định (`auto`, lenient) trên toàn bộ 100 "
     "ảnh, sau đó chạy lại ở chế độ `strict` để kiểm tra hành vi ném lỗi. Kết quả đo thực tế được "
     "tổng hợp trong Bảng 4.2 (accuracy chữ số tính trên các cột có ground truth; riêng nhóm empty "
     "có một cột mỗi ảnh không xác định nên 50/50 chữ số còn lại).")
order = ["variant", "random_sbd", "partial", "multi", "empty", "page"]
vn_name = {"variant": "Biến thể (variant)", "random_sbd": "SBD ngẫu nhiên (random_sbd)",
           "partial": "Tô nhạt/không kín (partial)", "multi": "Tô 2 ô (multi)",
           "empty": "Cột trống (empty)", "page": "Ảnh A4 toàn trang (page)"}
rows = []
for c in order:
    cat = CATS[c]
    rows.append([
        vn_name[c], str(cat["n"]),
        f"{cat['digit_ok']}/{cat['digit_total']}",
        fnum(cat["digit_acc"] * 100, 1) + "%",
        (fnum(cat["string_acc"] * 100, 1) + "%") if cat["string_acc"] is not None else "—",
        (f"{cat['warn_hit']}/{cat['warn_need']}") if cat["warn_need"] else "—",
        fnum(cat["strict_acc"] * 100, 1) + "%",
        fnum(cat["time_mean_ms"], 1),
    ])
rows.append(["**Tổng**", f"**{OV['n']}**", f"**{OV['digit_ok']}/{OV['digit_total']}**",
             f"**{fnum(OV['digit_acc'] * 100, 1)}%**", f"**{fnum(OV['string_acc'] * 100, 1)}%**",
             f"**{OV['warn_hit']}/{OV['warn_need']}**", f"**{fnum(OV['strict_acc'] * 100, 1)}%**",
             f"**{fnum(OV['time_mean_ms'], 1)}**"])
table("Bảng 4.2. Kết quả đo trên 100 ảnh kiểm thử (số liệu thực đo, không đặt ngưỡng trước)",
      ["Nhóm ảnh", "Số ảnh", "Chữ số đúng", "Acc. chữ số", "Acc. chuỗi", "Cảnh báo đúng",
       "Strict đúng", "TB (ms)"],
      rows, [3.7, 1.15, 1.7, 1.75, 1.7, 1.75, 1.55, 1.3],
      align=["l", "c", "c", "c", "c", "c", "c", "c"], size=9.5)
para("Accuracy theo chuỗi của nhóm empty không tính (mỗi ảnh nhóm này cố ý để trống một cột nên "
     "không có chuỗi đầy đủ để đối chiếu); thay vào đó bộ kiểm thử kiểm tra trực tiếp rằng module trả "
     "`sbd = null`, `status = undetermined`, cột trống có `digit = null` và không trả chuỗi số đoán – "
     "cả 10/10 ảnh nhóm empty đều đạt điều kiện này. Cột “Strict đúng” đếm số ảnh mà hành vi chế độ strict "
     "khớp kỳ vọng: ảnh thường phải chạy bình thường, ảnh có cột trống hoặc tô nhiều ô phải ném đúng "
     "SBDReadError – ngoại lệ khác (TypeError, IndexError, lỗi OpenCV…) bị tính là lỗi chương trình và "
     "làm kiểm thử không đạt. “Cảnh báo đúng” chỉ tính hai loại nghiêm trọng empty_column và multi_mark; "
     "không có cảnh báo nghiêm trọng nào bị báo thừa trên 100 ảnh.")
para("Bảng 4.3 thống kê độ tách biệt của điểm số giữa ô được chọn và ô xếp thứ hai trong cùng cột "
     "(chỉ tính các cột có ô vượt ngưỡng).")
table("Bảng 4.3. Thống kê ngưỡng phân loại và biên điểm trên 100 ảnh kiểm thử",
      ["Đại lượng", "Nhỏ nhất", "Trung bình", "Lớn nhất"],
      [["Ngưỡng Otsu sau khi kẹp", fnum(MG["threshold_min"], 4), fnum(MG["threshold_mean"], 4), fnum(MG["threshold_max"], 4)],
       ["Điểm ô được chọn (ô thắng)", fnum(MG["chosen_score_min"], 4), fnum(MG["chosen_score_mean"], 4), "—"],
       ["Điểm ô xếp thứ hai (ô nhì)", "—", fnum(MG["runner_score_mean"], 4), fnum(MG["runner_score_max"], 4)],
       ["Khoảng cách thắng − nhì", fnum(MG["margin_min"], 4), fnum(MG["margin_mean"], 4), "—"]],
      [5.6, 3.0, 3.4, 3.8], align=["l", "c", "c", "c"], size=10.5)
para("Thời gian xử lý trung bình trên toàn bộ 100 ảnh là %s ms (trung vị %s ms, phân vị 95 %s ms, "
     "lớn nhất %s ms). Chênh lệch chủ yếu đến từ nhóm ảnh A4 toàn trang: ảnh vùng SBD chỉ mất khoảng "
     "%s–%s ms, trong khi ảnh A4 cần thêm bước dò khung bảng và chạy pipeline trên ảnh lớn nên trung "
     "bình %s ms (chi tiết hiệu năng trang A4 ở mục 4.6)."
     % (fnum(OV["time_mean_ms"], 1), fnum(OV["time_median_ms"], 1), fnum(OV["time_p95_ms"], 1),
        fnum(OV["time_max_ms"], 1), fnum(CATS["empty"]["time_mean_ms"], 0),
        fnum(CATS["random_sbd"]["time_mean_ms"], 0), fnum(CATS["page"]["time_mean_ms"], 1)))
figure(FIG / "fig06_score_chart.png", "Hình 4.2. Biểu đồ điểm độ tối của 60 ô trên ảnh mẫu: 6 cột "
       "đỏ cao vượt hẳn ngưỡng Otsu, 54 ô còn lại đều nằm dưới 0,10", 10.2)
h2("4.5. Kiểm thử bổ sung trên ảnh phiếu thật")
para("Sau khi hoàn thiện trên bộ tổng hợp, module được thử trên **3 ảnh phiếu thật** (lưu trong "
     "`tests/real_images/`): ảnh chụp vùng SBD của một phiếu in sắc nét (kèm cột “Mã đề” 3 cột bên "
     "phải), ảnh chụp vùng SBD của một phiếu **không tô ô nào** (chỉ ghi số viết tay), và ảnh chụp một "
     "phần tờ phiếu A4 có tiêu đề, khung giám thị và lưới đáp án. Kết quả ở Bảng 4.4 và Hình 4.3.")
table("Bảng 4.4. Kết quả kiểm thử trên 3 ảnh phiếu thật",
      ["Ảnh", "Nội dung", "Kỳ vọng", "Kết quả của module"],
      [["real_01_sbd_002345.jpg", "Vùng SBD + Mã đề, 6 ô tô kín", "SBD 002345", "**002345** (chế độ vùng, phương pháp đường kẻ); 6 ô đúng vị trí"],
       ["real_02_empty_sbd.png", "Vùng SBD không tô ô nào, có số viết tay", "Không có ô tô ⇒ cảnh báo cột trống", "Định vị đúng lưới 6×10; **sbd = null**, status = **undetermined**, mẫu ??????; **6/6 cột cảnh báo empty_column**; strict ném SBDReadError"],
       ["real_03_page_012345.jpg", "Ảnh A4 thật (cắt phần trên), lưới SBD + Mã đề + lưới đáp án", "Cắt vùng SBD, SBD 012345", "**012345** (chế độ page, phương pháp bộ lọc vòng); vùng cắt [459, 106, 569, 342]"]],
      [3.5, 3.4, 3.3, 5.6], align=["l", "l", "l", "l"], size=9.5)
figure(FIG / "fig11_real_test.png", "Hình 4.3. Kết quả trên ba ảnh phiếu thật: (a) SBD 002345; (b) phiếu "
       "không tô SBD – 6 cảnh báo empty_column; (c) ảnh A4 thật – chế độ page cắt vùng SBD và nhận 012345",
       12.6)
para("Hai quan sát đáng chú ý. Thứ nhất, ở ảnh (b) các bong bóng trống vẫn có điểm tới 0,17–0,24 do "
     "nét chữ số in bên trong; nếu chỉ dùng ngưỡng Otsu (0,157) thì cả 6 cột đều bị gán nhầm thành ô "
     "được tô – sàn ngưỡng hiệu dụng 0,30 ở mục 2.4 đã xử lý đúng trường hợp này. Ở bản đầu, chế độ "
     "lenient vẫn trả chuỗi đoán 689680 cho ảnh (b); sau khi sửa, kết quả là `sbd = null` kèm "
     "`status = undetermined`, `sbd_pattern = ??????` và toàn bộ tọa độ nhận diện của 6 cột là `null`; "
     "bộ kiểm thử tự động `tests/evaluate_real.py` kiểm tra đúng các điều kiện này (3/3 ảnh gốc đạt). "
     "Thứ hai, ảnh (b) và "
     "ảnh (c) chỉ thành công sau khi bổ sung phương pháp bộ lọc vòng bong bóng (mục 2.3.7): với ảnh "
     "(c), phương pháp đường kẻ thất bại vì đường kẻ quá mảnh so với ảnh 685 × 447 điểm ảnh, còn "
     "phương pháp bộ lọc vòng định vị đúng lưới và cắt đúng vùng SBD dù trang có watermark và lưới "
     "đáp án gây nhiễu; thời gian xử lý ảnh A4 thật hiện khoảng 0,2 giây (mục 4.6).")
para("Ba ảnh thật này chỉ minh họa cho các tình huống khó (chữ in đậm trong bong bóng, đường kẻ mờ, "
     "có cột “Mã đề” đi kèm), chưa đủ để kết luận thống kê; hướng tiếp theo là thu thập thêm ảnh thật "
     "đa dạng và bổ sung vào bộ đánh giá.")

h2("4.6. Bộ biến thể ảnh thật và hiệu năng xử lý ảnh A4")
para("Để đánh giá khả năng tổng quát hóa ngoài 3 ảnh gốc, `tests/gen_real_variants.py` sinh các biến "
     "thể chụp/scan từ 3 ảnh thật với năm bộ: **bộ chính** 36 ảnh (12 biến thể/ảnh, hạt giống 20261216: "
     "xoay ±4,5° (trang A4 ±3,2°), nhòe Gauss σ tới 0,8, nhiễu tới 6 mức xám, đổi sáng/tương phản, "
     "gradient ±14%, co giãn 0,8–1,3, nén JPEG 55–85, trang A4 thêm lề trắng bốn phía tới 160 px); "
     "**bộ giữ lại** 60 ảnh (20 biến thể/ảnh, hạt giống 20261217, cùng dải tham số nhưng không dùng "
     "khi tinh chỉnh); **bộ khó** 60 ảnh (hạt giống 20261218) và **bộ khó 2** 60 ảnh (hạt giống "
     "20261219) cùng dải khắt khe hơn: co giãn 0,72–1,35, xoay ±6° (trang A4 ±4,5°), nhòe tới 1,0, "
     "nhiễu tới 8, JPEG 45–85, lề tới 200 px; **bộ cực khó** 60 ảnh (hạt giống 20261220, `--extreme`: "
     "co giãn 0,62–1,40, xoay ±8° (trang A4 ±6,5°), nhòe tới 1,2, nhiễu tới 9, JPEG 35–85, lề tới "
     "230 px) nhằm dò giới hạn chịu đựng.")
para("Kết quả ở Bảng 4.5: **3/3 ảnh gốc, 36/36 bộ chính, 60/60 bộ giữ lại, 60/60 bộ khó và 60/60 bộ "
     "khó 2 đều đạt toàn bộ tiêu chí**; bộ cực khó đạt **48/60 (80,0%)**, 50/60 về SBD/trạng thái. "
     "Trên toàn bộ **279 ảnh** (3 gốc + 36 + 60 + 60 + 60 + 60) **không ca nào trả ra chuỗi SBD sai**: "
     "12 ca chưa đạt của bộ cực khó đều là từ chối an toàn – 10 ca báo lỗi GridNotFoundError (phiếu "
     "trống thu nhỏ còn ~130–170 px kèm nhòe mạnh/JPEG 35, hoặc trang A4 bị xoay ±6,5° kèm nhòe 1,2 "
     "làm đường kẻ và vòng bong bóng đều mờ) và 2 ca nhận đúng SBD 002345 nhưng qua chế độ page nên "
     "nhãn `mode` khác kỳ vọng region.")
para("**Các lỗi của bộ khó ở bản trước (56/60) đã được xử lý** bằng bốn sửa đổi: (1) cửa sổ top-hat "
     "1D của bộ lọc vòng giảm từ 0,55·cạnh/số tâm xuống 0,30·cạnh/số tâm – khi ảnh vùng SBD có kèm "
     "bảng “Mã đề”, bước cột thật nhỏ hơn cửa sổ cũ nên phép mở làm mất chuỗi đỉnh của lưới SBD; đây "
     "là nguyên nhân chính của 3 ca phiếu trống thu nhỏ/nghiêng không định vị được; (2) rãnh tách "
     "khung tối thiểu giảm từ 2% xuống 1,2% bề rộng khung – ảnh bị xoay/nhòe làm rãnh giữa bảng thông "
     "tin và lưới SBD co còn 4–5 px, trước đây không tách được (ca trang bị nhầm sang bảng khác); "
     "(3) thêm điều kiện tỉ lệ ô dx/dy ∈ [0,50; 1,45] cho lưới đường kẻ – loại lưới nửa chu kỳ trùm "
     "qua bảng “Mã đề” 3 cột (đọc 268 thành 226688) và lưới gấp đôi chu kỳ; (4) chế độ auto ưu tiên "
     "phương pháp vùng trước chế độ trang với ảnh nhỏ (diện tích ≤ 200.000 px²), tránh nhận nhầm "
     "ảnh vùng SBD là ảnh trang.")
para("**Bài học từ các vòng cải tiến.** Những thay đổi có tác động lớn nhất: giữ nhiều ứng viên lược "
     "đồ (12 mỗi trục) rồi chọn theo bằng chứng “mọi cột/hàng đều có vòng và tâm nổi hơn nửa bước”, "
     "kèm tinh chỉnh vị trí từng tâm; phạt mạnh đường kẻ yếu nhất trong lược đồ đường kẻ; tách khung "
     "bảng dính nhau tại rãnh trống; chọn cửa sổ top-hat nhỏ hơn bước ô; và kiểm tra tỉ lệ ô để loại "
     "lưới sai chu kỳ. Bộ giữ lại, bộ khó 2 và bộ cực khó đều dùng hạt giống mới, không tham gia tinh "
     "chỉnh, nên kết quả 60/60 ở hai bộ khó và 48/60 ở bộ cực khó phản ánh trung thực độ tổng quát "
     "hóa. **Giới hạn hiện tại** (đã biết, chấp nhận): ảnh phiếu trống thu nhỏ dưới ~180 px bề rộng "
     "kèm nhòe mạnh, hoặc ảnh nghiêng ±6–8° với nhòe σ ≥ 1,1 làm bản đồ phản hồi vòng mất cấu trúc "
     "– module từ chối (GridNotFoundError) chứ không đoán; vài ảnh vùng SBD quá mờ chỉ được nhận qua "
     "đường dò trang nên mang nhãn `mode = page`. Các giới hạn này chỉ xuất hiện ngoài dải biến đổi "
     "tiêu chuẩn; muốn kết luận cho triển khai thực tế vẫn cần ảnh thật từ nhiều mẫu phiếu/trường khác.")
og, vg = real["by_group"]["origin"], real["by_group"]["variant"]
hg = real_hold["by_group"]["holdout"]
kg = real_hard["by_group"]["holdout"]
k2 = real_hard2["by_group"]["holdout"]
sg = real_stress["by_group"]["holdout"]


def _row(label, o, bold=False):
    def cell(txt):
        return f"**{txt}**" if bold else txt
    return [cell(label), cell(str(o["n"])), cell(f"{int(round(o['pass_rate'] * o['n']))}/{o['n']}"),
            cell(f"{int(round(o['sbd_acc'] * o['n']))}/{o['n']}"),
            cell(f"{int(round(o['digits_acc'] * o['n']))}/{o['n']}"),
            cell(f"{int(round(o['warnings_acc'] * o['n']))}/{o['n']}"),
            cell(f"{int(round(o['strict_acc'] * o['n']))}/{o['n']}"),
            cell(fnum(o["time_mean_ms"], 1))]


_grp = [og, vg, hg, kg, k2, sg]
tot = {"n": sum(g["n"] for g in _grp)}
for key in ("pass_rate", "sbd_acc", "digits_acc", "warnings_acc", "strict_acc"):
    tot[key] = sum(g[key] * g["n"] for g in _grp) / tot["n"]
tot["time_mean_ms"] = sum(g["time_mean_ms"] * g["n"] for g in _grp) / tot["n"]
table("Bảng 4.5. Kết quả trên 3 ảnh phiếu thật gốc và 276 biến thể chụp/scan",
      ["Nhóm", "Số ảnh", "Đạt", "SBD/trạng thái", "Chữ số", "Cảnh báo", "Strict", "TB (ms)"],
      [_row("Ảnh gốc (origin)", og),
       _row("Bộ chính (seed 20261216)", vg),
       _row("Bộ giữ lại (seed 20261217)", hg),
       _row("Bộ khó (seed 20261218)", kg),
       _row("Bộ khó 2 (seed 20261219)", k2),
       _row("Bộ cực khó (seed 20261220)", sg),
       _row("Tổng", tot, bold=True)],
      [4.4, 1.2, 1.3, 2.0, 1.4, 1.6, 1.4, 1.5],
      align=["l", "c", "c", "c", "c", "c", "c", "c"], size=9)
bs, br, ba = bench["synthetic_pages"], bench["real_pages"], bench["all"]
table("Bảng 4.6. Hiệu năng xử lý 35 ảnh toàn trang cùng kích thước 1240 × 1754 (chế độ auto)",
      ["Nhóm ảnh trang A4", "Số ảnh", "Đúng SBD", "TB (ms)", "Trung vị (ms)", "p95 (ms)", "Lớn nhất (ms)"],
      [["Tổng hợp (page_001…025)", str(bs["n"]), f"{bs['correct']}/{bs['n']}", fnum(bs["mean_ms"], 1),
        fnum(bs["median_ms"], 1), fnum(bs["p95_ms"], 1), fnum(bs["max_ms"], 1)],
       ["Trang thật phóng cỡ A4 (10 biến thể)", str(br["n"]), f"{br['correct']}/{br['n']}", fnum(br["mean_ms"], 1),
        fnum(br["median_ms"], 1), fnum(br["p95_ms"], 1), fnum(br["max_ms"], 1)],
       ["**Tất cả**", f"**{ba['n']}**", f"**{ba['correct']}/{ba['n']}**", f"**{fnum(ba['mean_ms'], 1)}**",
        f"**{fnum(ba['median_ms'], 1)}**", f"**{fnum(ba['p95_ms'], 1)}**", f"**{fnum(ba['max_ms'], 1)}**"]],
      [4.6, 1.3, 1.7, 1.9, 2.2, 1.7, 2.4],
      align=["l", "c", "c", "c", "c", "c", "c"], size=9.5)
para("**Tối ưu hiệu năng.** Trước khi tối ưu, một trang A4 thật mất trung bình ~1,9 giây (lớn nhất "
     "~2,5 giây) và trang A4 tổng hợp ~0,42 giây, vì với mỗi khung ứng viên ba phương pháp bị thử lần "
     "lượt (kể cả contour – vốn tốn hàng trăm mili-giây) và lưới bị định vị hai lần (một lần khi chấm "
     "điểm khung, một lần khi nhận diện). Ba thay đổi đã áp dụng: (1) `locate_sbd_region` trả lại hình "
     "học lưới để bước nhận diện dùng tiếp, không định vị lại; (2) sắp xếp khung ứng viên theo độ gần "
     "với dáng lưới SBD (cao/rộng ≈ 0,42) và dừng ngay khi có khung xác định được SBD, chỉ thử contour "
     "khi các phương pháp khác đều thất bại; (3) chế độ auto thử nhanh phương pháp đường kẻ trước, chỉ "
     "dò toàn trang khi vùng SBD tìm được chiếm dưới 50%% ảnh, bỏ qua khung quá lớn (≥ 50%% ảnh) và "
     "không chấp nhận ngay kết quả chế độ trang khi nó chưa xác định được SBD; (4) ở phương pháp bộ "
     "lọc vòng, chỉ tinh chỉnh 8 cặp ứng viên có bằng chứng thô cao nhất (bước này giảm ~5 lần thời "
     "gian của giai đoạn, từ ~95 ms xuống ~20 ms mỗi lần gọi). Kết quả (Bảng 4.6): cả 35 ảnh trang đều "
     "đúng SBD, trung bình %s ms/ảnh, trung vị %s ms, p95 %s ms, lớn nhất %s ms; riêng trang thật giảm "
     "từ ~1,9 giây xuống còn %s ms trung bình."
     % (fnum(ba["mean_ms"], 1), fnum(ba["median_ms"], 1), fnum(ba["p95_ms"], 1), fnum(ba["max_ms"], 1),
        fnum(br["mean_ms"], 1)))

# ============================================================================
# CHƯƠNG 5
# ============================================================================

h1("CHƯƠNG 5. KẾT LUẬN VÀ HƯỚNG PHÁT TRIỂN")

h2("5.1. Kết quả đạt được")
para("Đồ án đã xây dựng hoàn chỉnh module `sbd_reader` bằng Python và OpenCV, đáp ứng cả ba yêu cầu "
     "của đề bài:")
bullet("**Yêu cầu (a)** – xác định vị trí các vùng được đánh dấu: module định vị lưới 6×10 bằng "
       "phương pháp đường kẻ (chuẩn hóa ánh sáng, hiệu chỉnh nghiêng theo hình chiếu, lọc đường kẻ "
       "dài bằng hình thái học, khớp lược đồ) và trả tọa độ khung bao từng ô được chọn theo hệ tọa "
       "độ ảnh gốc, kèm điểm số và cảnh báo.")
bullet("**Yêu cầu (b)** – xuất chuỗi số báo danh dạng ký tự: chấm điểm độ tối 60 ô, phân loại bằng "
       "ngưỡng Otsu tự động, ghép 6 chữ số theo cột, giữ số 0 đứng đầu; có hai chế độ lenient/strict "
       "và bốn loại cảnh báo.")
bullet("**Yêu cầu (c)** – tự động cắt vùng số báo danh từ ảnh toàn trang: dò khung bảng bằng bản đồ "
       "đường kẻ dài, thử lưới và chấm điểm từng ứng viên, ưu tiên nửa trên trang, cắt vùng và ánh "
       "xạ tọa độ về trang gốc.")
para("Ngoài bộ 100 ảnh tổng hợp, module được kiểm chứng thêm trên 3 ảnh phiếu thật: nhận đúng SBD "
     "002345 và 012345 (ảnh A4 thật, tự cắt vùng SBD), và phát hiện đúng trường hợp phiếu không tô ô "
     "nào – trả `sbd = null`, `status = undetermined`, tọa độ nhận diện `null` kèm 6 cảnh báo "
     "empty_column (chế độ strict ném lỗi). Trên 276 biến thể chụp/scan của ba ảnh thật (bộ chính 36, "
     "bộ giữ lại 60, bộ khó 60, bộ khó 2 60 ở dải tiêu chuẩn/khắt khe đều đạt 100%; bộ cực khó 60 "
     "đạt 48/60), trên toàn bộ 279 ảnh không ảnh nào trả chuỗi SBD sai; các ca chưa đạt của bộ cực "
     "khó đều là từ chối an toàn (GridNotFoundError hoặc nhãn mode khác kỳ vọng). Ảnh trang A4 cỡ "
     "1240 × 1754 được xử lý trung bình " + fnum(bench["all"]["mean_ms"], 1) + " ms.")
para("Kèm theo module là bộ công cụ hoàn chỉnh: giao diện dòng lệnh xử lý đơn ảnh/thư mục, ảnh kết "
     "quả annotated, ảnh debug từng bước, kịch bản sinh 100 ảnh kiểm thử có ground truth và kịch bản "
     "đo accuracy. Trên bộ kiểm thử tổng hợp, kết quả đo thực tế đạt %d/%d chữ số, %d/%d chuỗi, "
     "%d/%d cảnh báo và %d/%d ảnh thỏa toàn bộ tiêu chí, thời gian trung bình %s ms/ảnh."
     % (OV["digit_ok"], OV["digit_total"], OV["string_ok"], OV["string_total"], OV["warn_hit"],
        OV["warn_need"], int(OV["pass_rate"] * OV["n"]), OV["n"], fnum(OV["time_mean_ms"], 1)))

h2("5.2. Hướng phát triển")
bullet("Thu thập ảnh thật của nhiều loại phiếu (nhiều trường, nhiều kiểu in) và ảnh chụp điện thoại "
       "trong điều kiện thực tế để đánh giá lại; bổ sung biến đổi phối cảnh (chụp xiên) cho bộ kiểm thử.")
bullet("Bổ sung phát hiện và hiệu chỉnh phối cảnh cho ảnh toàn trang (tìm 4 góc tờ giấy rồi warp về "
       "hình chữ nhật) thay vì chỉ hiệu chỉnh góc nghiêng; xử lý cả trường hợp ảnh bị lật/quay 180°.")
bullet("Cải tiến nhận diện ô tô cho các kiểu tô thực tế (tô gạch chéo, tô không kín, tẩy xóa) bằng "
       "đặc trưng hình dạng bổ sung cho điểm độ tối; thêm cảnh báo cho ô có dấu hiệu tẩy xóa.")
bullet("Tăng tốc xử lý ảnh toàn trang (ví dụ tìm vùng quan tâm thô ở độ phân giải thấp trước khi "
       "định vị lưới chi tiết) và bổ sung giao diện đồ họa hoặc dịch vụ web để chạy hàng loạt.")
bullet("Mở rộng module đọc cả phần trả lời trắc nghiệm (A/B/C/D) trên cùng tờ phiếu, tận dụng chung "
       "các thành phần chuẩn hóa, dò bảng và chấm điểm đã xây dựng.")

# ============================================================================
# TÀI LIỆU THAM KHẢO
# ============================================================================

h1("TÀI LIỆU THAM KHẢO", page_break=False)
refs = [
    "N. Otsu, “A Threshold Selection Method from Gray-Level Histograms,” IEEE Transactions on "
    "Systems, Man, and Cybernetics, vol. 9, no. 1, pp. 62–66, 1979.",
    "R. C. Gonzalez, R. E. Woods, Digital Image Processing, 4th ed., Pearson, 2018.",
    "S. Suzuki, K. Abe, “Topological Structural Analysis of Digitized Binary Images by Border "
    "Following,” Computer Vision, Graphics, and Image Processing, vol. 30, no. 1, pp. 32–46, 1985.",
    "OpenCV Documentation – Image Processing (morphology, thresholding, contours, connected "
    "components), https://docs.opencv.org/4.x/ (truy cập 12/2026).",
    "OpenCV Documentation – Geometric Transformations of Images (warpAffine, getRotationMatrix2D), "
    "https://docs.opencv.org/4.x/ (truy cập 12/2026).",
    "NumPy Documentation – numpy.interp, https://numpy.org/doc/ (truy cập 12/2026).",
    "R. Szeliski, Computer Vision: Algorithms and Applications, 2nd ed., Springer, 2022.",
]
for i, r in enumerate(refs, 1):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.8)
    p.paragraph_format.first_line_indent = Cm(-0.8)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    add_rich(p, f"[{i}]  " + r, size=12)

# ============================================================================
# PHỤ LỤC A – HƯỚNG DẪN
# ============================================================================

h1("PHỤ LỤC A. HƯỚNG DẪN CÀI ĐẶT VÀ SỬ DỤNG")
para("Môi trường: Python 3.9 trở lên (đồ án phát triển và kiểm thử trên Python 3.13, Windows). "
     "Cài đặt các thư viện phụ thuộc rồi chạy các lệnh sau tại thư mục gốc dự án:")
code_block([
    "pip install -r requirements.txt",
    "# 1) Nhận diện ảnh mẫu kèm ảnh debug và ảnh annotated",
    "python -m sbd_reader assets/sample_sbd.png --out outputs --debug",
    "# 2) Chạy demo đầy đủ (ảnh mẫu + ảnh A4 tổng hợp)",
    "python demo.py",
    "# 3) Sinh lại bộ dữ liệu kiểm thử (100 ảnh) và đo đánh giá",
    "python tests/run_all.py",
    "# 4) Sinh hình minh họa và dựng lại báo cáo DOCX từ số liệu đo",
    "python report/make_figures.py",
    "python report/build_report.py",
])
para("Kết quả của lệnh 1 nằm trong thư mục `outputs/`: `sample_sbd_annotated.png` (ảnh vẽ khung), "
     "`sample_sbd.json` (kết quả đầy đủ), `sample_sbd.txt` (chuỗi 000319), `debug/sample_sbd/` gồm "
     "các ảnh trung gian `01_input.png` … `08_annotated.png`, và `batch_summary.csv` khi chạy nhiều ảnh.")

# ============================================================================
# PHỤ LỤC B – MÃ NGUỒN
# ============================================================================

h1("PHỤ LỤC B. DANH MỤC MÃ NGUỒN", page_break=False)
para("Mã nguồn đầy đủ nằm trong thư mục dự án kèm theo báo cáo. Bảng B.1 liệt kê các tệp, số dòng "
     "và các thành phần chính; toàn bộ module `sbd_reader` khoảng 1.500 dòng, kịch bản kiểm thử và "
     "báo cáo khoảng 1.000 dòng.")
table("Bảng B.1. Danh mục tệp mã nguồn của dự án",
      ["Tệp", "Dòng", "Thành phần chính"],
      [["`sbd_reader/__init__.py`, `__main__.py`, `config.py`, `errors.py`", "107", "API công khai, điểm vào CLI, lớp `Config`, hai ngoại lệ"],
       ["`sbd_reader/preprocess.py`", "102", "`to_gray`, `upscale`, `estimate_background` (lọc trung vị), `normalize_illumination`, `binarize`, `otsu_threshold`"],
       ["`sbd_reader/grid.py`", "941", "Phần (a): `_comb_fit` (phạt đường yếu nhất), `fit_lattice_lines` (kiểm tra tỉ lệ ô), `_ringness_map`, `_comb_centers`, `_refine_ring_lattice`, `_ring_lattice_evidence`, `_prepare_by_ringness`, `prepare_region`, nhánh contour dự phòng"],
       ["`sbd_reader/digits.py`", "182", "Phần (b): `score_cells`, `classify` (cột trống → digit/row/tọa độ null), `enforce_strict`"],
       ["`sbd_reader/locate.py`", "226", "Phần (c): `_line_map`, `_split_by_gutters`, `_candidate_tables`, chọn khung theo dáng lưới, thử phương pháp và dừng sớm, `locate_sbd_region`"],
       ["`sbd_reader/pipeline.py`, `visualize.py`, `cli.py`", "597", "`recognize` (auto/region/page, ưu tiên phương pháp vùng cho ảnh nhỏ), ánh xạ tọa độ, vẽ ảnh annotated/debug, giao diện dòng lệnh"],
       ["`tests/` (gen_dataset, gen_real_variants, evaluate, evaluate_real, benchmark_pages, run_all) và `demo.py`", "1.281", "Sinh 100 ảnh tổng hợp + 276 biến thể ảnh thật (5 bộ, có tùy chọn `--hard`, `--extreme`); đo accuracy/cảnh báo/strict; đo hiệu năng 35 ảnh A4; chạy toàn bộ quy trình"]],
      [5.0, 1.3, 10.1], align=["l", "c", "l"], size=9)

doc.save(str(OUT))
print("Đã lưu báo cáo:", OUT, "| kích thước:", round(OUT.stat().st_size / 1024), "KB")
