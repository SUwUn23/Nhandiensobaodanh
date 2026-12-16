"""Sinh toàn bộ hình minh họa cho báo cáo DOCX (report/figures/*.png).

Chạy sau khi đã có: outputs/debug/sample_sbd/*, outputs/sample_sbd_annotated.png,
outputs/demo_page_annotated.png, tests/dataset/*, outputs/eval_report.json
"""

import json
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FIG = ROOT / "report" / "figures"
FIG.mkdir(parents=True, exist_ok=True)

FONT_REG = "C:/Windows/Fonts/arial.ttf"
FONT_BOLD = "C:/Windows/Fonts/arialbd.ttf"


def font(size, bold=False):
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)


def upscale_pad(im: Image.Image, factor: float, pad: int = 12, bg=(255, 255, 255)) -> Image.Image:
    w, h = im.size
    out = im.resize((int(w * factor), int(h * factor)), Image.LANCZOS)
    canvas = Image.new("RGB", (out.width + 2 * pad, out.height + 2 * pad), bg)
    canvas.paste(out, (pad, pad))
    return canvas


def caption_bar(canvas: Image.Image, text: str, height: int = 46, size: int = 24) -> Image.Image:
    out = Image.new("RGB", (canvas.width, canvas.height + height), (255, 255, 255))
    out.paste(canvas, (0, 0))
    d = ImageDraw.Draw(out)
    d.text((canvas.width // 2, canvas.height + height // 2), text, font=font(size),
           fill=(40, 40, 40), anchor="mm")
    return out


# ----------------------------------------------------------------------------
# Hình 1: ảnh mẫu phóng to
# ----------------------------------------------------------------------------

def fig_sample():
    im = Image.open(ROOT / "assets" / "sample_sbd.png").convert("RGB")
    big = upscale_pad(im, 3.0, pad=18)
    big.save(FIG / "fig01_sample.png")


# ----------------------------------------------------------------------------
# Hình 2: sơ đồ pipeline
# ----------------------------------------------------------------------------

def fig_pipeline():
    W, H = 1900, 1180
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    f_main, f_small, f_title = font(25), font(21), font(28, bold=True)

    def box(x, y, w, h, text, fill=(232, 242, 252), outline=(60, 110, 170), f=f_main):
        d.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=fill, outline=outline, width=3)
        lines = text.split("\n")
        total = len(lines) * 34
        cy = y + h / 2 - total / 2 + 17
        for ln in lines:
            d.text((x + w / 2, cy), ln, font=f, fill=(20, 20, 20), anchor="mm")
            cy += 34

    def arrow(x1, y1, x2, y2, color=(70, 70, 70), width=4):
        d.line([x1, y1, x2, y2], fill=color, width=width)
        import math
        ang = math.atan2(y2 - y1, x2 - x1)
        L = 16
        for da in (2.6, -2.6):
            d.line([x2, y2, x2 + L * math.cos(ang + da), y2 + L * math.sin(ang + da)],
                   fill=color, width=width)

    # Nhánh phần (c): ảnh toàn trang
    d.text((40, 24), "(c) Ảnh toàn trang A4", font=f_title, fill=(170, 90, 0))
    y0 = 72
    box(40, y0, 330, 96, "Ảnh A4 toàn trang\n(chụp/scan, có thể nghiêng)")
    box(420, y0, 400, 96, "Chuẩn hóa ánh sáng + bản đồ\nđường kẻ dài (mở hình thái)")
    box(870, y0, 360, 96, "Khung bảng ứng viên\n(thành phần liên thông)")
    box(1280, y0, 560, 96, "Cắt vùng + thử lưới 6×10 cho từng khung\nchấm điểm, ưu tiên nửa trên trang")
    arrow(370, y0 + 48, 420, y0 + 48)
    arrow(820, y0 + 48, 870, y0 + 48)
    arrow(1230, y0 + 48, 1280, y0 + 48)

    # Nhánh phần (a)+(b): vùng SBD
    d.text((40, 198), "(a) + (b) Vùng số báo danh", font=f_title, fill=(20, 80, 160))
    y1 = 296
    bw, bh = 300, 104
    row1 = [
        "Ảnh vùng SBD\n(hoặc vùng đã cắt)",
        "Chuẩn hóa ánh sáng\nnền = lọc trung vị lớn",
        "Ước lượng góc nghiêng\nquét góc theo hình chiếu",
        "Hiệu chỉnh nghiêng\n(deskew, lặp đến < 0,1°)",
        "Lọc đường kẻ dài\nmở hình thái (1×L), (L×1)",
    ]
    xs = [40, 390, 740, 1090, 1440]
    for x, t in zip(xs, row1):
        box(x, y1, bw, bh, t)
    for i in range(len(xs) - 1):
        arrow(xs[i] + bw, y1 + bh / 2, xs[i + 1], y1 + bh / 2)
    # Đường nối từ nhánh (c) xuống box đầu tiên của (a)+(b)
    d.line([1560, y0 + 96, 1560, 264], fill=(170, 90, 0), width=4)
    d.line([1560, 264, 190, 264], fill=(170, 90, 0), width=4)
    arrow(190, 264, 190, y1, color=(170, 90, 0))
    d.text((1580, 150), "vùng SBD đã cắt", font=f_small, fill=(170, 90, 0))

    y2 = 560
    # hàng 2 chảy từ phải sang trái
    box(1440, y2, bw, bh, "Chấm điểm độ tối\nđĩa bán kính 0,55R mỗi ô")
    box(1090, y2, bw, bh, "Ngưỡng Otsu trên 60 điểm\n+ quy tắc cảnh báo")
    box(740, y2, bw, bh, "Tâm 60 ô = trung điểm\nhai đường kẻ liền kề")
    box(390, y2, bw, bh, "Khớp lược đồ (comb)\n7 dọc + 11 ngang")
    box(40, y2, bw, bh, "Hình chiếu V(x), H(y)\n+ khử nền top-hat 1D")
    arrow(1440 + bw / 2, y1 + bh, 1440 + bw / 2, y2)
    arrow(1440, y2 + bh / 2, 1090 + bw, y2 + bh / 2)
    arrow(1090, y2 + bh / 2, 740 + bw, y2 + bh / 2)
    arrow(740, y2 + bh / 2, 390 + bw, y2 + bh / 2)
    arrow(390, y2 + bh / 2, 40 + bw, y2 + bh / 2)

    # Kết quả
    y3 = 780
    box(40, y3, 620, 110, "Kết quả: chuỗi SBD 6 ký tự (giữ số 0 đầu)\n+ tọa độ 6 ô được tô + điểm từng ô + cảnh báo",
        fill=(230, 247, 235), outline=(40, 140, 80))
    arrow(190, y2 + bh, 190, y3, color=(40, 140, 80))
    box(720, y3, 540, 110, "Chế độ strict: ném SBDReadError\nnếu cột trống / tô nhiều ô",
        fill=(255, 240, 230), outline=(190, 100, 40))
    box(1320, y3, 520, 110, "Đầu ra: JSON, TXT, ảnh annotated,\nảnh debug từng bước, batch_summary.csv",
        fill=(245, 240, 255), outline=(110, 80, 180))

    d.text((40, 944), "Phương pháp dự phòng khi đường kẻ quá mờ/đứt: (1) bộ lọc vòng bong bóng (ring matched filter) → khớp trực tiếp 6 tâm cột, 10 tâm hàng;",
           font=f_small, fill=(90, 90, 90))
    d.text((40, 980), "(2) contour bong bóng trên dải ngưỡng → khử trùng NMS → gom cụm tâm theo hàng/cột → nội suy lưới 6×10.",
           font=f_small, fill=(90, 90, 90))

    img.save(FIG / "fig02_pipeline.png")


