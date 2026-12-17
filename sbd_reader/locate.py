"""Phần (c): dò và cắt vùng số báo danh trên ảnh toàn trang (A4 dọc).

Cách làm:
1. Chuẩn hóa ánh sáng toàn trang, tính độ tối tương đối c so với giấy.
2. Lọc cấu trúc "đường kẻ dài": mở hình thái với kernel ngang (1 x L) và dọc (L x 1)
   với L lớn hơn nhiều so với đường kính bong bóng -> chỉ còn mạng đường kẻ của các bảng,
   loại bỏ bong bóng rời, chữ, nhiễu.
3. Gom thành phần liên thông -> các khung bảng ứng viên (không phải cả trang).
4. Với từng ứng viên: cắt vùng ảnh kèm lề và thử định vị lưới 6x10 (prepare_region).
   Chấm điểm ứng viên theo: độ khớp lưới + độ tương phản đường kẻ + ưu tiên nửa trên trang.
5. Trả về ảnh vùng SBD đã cắt và thông tin ánh xạ về tọa độ trang gốc.
"""

import math

import cv2
import numpy as np

from .config import Config
from .digits import classify, score_cells
from .errors import GridNotFoundError
from .grid import compute_norm, prepare_region
from .preprocess import to_gray


def _line_map(norm: np.ndarray, paper: float, cfg: Config) -> np.ndarray:
    """Bản đồ 'độ mạnh đường kẻ dài' trên toàn trang."""
    h, w = norm.shape[:2]
    c = np.clip(paper - norm, 0.0, 0.6).astype(np.float32)
    cs = cv2.GaussianBlur(c, (0, 0), 1.0)
    L = int(max(cfg.page_line_len_min, round(cfg.page_line_len_factor * min(h, w))))
    oh = cv2.morphologyEx(cs, cv2.MORPH_OPEN,
                          cv2.getStructuringElement(cv2.MORPH_RECT, (L, 1)))
    ov = cv2.morphologyEx(cs, cv2.MORPH_OPEN,
                          cv2.getStructuringElement(cv2.MORPH_RECT, (1, L)))
    return np.clip(oh + ov, 0.0, None)


def _split_by_gutters(raw_mask: np.ndarray, box, min_w: int) -> list:
    """Tách một khung bảng rộng tại các "rãnh" trống theo chiều dọc.

    Trên ảnh thật (có lề, bị xoay, nén JPEG), khung SBD và khung "Mã đề" hoặc bảng thông tin
    bên cạnh đôi khi dính thành một thành phần liên thông. Rãnh trống giữa các bảng (cột gần
    như không có đường kẻ) cho phép tách lại thành từng bảng riêng để định vị lưới SBD.
    """
    x, y, bw, bh = box
    sub = raw_mask[y:y + bh, x:x + bw]
    col = sub.sum(axis=0).astype(np.float64)
    nz = col[col > 0]
    if nz.size == 0:
        return [box]
    low = col <= 0.30 * float(np.median(nz))
    min_gap = max(3, int(round(0.012 * bw)))   # rãnh hẹp 4–5 px vẫn đủ để tách (ảnh xoay/nhòe làm rãnh co lại)
    segs = []
    start = 0
    i = 0
    while i < bw:
        if low[i]:
            j = i
            while j < bw and low[j]:
                j += 1
            if j - i >= min_gap:
                if i > start:
                    segs.append((start, i))
                start = j
            i = j
        else:
            i += 1
    if start < bw:
        segs.append((start, bw))
    parts = [(x + a, y, b - a, bh) for a, b in segs if (b - a) >= min_w]
    if len(parts) <= 1 and (len(parts) == 0 or parts[0][2] >= bw):
        return [box]
    # Trả về các phần đã tách kèm khung gốc làm phương án dự phòng
    return parts + [box]


def _candidate_tables(line_map: np.ndarray, cfg: Config) -> list:
    """Tìm các khung bảng ứng viên (bbox) từ bản đồ đường kẻ (có tách khung dính nhau)."""
    h, w = line_map.shape[:2]
    pos = line_map[line_map > 0.01]
    if pos.size < 200:
        return []
    thr = max(0.012, 0.35 * float(np.percentile(pos, 90)))
    raw = (line_map > thr).astype(np.uint8)
    bin_img = cv2.dilate(raw * 255, np.ones((3, 3), np.uint8))
    n, _labels, stats, _cents = cv2.connectedComponentsWithStats(bin_img, 8)
    min_w = int(round(cfg.page_min_width_ratio * w))
    out = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if bw < min_w or bh < cfg.page_min_height_ratio * h:
            continue
        if bw > 0.97 * w and bh > 0.97 * h:
            continue
        out.extend(_split_by_gutters(raw, (int(x), int(y), int(bw), int(bh)), min_w))
    return out


