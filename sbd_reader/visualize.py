"""Vẽ ảnh kết quả (annotated) và ảnh trung gian phục vụ debug / báo cáo."""

from pathlib import Path

import cv2
import numpy as np

from .config import Config
from .grid import RegionGeometry


def _put_label(img: np.ndarray, text: str, org: tuple, scale: float,
               fg=(255, 255, 255), bg=(40, 40, 40)) -> None:
    """Vẽ nhãn chữ có nền đặc."""
    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
    x, y = org
    cv2.rectangle(img, (x - 2, y - th - 4), (x + tw + 4, y + base + 2), bg, -1)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, fg, 1, cv2.LINE_AA)


def annotate(img: np.ndarray, result: dict, cfg: Config | None = None) -> np.ndarray:
    """Vẽ kết quả nhận diện: thêm dải nhãn phía trên (không che ảnh gốc), khung lưới,
    khung các ô được chọn và vùng SBD (nếu ở chế độ toàn trang)."""
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    h, w = img.shape[:2]
    k = max(1.0, min(w, h) / 320.0)
    thick = max(1, int(round(k)))

    # Dải nhãn phía trên ảnh (banner) để không che nội dung
    lines = []
    if result.get("sbd"):
        lines.append((f"SBD: {result['sbd']}", (20, 20, 20)))
    else:
        lines.append(("SBD: KHONG XAC DINH", (0, 90, 200)))
        lines.append((f"Mau: {result.get('sbd_pattern', '?')}", (0, 90, 200)))
    warn_codes = sorted({w_["code"] for w_ in result["warnings"]})
    if warn_codes:
        lines.append(("CANH BAO: " + ", ".join(warn_codes), (0, 90, 200)))
    scale = max(0.5, min(1.3, w / 620.0))
    # Giảm cỡ chữ cho vừa bề rộng ảnh (ảnh nhỏ không bị cắt chữ)
    longest = max((t for t, _ in lines), key=len)
    for _ in range(14):
        (tw, th), base = cv2.getTextSize(longest, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
        if tw <= w - 14 or scale <= 0.30:
            break
        scale *= 0.88
    (tw, th), base = cv2.getTextSize("Ag", cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
    line_h = th + base + 8
    banner_h = line_h * len(lines) + 8
    out = np.full((h + banner_h, w, 3), 248, dtype=np.uint8)
    out[banner_h:, :] = img
    y = 5 + th
    for txt, color in lines:
        cv2.putText(out, txt, (7, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2, cv2.LINE_AA)
        y += line_h
    dy = banner_h  # độ lệch dọc của ảnh gốc trong khung vẽ

    # Khung lưới 6x10
    gx0, gy0, gx1, gy1 = result["grid"]["bbox"]
    cv2.rectangle(out, (gx0, gy0 + dy), (gx1, gy1 + dy), (0, 170, 0), thick)

    # Vùng SBD trên ảnh toàn trang
    if result.get("mode") == "page" and result.get("region"):
        corners = np.array(result["region"]["corners_orig"], dtype=np.int32).reshape(-1, 1, 2)
        corners = corners + np.array([[[0, dy]]], dtype=np.int32)
        cv2.polylines(out, [corners], True, (255, 140, 0), thick)

    warn_cols = {w_["col"] for w_ in result["warnings"]
                 if w_["code"] in ("empty_column", "multi_mark")}
    for d in result["digits"]:
        # Cột chưa xác định (digit = null): KHÔNG vẽ khung ô được xác nhận; ô đậm nhất
        # chỉ là gợi ý (best_guess_box) nên không khoanh trên ảnh kết quả.
        if d.get("digit") is None or d.get("x") is None:
            continue
        color = (0, 140, 255) if d["col"] in warn_cols else (0, 0, 255)
        cv2.rectangle(out, (d["x"], d["y"] + dy), (d["x"] + d["w"], d["y"] + d["h"] + dy),
                      color, thick)
    return out


def _score_heatmap(scores: np.ndarray, threshold: float, digits: list) -> np.ndarray:
    """Bản đồ nhiệt điểm 'độ tối' của 60 ô: hàng 0..9 từ trên xuống, cột 1..6 từ trái sang."""
    n_rows, n_cols = scores.shape
    cw, ch = 86, 46
    top = 34
    canvas = np.full((ch * n_rows + top, cw * n_cols, 3), 255, dtype=np.uint8)
    vmax = max(float(scores.max()), threshold + 0.05, 0.01)
    chosen = {(d["row"], d["col"] - 1): d for d in digits}
    for i in range(n_rows):
        for j in range(n_cols):
            s = float(scores[i, j])
            t = min(1.0, max(0.0, s / vmax))
            b = int(255 - 225 * t)
            g = int(255 - 225 * t)
            r = int(255 - 60 * t)
            y0, y1 = top + i * ch, top + (i + 1) * ch
            x0, x1 = j * cw, (j + 1) * cw
            cv2.rectangle(canvas, (x0, y0), (x1, y1), (b, g, r), -1)
            cv2.rectangle(canvas, (x0, y0), (x1, y1), (200, 200, 200), 1)
            tc = (255, 255, 255) if t > 0.55 else (20, 20, 20)
            cv2.putText(canvas, f"{s:.2f}", (x0 + 8, y0 + 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.48, tc, 1, cv2.LINE_AA)
            cv2.putText(canvas, f"r{i}", (x0 + 8, y0 + 38),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.38, tc, 1, cv2.LINE_AA)
            if (i, j) in chosen:
                cv2.rectangle(canvas, (x0 + 2, y0 + 2), (x1 - 2, y1 - 2), (0, 150, 0), 2)
    cv2.putText(canvas, f"Score = do dam (0..1); nguong = {threshold:.3f}; o vien xanh = o duoc chon",
                (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (30, 30, 30), 1, cv2.LINE_AA)
    return canvas


def save_debug(out_dir, stem: str, img_bgr: np.ndarray, result: dict,
               info: dict, cfg: Config) -> list:
    """Lưu các ảnh trung gian của pipeline vào out_dir/<stem>/.

    Trả về danh sách đường dẫn đã ghi.
    """
    d = Path(out_dir) / stem
    d.mkdir(parents=True, exist_ok=True)
    paths = []
    geom: RegionGeometry = info["geom"]
    scores: np.ndarray = info["scores"]

    def _save(name, im):
        p = d / name
        cv2.imwrite(str(p), im)
        paths.append(str(p))

    _save("01_input.png", img_bgr)
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    _save("02_gray.png", gray)
    _save("03_normalized.png", np.clip(geom.norm * 200.0, 0, 255).astype(np.uint8))
    _save("04_binary.png", geom.binary)

    # 05: ứng viên bong bóng (chế độ contour) hoặc bằng chứng vòng bong bóng (chế độ đường kẻ)
    vis = cv2.cvtColor(geom.warped, cv2.COLOR_GRAY2BGR)
    if geom.blobs:
        for b in geom.blobs:
            r = int(round(b.d / 2.0))
            cv2.circle(vis, (int(round(b.x)), int(round(b.y))), max(1, r), (255, 0, 0), 1)
            cv2.circle(vis, (int(round(b.x)), int(round(b.y))), 1, (0, 0, 255), -1)
    elif geom.ring_scores is not None:
        lat = geom.lattice
        rs = geom.ring_scores
        vmax = max(float(rs.max()), 1e-6)
        for i, y in enumerate(lat.ys):
            for j, x in enumerate(lat.xs):
                t = min(1.0, float(rs[i, j]) / vmax)
                color = (int(255 * (1 - t)), int(255 * (1 - t)), 255)   # trắng -> đỏ
                cv2.circle(vis, (int(round(x)), int(round(y))), max(2, int(round(lat.radius))),
                           color, 1)
    _save("05_blobs.png", vis)

    # 06: lưới lý tưởng 6x10
    vis = cv2.cvtColor(geom.warped, cv2.COLOR_GRAY2BGR)
    lat = geom.lattice
    for x in lat.xs:
        cv2.line(vis, (int(round(x)), int(round(lat.ys[0] - lat.dy / 2))),
                 (int(round(x)), int(round(lat.ys[-1] + lat.dy / 2))), (0, 180, 0), 1)
    for y in lat.ys:
        cv2.line(vis, (int(round(lat.xs[0] - lat.dx / 2)), int(round(y))),
                 (int(round(lat.xs[-1] + lat.dx / 2)), int(round(y))), (0, 180, 0), 1)
    for i, y in enumerate(lat.ys):
        for j, x in enumerate(lat.xs):
            cv2.circle(vis, (int(round(x)), int(round(y))), max(1, int(round(lat.radius))),
                       (0, 0, 220), 1)
            cv2.putText(vis, f"{i}", (int(round(x)) - 4, int(round(y)) + 4),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.35, (180, 0, 0), 1, cv2.LINE_AA)
    _save("06_lattice.png", vis)

    # 07: bản đồ nhiệt điểm
    _save("07_scores.png", _score_heatmap(scores, result["threshold"], result["digits"]))

    # 08: ảnh kết quả annotated
    _save("08_annotated.png", annotate(img_bgr, result, cfg))
    return paths