def wrap_text(draw: ImageDraw.ImageDraw, text: str, fnt, max_w: int) -> list:
    words = text.split()
    lines, cur = [], ""
    for wd in words:
        test = (cur + " " + wd).strip()
        if draw.textlength(test, font=fnt) <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def draw_caption(draw: ImageDraw.ImageDraw, cx: float, y0: float, text: str, max_w: int,
                 size: int = 19, bold: bool = False, fill=(30, 30, 30), line_gap: int = 5) -> float:
    """Vẽ chú thích căn giữa, tự xuống dòng theo bề rộng slot. Trả về tọa độ y kết thúc."""
    fnt = font(size, bold)
    lines = wrap_text(draw, text, fnt, max_w)
    y = y0
    for ln in lines:
        draw.text((cx, y), ln, font=fnt, fill=fill, anchor="mm")
        y += size + line_gap
    return y


# ----------------------------------------------------------------------------
# Hình 3: các bước trung gian trên ảnh mẫu
# ----------------------------------------------------------------------------

def fig_steps():
    dbg = ROOT / "outputs" / "debug" / "sample_sbd"
    items = [
        ("02_gray.png", "(a) Ảnh xám"),
        ("03_normalized.png", "(b) Chuẩn hóa ánh sáng"),
        ("05_blobs.png", "(c) Bằng chứng vòng bong bóng"),
        ("06_lattice.png", "(d) Lưới 6×10 và tâm ô"),
    ]
    target_h = 420
    tiles = []
    for name, cap in items:
        im = Image.open(dbg / name).convert("RGB")
        s = target_h / im.height
        im = im.resize((int(im.width * s), target_h), Image.LANCZOS)
        tiles.append((im, cap))
    gap = 30
    slot_w = max(max(t.width for t, _ in tiles), 190)
    total_w = slot_w * len(tiles) + gap * (len(tiles) - 1) + 40
    canvas = Image.new("RGB", (total_w, target_h + 96), (255, 255, 255))
    d = ImageDraw.Draw(canvas)
    x = 20
    for im, cap in tiles:
        cx = x + slot_w / 2
        canvas.paste(im, (int(cx - im.width / 2), 10))
        draw_caption(d, cx, target_h + 38, cap, slot_w - 8, size=19)
        x += slot_w + gap
    canvas.save(FIG / "fig03_steps.png")