def locate_sbd_region(img: np.ndarray, cfg: Config, max_area_ratio: float | None = None):
    """Dò lưới SBD 6x10 trên ảnh toàn trang và cắt vùng SBD.

    max_area_ratio: nếu khác None, bỏ qua các khung bảng chiếm >= tỉ lệ này diện tích ảnh
                    (chế độ auto: ảnh mà "khung bảng" to gần bằng cả ảnh thì không phải
                    ảnh toàn trang – tránh tốn thời gian thử lưới trên ảnh vùng SBD).

    Trả về (crop BGR, meta dict, geom RegionGeometry):
        meta: bbox (x0,y0,x1,y1) trên trang gốc, corners_orig, offset, angle,
              support, spacing_cv, line_contrast, n_candidates.
        geom: hình học lưới đã định vị trên vùng cắt (tái sử dụng khi nhận diện, khỏi
              định vị lưới lần thứ hai).
    """
    if img is None:
        raise ValueError("Ảnh đầu vào là None")
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    gray = to_gray(img)
    h, w = gray.shape[:2]
    norm, paper, _k = compute_norm(gray, cfg)
    lmap = _line_map(norm, paper, cfg)
    cands = _candidate_tables(lmap, cfg)
    if not cands:
        raise GridNotFoundError(
            "Không phát hiện khung bảng nào trên trang (không đủ cấu trúc đường kẻ dài)")
    if max_area_ratio is not None:
        def _expanded_ratio(c):
            m = int(max(6, round(cfg.page_margin_factor * 0.25 * min(c[2], c[3]))))
            return (c[2] + 2 * m) * (c[3] + 2 * m) / float(w * h)

        cands = [c for c in cands if _expanded_ratio(c) < max_area_ratio]
        if not cands:
            raise GridNotFoundError(
                f"Không có khung bảng nào chiếm dưới {max_area_ratio:.0%} diện tích ảnh "
                "(ảnh có dáng vùng SBD chứ không phải ảnh toàn trang)")

    # Ưu tiên khung có dáng gần với lưới SBD (6 cột x 10 hàng, cao hơn rộng ~2,4 lần)
    # để thử trước; dừng sớm khi đã xác định được SBD.
    EXPECTED_ASPECT = 0.42

    def _aspect_rank(c):
        aspect = c[2] / float(max(1, c[3]))
        return abs(math.log(max(aspect, 1e-3) / EXPECTED_ASPECT))

    ordered = sorted(cands, key=_aspect_rank)
    best = None
    best_determined = None

    def _try_candidate(c, methods_seq):
        nonlocal best, best_determined
        x, y, bw, bh = c
        margin = int(max(6, round(cfg.page_margin_factor * 0.25 * min(bw, bh))))
        x0 = max(0, x - margin)
        y0 = max(0, y - margin)
        x1 = min(w, x + bw + margin)
        y1 = min(h, y + bh + margin)
        crop = img[y0:y1, x0:x1]
        cand_geom = None
        cand_cls = None
        cand_rank = None
        for mname in methods_seq:
            try:
                g = prepare_region(crop, cfg, methods=(mname,), check_span=False)
            except GridNotFoundError:
                continue
            sc, _ = score_cells(g, cfg)
            cc = classify(sc, cfg)
            rank = (1 if cc["sbd"] is not None else 0,
                    1 if cc["status"] != "undetermined" else 0,
                    float(np.median(sc)))
            if cand_rank is None or rank > cand_rank:
                cand_geom, cand_cls, cand_rank = g, cc, rank
            if cc["sbd"] is not None:
                break
        if cand_geom is None:
            return
        lat = cand_geom.lattice
        cy = (y0 + y1) / 2.0
        cx = (x0 + x1) / 2.0
        score = (lat.support / float(cfg.n_cols * cfg.n_rows)
                 + 0.20 * min(lat.line_contrast, 1.5)
                 - 2.0 * lat.spacing_cv)
        if cy < cfg.page_top_bias_y * h:
            score += cfg.page_top_bonus
        fill_ratio = (lat.xs[-1] - lat.xs[0] + lat.dx) * (lat.ys[-1] - lat.ys[0] + lat.dy) / float(bw * bh)
        score += 0.10 * min(fill_ratio, 1.5)
        if cand_cls["sbd"] is not None:
            score += 0.30
        cand = {"score": float(score), "crop": crop, "bbox": (x0, y0, x1, y1),
                "geom": cand_geom, "cx": cx, "cy": cy, "determined": cand_cls["sbd"] is not None}
        if best is None or cand["score"] > best["score"]:
            best = cand
        if cand["determined"]:
            best_determined = cand

    for c in ordered:
        _try_candidate(c, ("lines", "ringness"))
        if best_determined is not None:
            break
    if best is None:
        # Trường hợp hiếm: hai phương pháp trên không dựng được lưới nào -> thử contour
        for c in ordered:
            _try_candidate(c, ("contours",))
            if best_determined is not None:
                break
    if best_determined is not None and best is not None and best["score"] < best_determined["score"]:
        best = best_determined

    if best is None:
        raise GridNotFoundError(
            f"Đã xét {len(cands)} khung bảng nhưng không khung nào chứa lưới "
            f"{cfg.n_cols}x{cfg.n_rows} hợp lệ")

    x0, y0, x1, y1 = best["bbox"]
    geom = best["geom"]
    meta = {
        "bbox": [int(x0), int(y0), int(x1), int(y1)],
        "corners_orig": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
        "offset": [int(x0), int(y0)],
        "angle": float(geom.angle),
        "support": int(geom.lattice.support),
        "spacing_cv": round(float(geom.lattice.spacing_cv), 4),
        "line_contrast": round(float(geom.lattice.line_contrast), 4),
        "n_candidates": int(len(cands)),
        "score": round(float(best["score"]), 4),
    }
    return best["crop"], meta, geom