# ----------------------------------------------------------------------------
# Hình 4 + 5: bản đồ điểm và ảnh annotated
# ----------------------------------------------------------------------------

def fig_scores_and_annotated():
    shutil.copyfile(ROOT / "outputs" / "debug" / "sample_sbd" / "07_scores.png", FIG / "fig04_scores.png")
    im = Image.open(ROOT / "outputs" / "sample_sbd_annotated.png").convert("RGB")
    upscale_pad(im, 2.4, pad=16).save(FIG / "fig05_annotated.png")


# ----------------------------------------------------------------------------
# Hình 6: biểu đồ điểm độ tối 60 ô của ảnh mẫu
# ----------------------------------------------------------------------------

def fig_score_chart():
    res = json.loads((ROOT / "outputs" / "sample_sbd.json").read_text(encoding="utf-8"))
    scores = np.array(res["scores"])          # 10 hàng x 6 cột
    thr = res["threshold"]
    chosen = {(d["row"], d["col"] - 1) for d in res["digits"]}

    W, H = 1500, 760
    left, right, top, bottom = 120, 40, 76, 96
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    pw, ph = W - left - right, H - top - bottom
    vmax = 0.65
    # trục
    d.line([left, top, left, top + ph], fill=(40, 40, 40), width=3)
    d.line([left, top + ph, left + pw, top + ph], fill=(40, 40, 40), width=3)
    for v in (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6):
        y = top + ph - v / vmax * ph
        d.line([left - 8, y, left, y], fill=(40, 40, 40), width=2)
        d.text((left - 14, y), f"{v:.1f}", font=font(20), fill=(40, 40, 40), anchor="rm")
        d.line([left, y, left + pw, y], fill=(228, 228, 228), width=1)
    # nhãn trục tung (xoay 90 độ)
    ylab = Image.new("RGBA", (260, 40), (255, 255, 255, 0))
    ImageDraw.Draw(ylab).text((130, 20), "Điểm độ tối", font=font(24), fill=(20, 20, 20), anchor="mm")
    ylab = ylab.rotate(90, expand=True)
    img.paste(ylab, (14, int(top + ph / 2 - ylab.height / 2)), ylab)
    # 60 cột, nhóm theo 6 cột SBD
    group_w = pw / 6.0
    bar_w = (group_w - 24) / 10.0
    for j in range(6):
        gx0 = left + j * group_w + 12
        for i in range(10):
            s = float(scores[i, j])
            hbar = s / vmax * ph
            x0 = gx0 + i * bar_w
            color = (200, 40, 40) if (i, j) in chosen else (170, 190, 215)
            d.rectangle([x0 + 1, top + ph - hbar, x0 + bar_w - 2, top + ph], fill=color)
        d.text((left + j * group_w + group_w / 2, top + ph + 28), f"Cột {j + 1}",
               font=font(23), fill=(20, 20, 20), anchor="mm")
    # đường ngưỡng
    yt = top + ph - thr / vmax * ph
    for x in range(left, left + pw, 18):
        d.line([x, yt, x + 9, yt], fill=(230, 130, 0), width=3)
    # chú thích ngưỡng đặt ở góc trên bên phải (không đè cột nào)
    label = f"Ngưỡng Otsu = {thr:.3f}"
    d.text((W - 36, 32), label, font=font(22, bold=True), fill=(200, 110, 0), anchor="rm")
    # chú giải
    d.rectangle([left + 10, 22, left + 34, 42], fill=(200, 40, 40))
    d.text((left + 42, 32), "Ô được chọn (tô)", font=font(20), fill=(30, 30, 30), anchor="lm")
    d.rectangle([left + 250, 22, left + 274, 42], fill=(170, 190, 215))
    d.text((left + 282, 32), "Ô không được chọn", font=font(20), fill=(30, 30, 30), anchor="lm")
    d.text((left + 500, 32), "(10 cột mảnh mỗi nhóm = hàng 0…9, trái → phải)",
           font=font(19), fill=(90, 90, 90), anchor="lm")
    d.text((W / 2, H - 22), "Biểu đồ điểm độ tối của 60 ô lưới trên ảnh mẫu (SBD 000319)",
           font=font(22), fill=(30, 30, 30), anchor="mm")
    img.save(FIG / "fig06_score_chart.png")


# ----------------------------------------------------------------------------
# Hình 7 + 8: ảnh A4 toàn trang và kết quả
# ----------------------------------------------------------------------------

def fig_page():
    p = Image.open(ROOT / "tests" / "dataset" / "page_001.png").convert("RGB")
    p.resize((p.width // 2, p.height // 2), Image.LANCZOS).save(FIG / "fig07_page_original.png")
    a = Image.open(ROOT / "outputs" / "demo_page_annotated.png").convert("RGB")
    a.resize((a.width // 2, a.height // 2), Image.LANCZOS).save(FIG / "fig08_page_annotated.png")


# ----------------------------------------------------------------------------
# Hình 9: ví dụ các nhóm dữ liệu kiểm thử
# ----------------------------------------------------------------------------

def fig_dataset_examples():
    labels = {it["file"]: it for it in json.loads(
        (ROOT / "tests" / "dataset" / "labels.json").read_text(encoding="utf-8"))["items"]}
    picks = [
        ("random_sbd_002.png", "Biến thể + SBD ngẫu nhiên"),
        ("partial_003.png", "Tô nhạt / tô không kín"),
        ("multi_002.png", "Cột tô 2 ô (multi_mark)"),
        ("empty_001.png", "Cột trống (empty_column)"),
    ]
    target_h = 380
    tiles = []
    for name, cap in picks:
        im = Image.open(ROOT / "tests" / "dataset" / name).convert("RGB")
        s = target_h / im.height
        im = im.resize((max(1, int(im.width * s)), target_h), Image.LANCZOS)
        tiles.append((im, cap, labels[name]))
    gap = 30
    slot_w = max(max(t.width for t, _, _ in tiles), 190)
    total_w = slot_w * len(tiles) + gap * (len(tiles) - 1) + 40
    canvas = Image.new("RGB", (total_w, target_h + 170), (255, 255, 255))
    d = ImageDraw.Draw(canvas)
    x = 20
    for im, cap, it in tiles:
        cx = x + slot_w / 2
        canvas.paste(im, (int(cx - im.width / 2), 10))
        y = draw_caption(d, cx, target_h + 34, cap, slot_w - 8, size=18, bold=True)
        exp = it["sbd"] if it["sbd"] else "không xác định (cột trống)"
        draw_caption(d, cx, y + 8, f"Ground truth: {exp}", slot_w - 8, size=17,
                     fill=(90, 90, 90))
        x += slot_w + gap
    canvas.save(FIG / "fig09_dataset_examples.png")


# ----------------------------------------------------------------------------
# Hình 10: biểu đồ thời gian theo nhóm
# ----------------------------------------------------------------------------

def fig_timing():
    rep = json.loads((ROOT / "outputs" / "eval_report.json").read_text(encoding="utf-8"))
    cats = rep["by_category"]
    names = {"variant": "Biến thể", "random_sbd": "SBD ngẫu nhiên", "partial": "Tô nhạt/không kín",
             "multi": "Tô nhiều ô", "empty": "Cột trống", "page": "Ảnh A4 toàn trang"}
    W, H = 1400, 640
    left, right, top, bottom = 250, 140, 50, 60
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    pw, ph = W - left - right, H - top - bottom
    vmax = max(c["time_mean_ms"] for c in cats) * 1.15
    bh = ph / len(cats)
    for i, c in enumerate(cats):
        y0 = top + i * bh
        wbar = c["time_mean_ms"] / vmax * pw
        d.rectangle([left, y0 + bh * 0.22, left + wbar, y0 + bh * 0.78], fill=(70, 130, 200))
        d.text((left - 14, y0 + bh / 2), names.get(c["category"], c["category"]),
               font=font(22), fill=(30, 30, 30), anchor="rm")
        d.text((left + wbar + 10, y0 + bh / 2), f"{c['time_mean_ms']:.1f} ms",
               font=font(21, bold=True), fill=(30, 30, 30), anchor="lm")
    d.line([left, top, left, top + ph], fill=(40, 40, 40), width=2)
    d.text((W / 2, H - 22), "Thời gian xử lý trung bình theo nhóm dữ liệu (100 ảnh)",
           font=font(22), fill=(30, 30, 30), anchor="mm")
    img.save(FIG / "fig10_timing.png")


# ----------------------------------------------------------------------------
# Hình 11: kết quả trên ba ảnh thật do người dùng cung cấp
# ----------------------------------------------------------------------------

def fig_real_test():
    picks = [
        ("real_01_sbd_002345_annotated.png", "(a) Ảnh thật — SBD 002345",
         "Nguồn: to-so-bao-danh.jpg"),
        ("real_02_empty_sbd_annotated.png", "(b) Ảnh thật — SBD không tô ô nào",
         "6 cảnh báo empty_column"),
        ("real_03_page_012345_annotated.png", "(c) Ảnh A4 thật — SBD 012345",
         "Chế độ page, cắt vùng SBD"),
    ]
    target_h = 420
    tiles = []
    for name, cap, sub in picks:
        im = Image.open(ROOT / "outputs" / "real_test" / name).convert("RGB")
        s = target_h / im.height
        im = im.resize((max(1, int(im.width * s)), target_h), Image.LANCZOS)
        tiles.append((im, cap, sub))
    gap = 26
    slot_w = max(max(t.width for t, _, _ in tiles), 220)
    total_w = slot_w * len(tiles) + gap * (len(tiles) - 1) + 40
    canvas = Image.new("RGB", (total_w, target_h + 120), (255, 255, 255))
    d = ImageDraw.Draw(canvas)
    x = 20
    for im, cap, sub in tiles:
        cx = x + slot_w / 2
        canvas.paste(im, (int(cx - im.width / 2), 10))
        y = draw_caption(d, cx, target_h + 34, cap, slot_w - 8, size=18, bold=True)
        draw_caption(d, cx, y + 8, sub, slot_w - 8, size=16, fill=(90, 90, 90))
        x += slot_w + gap
    canvas.save(FIG / "fig11_real_test.png")


def main():
    fig_sample()
    fig_pipeline()
    fig_steps()
    fig_scores_and_annotated()
    fig_score_chart()
    fig_page()
    fig_dataset_examples()
    fig_timing()
    fig_real_test()
    for p in sorted(FIG.glob("*.png")):
        im = Image.open(p)
        print(f"  {p.name}: {im.size}")


if __name__ == "__main__":
    main()
