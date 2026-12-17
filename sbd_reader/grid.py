"""Phần (a): định vị lưới 6x10 (tâm các ô) trên vùng ảnh số báo danh.

Hai phương pháp, ưu tiên phương pháp đường kẻ:

1. Phương pháp chính – phân tích hình chiếu (projection profile) + khớp lược đồ (comb):
   - Chuẩn hóa ánh sáng: norm = gray / nền ước lượng bằng phép đóng hình thái;
     độ tối tương đối so với giấy: c = clip(paper - norm).
   - Ước lượng góc nghiêng bằng cách quét góc và đo độ "sắc" của hình chiếu
     (tổng bình phương sai phân của profile dọc/ngang) -> xoay ảnh về thẳng.
   - Hình chiếu dọc V(x) = trung bình c theo cột, ngang H(y) = trung bình c theo hàng.
     Mạng đường kẻ tạo các đỉnh nhọn tuần hoàn: 7 đường dọc (6 cột) và 11 đường ngang
     (10 hàng). Khớp một "lược" n+1 vị trí cách đều o + k*T vào profile, chọn (o, T)
     tối đa hóa tổng độ tối tại các đường trừ tổng tại các trung điểm (vì trung điểm
     là tâm ô – nơi vòng bong bóng chỉ tối hơn giấy chút ít, còn đường kẻ tối hơn rõ rệt).
   - Tâm ô = trung điểm hai đường kẻ liền kề.

2. Phương pháp dự phòng – contour bong bóng (khi ảnh không có đường kẻ rõ):
   phát hiện contour tròn trên nhiều ngưỡng, khử trùng, gom cụm tâm theo hàng/cột
   và nội suy lưới lý tưởng 6x10.
"""

from dataclasses import dataclass
import math

import cv2
import numpy as np

from .config import Config
from .errors import GridNotFoundError
from .preprocess import normalize_illumination, to_gray, upscale


@dataclass
class Blob:
    """Một ứng viên bong bóng (contour tròn)."""
    x: float
    y: float
    d: float
    area: float
    circ: float
    aspect: float


@dataclass
class Lattice:
    """Lưới lý tưởng n_cols x n_rows."""
    xs: list          # tâm các cột
    ys: list          # tâm các hàng
    angle: float      # góc nghiêng ước lượng (độ)
    radius: float     # bán kính bong bóng ước lượng
    dx: float         # khoảng cách cột
    dy: float         # khoảng cách hàng
    support: int      # số ô có bằng chứng bong bóng (vòng tối hơn giấy)
    n_blobs: int      # số bong bóng/ứng viên dùng để fit
    spacing_cv: float # hệ số biến thiên khoảng cách
    method: str = "lines"          # "lines" | "contours"
    line_contrast: float = 0.0     # độ tương phản đường kẻ so với nền (0..1+)


@dataclass
class RegionGeometry:
    """Hình học vùng SBD sau khi định vị lưới."""
    warped: np.ndarray      # ảnh xám đã hiệu chỉnh nghiêng (độ phân giải chấm điểm)
    binary: np.ndarray      # ảnh nhị phân minh họa
    norm: np.ndarray        # ảnh chuẩn hóa ánh sáng
    M: np.ndarray           # affine 2x3: ảnh gốc -> ảnh warped (đã gồm upscale nội bộ)
    scale: float            # hệ số phóng to nội bộ so với ảnh gốc
    lattice: Lattice
    angle: float            # tổng góc đã hiệu chỉnh
    blobs: list             # Blob (chế độ contour) / rỗng (chế độ đường kẻ)
    orig_size: tuple        # (rộng, cao) ảnh gốc
    paper: float            # mức sáng giấy trên ảnh warped
    thresholds: list        # các ngưỡng đã dùng (chế độ contour)
    ring_scores: np.ndarray = None   # điểm bằng chứng vòng bong bóng từng ô (n_rows x n_cols)


# ============================================================================
# Tiện ích 1 chiều
# ============================================================================

def _smooth1d(p: np.ndarray, sigma: float) -> np.ndarray:
    """Làm trơn tín hiệu 1 chiều bằng kernel Gauss."""
    r = int(max(1, round(3.0 * sigma)))
    x = np.arange(-r, r + 1, dtype=np.float64)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    k /= k.sum()
    return np.convolve(np.asarray(p, dtype=np.float64), k, mode="same")


def _compose(M2: np.ndarray, M1: np.ndarray) -> np.ndarray:
    """Hợp thành hai ma trận affine 2x3: kết quả = M2 o M1."""
    A = np.vstack([M2, [0.0, 0.0, 1.0]])
    B = np.vstack([M1, [0.0, 0.0, 1.0]])
    return (A @ B)[:2]


def _apply_affine(M: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """Áp dụng ma trận affine 2x3 lên mảng điểm Nx2."""
    if len(pts) == 0:
        return pts
    ones = np.ones((len(pts), 1), dtype=np.float64)
    return np.hstack([pts.astype(np.float64), ones]) @ M.astype(np.float64).T


def deskew(gray: np.ndarray, angle: float, border: int = 255):
    """Xoay ảnh theo góc `angle` (độ) quanh tâm để đưa lưới về phương ngang/dọc."""
    h, w = gray.shape[:2]
    M = cv2.getRotationMatrix2D(((w - 1) / 2.0, (h - 1) / 2.0), angle, 1.0)
    warped = cv2.warpAffine(gray, M, (w, h), flags=cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=border)
    return warped, M


# ============================================================================
# Chuẩn hóa ánh sáng
# ============================================================================

def _kernel_size_for(h: int, w: int) -> int:
    k = max(15, int(round(0.16 * min(h, w))))
    if k % 2 == 0:
        k += 1
    return k


def compute_norm(gray: np.ndarray, cfg: Config):
    """Chuẩn hóa ánh sáng, trả về (norm, paper, k). paper = mức sáng giấy ước lượng."""
    h, w = gray.shape[:2]
    k = _kernel_size_for(h, w)
    norm, _bg = normalize_illumination(gray, k)
    paper = float(np.percentile(norm, 75))
    return norm, paper, k


# ============================================================================
# Phương pháp 1: hình chiếu + khớp lược đồ
# ============================================================================

def _profile_angle(c: np.ndarray, coarse: float = 0.5, fine: float = 0.1,
                   rng: float = 6.0) -> float:
    """Ước lượng góc nghiêng: góc làm hình chiếu dọc/ngang "sắc" nhất.

    Ảnh lớn được thu nhỏ trước khi quét góc cho nhanh (góc không đổi theo tỉ lệ).
    """
    h, w = c.shape
    s = 1.0
    if max(h, w) > 360:
        s = 360.0 / max(h, w)
        c = cv2.resize(c, (max(16, int(round(w * s))), max(16, int(round(h * s)))),
                       interpolation=cv2.INTER_AREA)
        h, w = c.shape

    def metric(a: float) -> float:
        M = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), a, 1.0)
        r = cv2.warpAffine(c, M, (w, h), flags=cv2.INTER_LINEAR, borderValue=0)
        vx = r.mean(axis=0)
        hy = r.mean(axis=1)
        return float(np.sum(np.diff(vx) ** 2) + np.sum(np.diff(hy) ** 2))

    best_a, best_v = 0.0, -1.0
    for a in np.arange(-rng, rng + 1e-9, coarse):
        v = metric(float(a))
        if v > best_v:
            best_v, best_a = v, float(a)
    lo, hi = best_a - coarse, best_a + coarse
    for a in np.arange(lo, hi + 1e-9, fine):
        v = metric(float(a))
        if v > best_v:
            best_v, best_a = v, float(a)
    return float(best_a)


def _comb_fit(p: np.ndarray, n_lines: int, T_min: float = 6.0):
    """Khớp lược n_lines vị trí cách đều o + k*T vào profile 1 chiều p.

    Trả về dict (pos, T, contrast, cv, line_med, mid_med, bg, p95) hoặc None.
    """
    L = len(p)
    ps = _smooth1d(p, 1.2)
    bg = float(np.median(ps))
    p95 = float(np.percentile(ps, 95))
    T_max = (L - 1) / float(n_lines - 1)
    if T_max <= T_min:
        return None
    idx = np.arange(L, dtype=np.float64)
    ks = np.arange(n_lines, dtype=np.float64)

    def eval_T(T: float):
        o_max = int(L - 1 - (n_lines - 1) * T)
        if o_max < 0:
            return None
        os_ = np.arange(o_max + 1, dtype=np.float64)[:, None]
        vals = np.interp(os_ + ks[None, :] * T, idx, ps)                 # (n_o, n_lines)
        mid = np.interp(os_ + (ks[None, :-1] + 0.5) * T, idx, ps)        # (n_o, n_lines-1)
        # Tổng độ tối tại các đường trừ trung điểm, cộng phạt mạnh vị trí yếu nhất:
        # lược đúng phải có MỌI đường kẻ đều nổi. Với ảnh thật có bảng "Mã đề" bên cạnh,
        # lược lệch pha trùm qua bảng Mã đề có tổng lớn hơn chút ít nhưng có một đường kẻ
        # rơi vào khoảng trống (giá trị ~0) -> bị phạt và thua lược SBD thật.
        score = vals.sum(axis=1) - mid.sum(axis=1) + 1.5 * vals.min(axis=1)
        i = int(np.argmax(score))
        return (float(score[i]), float(T), float(os_[i, 0]), vals[i], mid[i])

    # Quét thô rồi tinh chỉnh cục bộ (nhanh cả với ảnh lớn)
    step = max(0.2, T_max / 260.0)
    best = None
    for T in np.arange(T_min, T_max + 1e-9, step):
        r = eval_T(float(T))
        if r is not None and (best is None or r[0] > best[0]):
            best = r
    if best is None:
        return None
    T0 = best[1]
    fine_step = min(0.1, step / 4.0)
    for T in np.arange(max(T_min, T0 - step), min(T_max, T0 + step) + 1e-9, fine_step):
        r = eval_T(float(T))
        if r is not None and r[0] > best[0]:
            best = r
    _s, T, o, vals, mid = best
    # Tinh chỉnh từng đường kẻ về trọng tâm độ tối cục bộ
    pos = o + ks * T
    refined = []
    for pk in pos:
        lo = int(max(0, math.floor(pk - T / 4.0)))
        hi = int(min(L - 1, math.ceil(pk + T / 4.0)))
        seg = np.clip(ps[lo:hi + 1] - bg, 0.0, None)
        if seg.sum() <= 1e-9:
            refined.append(float(pk))
        else:
            refined.append(float((np.arange(lo, hi + 1) * seg).sum() / seg.sum()))
    refined = np.array(refined)
    diffs = np.diff(refined)
    T_ref = float(np.mean(diffs))
    contrast = (float(np.median(vals)) - bg) / max(p95 - bg, 1e-6)
    cv = float(np.std(diffs) / max(T_ref, 1e-9))
    min_prom = (float(np.min(vals)) - bg) / max(p95 - bg, 1e-6)
    return {"pos": refined, "T": T_ref, "contrast": float(contrast), "cv": cv,
            "line_med": float(np.median(vals)), "mid_med": float(np.median(mid)),
            "bg": bg, "p95": p95, "min_prom": float(min_prom)}


def _ring_scores(norm: np.ndarray, paper: float, xs, ys, R: float) -> np.ndarray:
    """Điểm bằng chứng vòng bong bóng: độ tối trung bình trên vành khuyên [0.78R, 1.18R]."""
    c = np.clip(paper - norm, 0.0, 0.6)
    h, w = c.shape
    out = np.zeros((len(ys), len(xs)), dtype=np.float64)
    r_out = 1.18 * R
    for i, cy in enumerate(ys):
        for j, cx in enumerate(xs):
            x0 = max(0, int(math.floor(cx - r_out)))
            x1 = min(w, int(math.ceil(cx + r_out)) + 1)
            y0 = max(0, int(math.floor(cy - r_out)))
            y1 = min(h, int(math.ceil(cy + r_out)) + 1)
            if x1 <= x0 or y1 <= y0:
                continue
            yy, xx = np.mgrid[y0:y1, x0:x1]
            d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
            m = (d >= 0.78 * R) & (d <= r_out)
            if m.any():
                out[i, j] = float(c[y0:y1, x0:x1][m].mean())
    return out


def _tophat1d(p: np.ndarray, W: int) -> np.ndarray:
    """Khử nền 1 chiều (top-hat hình thái): giữ lại các đỉnh nhọn như đường kẻ."""
    ps = _smooth1d(p, 1.2).astype(np.float32).reshape(1, -1)
    W = max(3, int(W) | 1)
    ker = np.ones((1, W), dtype=np.float32)
    er = cv2.erode(ps, ker, borderType=cv2.BORDER_REPLICATE)
    op = cv2.dilate(er, ker, borderType=cv2.BORDER_REPLICATE)
    return np.clip(ps - op, 0.0, None).ravel()


def _line_profiles(norm: np.ndarray, paper: float):
    """Tính hình chiếu dọc V(x) và ngang H(y) chỉ giữ cấu trúc đường kẻ dài.

    Bước 1: c = paper - norm (độ tối tương đối so với giấy), làm trơn nhẹ.
    Bước 2: mở hình thái với kernel ngang (1 x Lh) / dọc (Lv x 1): chỉ đoạn thẳng
            dài hơn L mới tồn tại -> loại vòng bong bóng, chữ số, blob tô.
    Bước 3: lấy trung bình theo trục vuông góc rồi khử nền bằng top-hat 1 chiều.
    """
    h, w = norm.shape[:2]
    c = np.clip(paper - norm, 0.0, 0.6).astype(np.float32)
    cs = cv2.GaussianBlur(c, (0, 0), 1.0)
    Lh = max(9, int(0.22 * w))
    Lv = max(9, int(0.22 * h))
    opened_h = cv2.morphologyEx(cs, cv2.MORPH_OPEN,
                                cv2.getStructuringElement(cv2.MORPH_RECT, (Lh, 1)))
    opened_v = cv2.morphologyEx(cs, cv2.MORPH_OPEN,
                                cv2.getStructuringElement(cv2.MORPH_RECT, (1, Lv)))
    return opened_v.mean(axis=0), opened_h.mean(axis=1)


def fit_lattice_lines(norm: np.ndarray, paper: float, cfg: Config):
    """Fit lưới từ mạng đường kẻ bằng hình chiếu + lược đồ. Trả về (Lattice, ring_scores) hoặc None."""
    vx, hy = _line_profiles(norm, paper)
    pv = _tophat1d(vx, 0.55 * len(vx) / float(cfg.n_cols + 1))
    ph = _tophat1d(hy, 0.55 * len(hy) / float(cfg.n_rows + 1))
    rv = _comb_fit(pv, cfg.n_cols + 1, T_min=cfg.comb_T_min)
    rh = _comb_fit(ph, cfg.n_rows + 1, T_min=cfg.comb_T_min)
    if rv is None or rh is None:
        return None
    # Đường kẻ phải nổi bật rõ so với nền và tâm ô (vòng bong bóng)
    for r in (rv, rh):
        if r["contrast"] < cfg.line_contrast_min:
            return None
        if r["cv"] > cfg.spacing_cv_max:
            return None
        if r["line_med"] <= r["mid_med"] * 1.05:
            return None
    xs = [(rv["pos"][k] + rv["pos"][k + 1]) / 2.0 for k in range(cfg.n_cols)]
    ys = [(rh["pos"][k] + rh["pos"][k + 1]) / 2.0 for k in range(cfg.n_rows)]
    dx = float(np.mean(np.diff(xs)))
    dy = float(np.mean(np.diff(ys)))
    if dx <= 0 or dy <= 0:
        return None
    # Tỉ lệ ô hợp lệ: lưới SBD 6x10 có ô gần vuông (đo trên 160 ảnh: dx/dy trong 0,66–1,02).
    # Lưới "nửa chu kỳ" trùm qua bảng Mã đề 3 cột (dx ≈ dy/3) hoặc lưới gấp đôi chu kỳ
    # (dx ≈ 2·dx thật) đều bị loại ở đây.
    aspect = dx / dy
    if not (cfg.lines_aspect_min <= aspect <= cfg.lines_aspect_max):
        return None
    R = 0.30 * min(dx, dy)
    rs = _ring_scores(norm, paper, xs, ys, R)
    support = int(np.sum(rs > cfg.ring_evidence_min))
    cv_x = float(np.std(np.diff(xs)) / np.mean(np.diff(xs)))
    cv_y = float(np.std(np.diff(ys)) / np.mean(np.diff(ys)))
    lat = Lattice(xs=[float(v) for v in xs], ys=[float(v) for v in ys], angle=0.0,
                  radius=float(R), dx=dx, dy=dy, support=support, n_blobs=0,
                  spacing_cv=float(max(cv_x, cv_y)), method="lines",
                  line_contrast=float(min(rv["contrast"], rh["contrast"])))
    return lat, rs


# ============================================================================
# Phương pháp 2 (dự phòng): contour bong bóng
# ============================================================================

def contours_to_blobs(norm: np.ndarray, thr: float, cfg: Config, strict: bool = True):
    """Tìm contour tròn ứng viên bong bóng với ngưỡng `thr` (bỏ contour lỗ)."""
    binary = ((norm < thr).astype(np.uint8)) * 255
    contours, hier = cv2.findContours(binary, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    blobs: list[Blob] = []
    if hier is None:
        return blobs, binary
    hier = hier[0]
    h, w = norm.shape[:2]
    max_area = 0.25 * h * w
    for i, cnt in enumerate(contours):
        if hier[i][3] != -1:
            continue
        area = cv2.contourArea(cnt)
        if area < 9.0 or area > max_area:
            continue
        per = cv2.arcLength(cnt, True)
        if per <= 0:
            continue
        circ = 4.0 * math.pi * area / (per * per)
        x, y, bw, bh = cv2.boundingRect(cnt)
        if bw == 0 or bh == 0:
            continue
        aspect = bw / float(bh)
        if strict:
            if circ < cfg.circularity_min or not (cfg.aspect_min <= aspect <= cfg.aspect_max):
                continue
        else:
            if circ < 0.45 or not (0.45 <= aspect <= 2.2):
                continue
        m = cv2.moments(cnt)
        if m["m00"] <= 0:
            continue
        d = 2.0 * math.sqrt(area / math.pi)
        blobs.append(Blob(x=float(m["m10"] / m["m00"]), y=float(m["m01"] / m["m00"]),
                          d=float(d), area=float(area), circ=float(circ), aspect=float(aspect)))
    return blobs, binary


def nms_blobs(blobs: list, factor: float = 0.5) -> list:
    """Khử trùng ứng viên: giữ contour lớn nhất tại mỗi vị trí."""
    kept: list[Blob] = []
    for b in sorted(blobs, key=lambda b: (-b.d, -b.circ)):
        dup = False
        for k in kept:
            dx, dy = b.x - k.x, b.y - k.y
            if dx * dx + dy * dy < (factor * max(b.d, k.d)) ** 2:
                dup = True
                break
        if not dup:
            kept.append(b)
    return kept


def detect_candidates(gray: np.ndarray, cfg: Config, strict: bool = True):
    """Phát hiện ứng viên bong bóng trên dải ngưỡng (paper - delta), gộp và khử trùng."""
    norm, paper, k = compute_norm(gray, cfg)
    pool: list[Blob] = []
    thr_info = []
    for delta in cfg.threshold_deltas:
        thr = paper - delta
        blobs, _binary = contours_to_blobs(norm, thr, cfg, strict=strict)
        thr_info.append({"delta": round(float(delta), 4), "thr": round(float(thr), 4),
                         "n_blobs": len(blobs)})
        pool.extend(blobs)
    pooled = nms_blobs(pool, cfg.nms_factor)
    return pooled, norm, paper, k, thr_info


def estimate_bubble_diameter(blobs: list) -> float:
    """Ước lượng đường kính bong bóng: trung vị các blob lớn nhất (loại chữ số in nhỏ)."""
    if not blobs:
        return 0.0
    ds = np.array([b.d for b in blobs], dtype=np.float64)
    d_ref = float(np.percentile(ds, 95))
    big = ds[ds >= 0.6 * d_ref]
    return float(np.median(big)) if big.size else d_ref


def estimate_angle(pts: np.ndarray) -> float:
    """Ước lượng góc nghiêng từ vector tới lân cận gần nhất (modulo 90 độ)."""
    n = len(pts)
    if n < 3:
        return 0.0
    angles = []
    for i in range(n):
        d = pts - pts[i]
        dist2 = (d * d).sum(axis=1)
        dist2[i] = np.inf
        j = int(np.argmin(dist2))
        vx, vy = d[j]
        a = math.degrees(math.atan2(vy, vx)) % 90.0
        if a > 45.0:
            a -= 90.0
        angles.append(a)
    return float(np.median(angles))


def _cluster_1d(values, tol: float) -> list:
    """Gom cụm 1 chiều: các giá trị cách nhau <= tol thuộc cùng cụm."""
    v = np.sort(np.asarray(values, dtype=np.float64))
    if v.size == 0:
        return []
    clusters = [[v[0]]]
    for x in v[1:]:
        if x - clusters[-1][-1] <= tol:
            clusters[-1].append(x)
        else:
            clusters.append([x])
    return [float(np.mean(c)) for c in clusters]


def _regularize(centers, n: int, bounds=None) -> list:
    """Đưa danh sách tâm cụm về đúng n vị trí cách đều (nội suy thiếu, gộp thừa)."""
    c = sorted(float(x) for x in centers)
    if len(c) == 0:
        raise GridNotFoundError("Không có cụm tâm nào để fit lưới")
    if len(c) == 1:
        return c
    diffs = np.diff(c)
    base = float(np.min(diffs))
    if base <= 0:
        base = float(np.median(diffs))
    out = [c[0]]
    for i in range(1, len(c)):
        gap = c[i] - c[i - 1]
        k = max(1, int(round(gap / base)))
        for t in range(1, k):
            out.append(c[i - 1] + gap * t / k)
        out.append(c[i])
    guard = 0
    while len(out) < n and guard < 100:
        guard += 1
        if bounds is not None:
            if bounds - out[-1] < out[0]:
                out.insert(0, out[0] - base)
            else:
                out.append(out[-1] + base)
        else:
            out.append(out[-1] + base)
    while len(out) > n:
        d = np.diff(out)
        i = int(np.argmin(d))
        out[i] = (out[i] + out[i + 1]) / 2.0
        del out[i + 1]
    return out


def fit_lattice(pts: np.ndarray, diameters: np.ndarray, cfg: Config, bounds=None) -> Lattice:
    """Fit lưới lý tưởng n_cols x n_rows từ tọa độ tâm các bong bóng (phương pháp dự phòng)."""
    n_cols, n_rows = cfg.n_cols, cfg.n_rows
    pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    if len(pts) < 4:
        raise GridNotFoundError(f"Quá ít bong bóng để fit lưới ({len(pts)} bong bóng)")
    angle = estimate_angle(pts)
    a = math.radians(angle)
    ca, sa = math.cos(a), math.sin(a)
    rpts = np.column_stack([ca * pts[:, 0] + sa * pts[:, 1],
                            -sa * pts[:, 0] + ca * pts[:, 1]])
    nn = []
    for i in range(len(rpts)):
        d = rpts - rpts[i]
        dist = np.sqrt((d * d).sum(axis=1))
        dist[i] = np.inf
        nn.append(float(dist.min()))
    s_min = float(np.median(nn))
    tol = cfg.cluster_tol_factor * s_min
    xs = _regularize(_cluster_1d(rpts[:, 0], tol), n_cols,
                     bounds=bounds[0][1] if bounds else None)
    ys = _regularize(_cluster_1d(rpts[:, 1], tol), n_rows,
                     bounds=bounds[1][1] if bounds else None)
    dx = float(np.median(np.diff(xs))) if len(xs) > 1 else s_min
    dy = float(np.median(np.diff(ys))) if len(ys) > 1 else s_min
    if dx <= 0 or dy <= 0:
        raise GridNotFoundError("Khoảng cách lưới không hợp lệ")
    cv_x = float(np.std(np.diff(xs)) / np.mean(np.diff(xs))) if len(xs) > 2 else 0.0
    cv_y = float(np.std(np.diff(ys)) / np.mean(np.diff(ys))) if len(ys) > 2 else 0.0
    tol_match = 0.35 * min(dx, dy)
    matched_d = []
    support = 0
    for y in ys:
        for x in xs:
            d = np.sqrt((pts[:, 0] - x) ** 2 + (pts[:, 1] - y) ** 2)
            j = int(np.argmin(d))
            if d[j] <= tol_match:
                support += 1
                matched_d.append(float(diameters[j]))
    radius = float(np.percentile(matched_d, 70) / 2.0) if matched_d else 0.30 * min(dx, dy)
    return Lattice(xs=[float(v) for v in xs], ys=[float(v) for v in ys], angle=float(angle),
                   radius=radius, dx=dx, dy=dy, support=int(support),
                   n_blobs=int(len(pts)), spacing_cv=float(max(cv_x, cv_y)), method="contours")


# ============================================================================
# Ghép các bước cho vùng SBD
# ============================================================================

def _prepare_by_lines(gray: np.ndarray, cfg: Config) -> RegionGeometry:
    """Định vị lưới bằng hình chiếu + lược đồ đường kẻ."""
    orig_h, orig_w = gray.shape[:2]
    norm, paper, _k = compute_norm(gray, cfg)
    c = np.clip(paper - norm, 0.0, 0.6).astype(np.float32)

    a1 = _profile_angle(c, coarse=0.5, fine=0.1, rng=6.0)
    warped = gray
    M_acc = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    angle_acc = 0.0
    if abs(a1) >= 0.10:
        warped, M1 = deskew(gray, a1)
        M_acc = _compose(M1, M_acc)
        angle_acc += a1

    # Tinh chỉnh góc trên ảnh đã xoay
    norm_w, paper_w, _k2 = compute_norm(warped, cfg)
    c_w = np.clip(paper_w - norm_w, 0.0, 0.6).astype(np.float32)
    a2 = _profile_angle(c_w, coarse=0.2, fine=0.05, rng=0.8)
    if abs(a2) >= 0.08:
        warped, M2 = deskew(warped, a2)
        M_acc = _compose(M2, M_acc)
        angle_acc += a2
        norm_w, paper_w, _k2 = compute_norm(warped, cfg)

    fit = fit_lattice_lines(norm_w, paper_w, cfg)
    if fit is None:
        raise GridNotFoundError(
            "Không tìm thấy mạng đường kẻ tạo lưới "
            f"{cfg.n_cols}x{cfg.n_rows} hợp lệ trên vùng ảnh")
    lat, rs = fit

    # Nếu ô quá nhỏ (khoảng cách < min_cell_spacing) thì phóng to để chấm điểm chính xác hơn
    scale_up = 1.0
    min_sp = min(lat.dx, lat.dy)
    if min_sp < cfg.min_cell_spacing:
        k_up = int(np.clip(math.ceil(cfg.min_cell_spacing / min_sp), 2, cfg.max_upscale))
        warped = upscale(warped, k_up)
        S = np.array([[float(k_up), 0.0, 0.0], [0.0, float(k_up), 0.0]])
        M_acc = _compose(S, M_acc)
        scale_up = float(k_up)
        lat.xs = [x * k_up for x in lat.xs]
        lat.ys = [y * k_up for y in lat.ys]
        lat.dx *= k_up
        lat.dy *= k_up
        lat.radius *= k_up
        norm_w, paper_w, _k3 = compute_norm(warped, cfg)
        rs = _ring_scores(norm_w, paper_w, lat.xs, lat.ys, lat.radius)
        lat.support = int(np.sum(rs > cfg.ring_evidence_min))

    thr_show = paper_w - float(np.median(cfg.threshold_deltas))
    binary = ((norm_w < thr_show).astype(np.uint8)) * 255
    return RegionGeometry(warped=warped, binary=binary, norm=norm_w, M=M_acc, scale=scale_up,
                          lattice=lat, angle=float(angle_acc), blobs=[],
                          orig_size=(orig_w, orig_h), paper=float(paper_w),
                          thresholds=[paper_w - float(d) for d in cfg.threshold_deltas],
                          ring_scores=rs)


def _ringness_map(cs: np.ndarray, r: float) -> np.ndarray:
    """Bản đồ phản hồi "vòng bong bóng": trung bình độ tối trên vành khuyên [0.75r, 1.20r]
    trừ trung bình trên vành ngoài [1.35r, 1.75r]. Đạt cực đại tại tâm bong bóng."""
    k = int(np.ceil(1.75 * r))
    yy, xx = np.mgrid[-k:k + 1, -k:k + 1]
    d = np.sqrt(xx * xx + yy * yy)
    ann = ((d >= 0.75 * r) & (d <= 1.20 * r)).astype(np.float32)
    ann /= max(float(ann.sum()), 1.0)
    out = ((d >= 1.35 * r) & (d <= 1.75 * r)).astype(np.float32)
    out /= max(float(out.sum()), 1.0)
    return cv2.filter2D(cs, cv2.CV_32F, ann - out, borderType=cv2.BORDER_REPLICATE)


def _comb_centers(p: np.ndarray, n: int, T_min: float = 6.0, topk: int = 6) -> list:
    """Tìm n vị trí cách đều (tâm hàng/cột) tối đa hóa tổng profile p.

    Điểm của một chu kỳ T và pha o = tổng p tại n vị trí cộng phạt vị trí yếu nhất
    (0.5 * min) để tránh lược "vét" vài đỉnh mạnh còn các vị trí khác rơi vào nền.
    Trả về tối đa topk ứng viên khác nhau về chu kỳ/pha (đã khử trùng).
    """
    L = len(p)
    ps = _smooth1d(p, 1.2)
    bg = float(np.median(ps))
    p95 = float(np.percentile(ps, 95))
    T_max = (L - 1) / float(n - 1) if n > 1 else float(L)
    if T_max <= T_min:
        return []
    idx = np.arange(L, dtype=np.float64)
    ks = np.arange(n, dtype=np.float64)
    cands = []
    for T in np.arange(max(T_min, 0.10 * T_max), T_max + 1e-9, 0.2):
        o_max = int(L - 1 - (n - 1) * T)
        if o_max < 0:
            continue
        os_ = np.arange(o_max + 1, dtype=np.float64)[:, None]
        vals = np.interp(os_ + ks[None, :] * T, idx, ps)
        score = vals.sum(axis=1) + 0.5 * vals.min(axis=1)
        i = int(np.argmax(score))
        cands.append((float(score[i]), float(T), float(os_[i, 0]), vals[i]))
    cands.sort(key=lambda r: -r[0])
    kept = []
    for r in cands:
        if any(abs(r[1] - k[1]) <= 0.10 * k[1] and abs(r[2] - k[2]) <= 0.4 * k[1] for k in kept):
            continue
        kept.append(r)
        if len(kept) >= topk:
            break
    out = []
    for S, T, o, vals in kept:
        out.append({"T": T, "pos": o + ks * T, "S": S,
                    "contrast": (float(np.median(vals)) - bg) / max(p95 - bg, 1e-6)})
    return out


def _refine_ring_lattice(rmap: np.ndarray, xs, ys, iters: int = 4):
    """Tinh chỉnh vị trí 6 tâm cột / 10 tâm hàng để tổng phản hồi vòng tại các tâm đạt cực đại.

    Mỗi lượt: cố định các hàng, trượt từng cột trong ±0,45 chu kỳ để cực đại hóa tổng rmap
    dọc theo cột (nội suy parabol quanh đỉnh), rồi khớp đường thẳng bình phương tối thiểu
    qua các vị trí cột; làm tương tự cho các hàng. Lặp vài lượt để hội tụ – nhờ đó lưới
    không bị trôi tích lũy khi chu kỳ ước lượng ban đầu lệch nhẹ (ảnh mờ/nhỏ).
    """
    h, w = rmap.shape
    xs = np.asarray(xs, dtype=np.float64)
    ys = np.asarray(ys, dtype=np.float64)
    kx = np.arange(len(xs), dtype=np.float64)
    ky = np.arange(len(ys), dtype=np.float64)

    def _snap(centers, other_idx, axis_len, along_rows):
        period = float(np.mean(np.diff(centers)))
        new = []
        for c in centers:
            lo = max(1, int(math.floor(c - 0.45 * period)))
            hi = min(axis_len - 2, int(math.ceil(c + 0.45 * period)))
            if hi <= lo:
                new.append(float(c))
                continue
            if along_rows:
                vals = rmap[np.ix_(other_idx, np.arange(lo, hi + 1))].sum(axis=0)
            else:
                vals = rmap[np.ix_(np.arange(lo, hi + 1), other_idx)].sum(axis=1)
            k = int(np.argmax(vals))
            pos = float(lo + k)
            if 0 < k < len(vals) - 1:
                a, b, c2 = float(vals[k - 1]), float(vals[k]), float(vals[k + 1])
                den = a - 2.0 * b + c2
                if abs(den) > 1e-9:
                    pos += 0.5 * (a - c2) / den
            new.append(pos)
        return np.asarray(new, dtype=np.float64)

    for _ in range(iters):
        yi = np.clip(np.round(ys).astype(int), 0, h - 1)
        nx = _snap(xs, yi, w, True)
        b, a = np.polyfit(kx, nx, 1)
        xs = a + kx * b
        xi = np.clip(np.round(xs).astype(int), 0, w - 1)
        ny = _snap(ys, xi, h, False)
        b, a = np.polyfit(ky, ny, 1)
        ys = a + ky * b
    return xs, ys


def _ring_lattice_evidence(rmap: np.ndarray, xs, ys):
    """Bằng chứng vòng của một lưới ứng viên: (weakest, med_center, med_mid) hoặc None.

    weakest   = giá trị nhỏ nhất trong các trung vị theo cột và theo hàng của rmap tại các
                tâm ô – mọi cột và mọi hàng đều phải có vòng bong bóng (lưới 6 cột "khớp"
                lên lưới 3 cột kiểu Mã đề sẽ có 3 cột trống -> weakest thấp và bị loại).
    med_center = trung vị rmap tại 60 tâm ô.
    med_mid    = trung vị rmap tại các điểm giữa hai tâm liền kề (nửa bước) – lưới đúng có
                tâm sáng hơn hẳn nửa bước.
    """
    h, w = rmap.shape
    xi = np.round(xs).astype(int)
    yi = np.round(ys).astype(int)
    if (xi < 0).any() or (xi >= w).any() or (yi < 0).any() or (yi >= h).any():
        return None
    C = rmap[np.ix_(yi, xi)]
    xm = np.clip(np.round((xs[:-1] + xs[1:]) / 2.0).astype(int), 0, w - 1)
    ym = np.clip(np.round((ys[:-1] + ys[1:]) / 2.0).astype(int), 0, h - 1)
    mid = np.concatenate([rmap[np.ix_(yi, xm)].ravel(), rmap[np.ix_(ym, xi)].ravel()])
    col_med = np.median(C, axis=0)
    row_med = np.median(C, axis=1)
    weakest = float(min(float(col_med.min()), float(row_med.min())))
    return weakest, float(np.median(C)), float(np.median(mid))


def _prepare_by_ringness(gray: np.ndarray, cfg: Config, check_span: bool = True) -> RegionGeometry:
    """Phương pháp dự phòng thứ hai: dò tâm bong bóng bằng bộ lọc vòng (ring matched filter).

    Dùng cho ảnh thật có đường kẻ rất mảnh/đứt nét (ảnh quét mờ, photocopy): thay vì dựa vào
    mạng đường kẻ, module tính bản đồ phản hồi vòng bong bóng theo nhiều bán kính, chiếu lên
    hai trục và khớp trực tiếp 6 tâm cột / 10 tâm hàng; phương án được chọn theo bằng chứng vòng.
    """
    orig_h, orig_w = gray.shape[:2]
    norm, paper, _k = compute_norm(gray, cfg)
    c = np.clip(paper - norm, 0.0, 0.6).astype(np.float32)

    warped = gray
    M_acc = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    angle_acc = 0.0
    a1 = _profile_angle(c, coarse=0.5, fine=0.1, rng=6.0)
    if abs(a1) >= 0.10:
        warped, M1 = deskew(gray, a1)
        M_acc = _compose(M1, M_acc)
        angle_acc += a1
        norm, paper, _k2 = compute_norm(warped, cfg)
        c = np.clip(paper - norm, 0.0, 0.6).astype(np.float32)

    h, w = warped.shape[:2]
    cs = cv2.GaussianBlur(c, (0, 0), 0.8)
    r_lo = max(3.0, 0.016 * min(h, w))
    r_hi = 0.075 * min(h, w)
    radii = []
    r = r_lo
    while r <= r_hi and len(radii) < 12:
        radii.append(r)
        r *= 1.18
    if not radii:
        raise GridNotFoundError("Ảnh quá nhỏ để dò vòng bong bóng")
    rmap = np.full((h, w), -1e9, dtype=np.float32)
    for r in radii:
        m = _ringness_map(cs, r)
        upd = m > rmap
        rmap[upd] = m[upd]
    # Cửa sổ top-hat phải NHỎ hơn bước cột/hàng thật, nếu không phép mở sẽ "ủi phẳng" cả chuỗi
    # đỉnh của lưới. Với ảnh vùng SBD có kèm bảng "Mã đề" (lưới chỉ chiếm ~40–50% bề rộng ảnh,
    # nhất là ảnh thu nhỏ còn ~160–180 px), bước cột thật ≈ 0,35·W/6 nên hệ số 0,55·W/6 sẽ lớn
    # hơn bước và làm mất lưới SBD; dùng 0,30 để cửa sổ luôn nhỏ hơn bước trong mọi trường hợp.
    prof_v = _tophat1d(rmap.sum(axis=0), max(5.0, cfg.ring_tophat_factor * w / float(cfg.n_cols)))
    prof_h = _tophat1d(rmap.sum(axis=1), max(5.0, cfg.ring_tophat_factor * h / float(cfg.n_rows)))
    # Giữ nhiều ứng viên (12 chu kỳ/pha mỗi trục): trên ảnh thật, các cột "Mã đề" có bong
    # bóng tô đậm cho phản hồi vòng rất mạnh nên vài ứng viên đầu thường rơi vào đó; lưới SBD
    # thật (vòng mờ hơn) có thể nằm ở ứng viên thứ 5–10. Việc chọn lọc do bằng chứng vòng
    # quyết định (mọi cột/hàng đều phải có vòng, tâm phải nổi hơn nửa bước).
    cand_v = _comb_centers(prof_v, cfg.n_cols, topk=12)
    cand_h = _comb_centers(prof_h, cfg.n_rows, topk=12)
    if not cand_v or not cand_h:
        raise GridNotFoundError("Không tìm thấy chuỗi tâm hàng/cột từ bản đồ vòng bong bóng")

    # Lọc nhanh theo bằng chứng thô (chưa tinh chỉnh) rồi chỉ tinh chỉnh các cặp tốt nhất:
    # tinh chỉnh là bước tốn thời gian nhất và chỉ làm thay đổi cục bộ vài pixel.
    pairs = []
    for rv in cand_v:
        for rh in cand_h:
            aspect = rv["T"] / rh["T"] if rh["T"] > 0 else 0.0
            if not (cfg.ring_aspect_min <= aspect <= cfg.ring_aspect_max):
                continue
            ev0 = _ring_lattice_evidence(rmap, rv["pos"], rh["pos"])
            raw = -1e9 if ev0 is None else (ev0[0] - ev0[2])
            pairs.append((raw, rv, rh))
    pairs.sort(key=lambda item: -item[0])

    best = None
    for _raw, rv, rh in pairs[:cfg.ring_refine_topk]:
        xs, ys = _refine_ring_lattice(rmap, rv["pos"], rh["pos"])
        ev = _ring_lattice_evidence(rmap, xs, ys)
        if ev is None:
            continue
        weakest, med_c, med_m = ev
        score = weakest - med_m
        if best is None or score > best[0]:
            best = (score, weakest, med_c, med_m, rv, rh, xs, ys)
    if best is None:
        raise GridNotFoundError(
            "Không tìm thấy chuỗi tâm hàng/cột hợp lệ (đúng chu kỳ, tỉ lệ ô) từ bản đồ vòng bong bóng")
    score, weakest, med_c, med_m, rv, rh, xs, ys = best
    if weakest < cfg.ring_fit_min_evidence or score < cfg.ring_fit_min_margin:
        raise GridNotFoundError(
            "Không đủ bằng chứng vòng bong bóng để định vị lưới "
            f"(cột/hàng yếu nhất: {weakest:.3f}, lợi thế so với nửa bước: {score:.3f})")
    dx = float(np.mean(np.diff(xs)))
    dy = float(np.mean(np.diff(ys)))
    if dx <= 0 or dy <= 0:
        raise GridNotFoundError("Chu kỳ lưới vòng bong bóng không hợp lệ")
    span_ratio = (6.0 * dx) * (10.0 * dy) / float(w * h)
    if check_span and span_ratio < cfg.ring_fit_min_span:
        raise GridNotFoundError(
            f"Lưới vòng bong bóng chỉ chiếm {span_ratio:.2f} diện tích ảnh (cần >= {cfg.ring_fit_min_span})")
    cv_x = float(np.std(np.diff(xs)) / np.mean(np.diff(xs)))
    cv_y = float(np.std(np.diff(ys)) / np.mean(np.diff(ys)))
    if max(cv_x, cv_y) > cfg.spacing_cv_max:
        raise GridNotFoundError("Khoảng cách tâm hàng/cột không đều (phương pháp vòng bong bóng)")
    R = 0.30 * min(dx, dy)
    rs = _ring_scores(norm, paper, list(xs), list(ys), R)
    support = int(np.sum(rs > cfg.ring_evidence_min))
    lat = Lattice(xs=[float(v) for v in xs], ys=[float(v) for v in ys], angle=0.0,
                  radius=float(R), dx=dx, dy=dy, support=support, n_blobs=0,
                  spacing_cv=float(max(cv_x, cv_y)), method="ringness",
                  line_contrast=float(min(rv["contrast"], rh["contrast"])))

    scale_up = 1.0
    min_sp = min(lat.dx, lat.dy)
    if min_sp < cfg.min_cell_spacing:
        k_up = int(np.clip(math.ceil(cfg.min_cell_spacing / min_sp), 2, cfg.max_upscale))
        warped = upscale(warped, k_up)
        S = np.array([[float(k_up), 0.0, 0.0], [0.0, float(k_up), 0.0]])
        M_acc = _compose(S, M_acc)
        scale_up = float(k_up)
        lat.xs = [x * k_up for x in lat.xs]
        lat.ys = [y * k_up for y in lat.ys]
        lat.dx *= k_up
        lat.dy *= k_up
        lat.radius *= k_up
    norm_w, paper_w, _k3 = compute_norm(warped, cfg)
    rs = _ring_scores(norm_w, paper_w, lat.xs, lat.ys, lat.radius)
    lat.support = int(np.sum(rs > cfg.ring_evidence_min))
    thr_show = paper_w - float(np.median(cfg.threshold_deltas))
    binary = ((norm_w < thr_show).astype(np.uint8)) * 255
    return RegionGeometry(warped=warped, binary=binary, norm=norm_w, M=M_acc, scale=scale_up,
                          lattice=lat, angle=float(angle_acc), blobs=[],
                          orig_size=(orig_w, orig_h), paper=float(paper_w),
                          thresholds=[paper_w - float(d) for d in cfg.threshold_deltas],
                          ring_scores=rs)


def _prepare_by_contours(gray: np.ndarray, cfg: Config) -> RegionGeometry:
    """Phương pháp dự phòng: định vị lưới từ contour bong bóng."""
    orig_h, orig_w = gray.shape[:2]
    # Thử trên ảnh gốc; nếu bong bóng quá nhỏ thì phóng to
    work = gray
    scale = 1.0
    pool, norm, paper, k, thr_info = detect_candidates(work, cfg, strict=True)
    d_est = estimate_bubble_diameter(pool)
    if d_est < cfg.min_bubble_diameter:
        factor = int(math.ceil(cfg.min_bubble_diameter / max(d_est, 1e-6))) if d_est > 0 else 3
        factor = int(np.clip(factor, 2, cfg.max_upscale))
        work = upscale(gray, factor)
        scale = float(factor)
        pool, norm, paper, k, thr_info = detect_candidates(work, cfg, strict=True)
        d_est = estimate_bubble_diameter(pool)

    blobs = [b for b in pool if cfg.diameter_ratio_min * d_est <= b.d <= cfg.diameter_ratio_max * d_est]
    if len(blobs) < 4:
        raise GridNotFoundError("Không phát hiện đủ bong bóng để fit lưới (phương pháp contour)")

    cur_gray = work
    cur_blobs = blobs
    cur_pts = np.array([[b.x, b.y] for b in blobs], dtype=np.float64)
    M_acc = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    angle_acc = 0.0
    for _ in range(4):
        a = estimate_angle(cur_pts)
        if abs(a) < 0.12:
            break
        cur_gray, M2 = deskew(cur_gray, a)
        cur_pts = _apply_affine(M2, cur_pts)
        cur_blobs = [Blob(x=float(p[0]), y=float(p[1]), d=b.d, area=b.area, circ=b.circ,
                          aspect=b.aspect) for b, p in zip(cur_blobs, cur_pts)]
        M_acc = _compose(M2, M_acc)
        angle_acc += a

    det_h, det_w = cur_gray.shape[:2]
    diameters = np.array([b.d for b in cur_blobs], dtype=np.float64)
    lat = fit_lattice(cur_pts, diameters, cfg, bounds=((0.0, float(det_w)), (0.0, float(det_h))))
    min_support = int(round(cfg.support_min_ratio * cfg.n_cols * cfg.n_rows))
    if lat.support < min_support:
        raise GridNotFoundError(
            f"Lưới {cfg.n_cols}x{cfg.n_rows} không đủ độ khớp: {lat.support}/"
            f"{cfg.n_cols * cfg.n_rows} ô (yêu cầu >= {min_support})")
    if lat.spacing_cv > cfg.spacing_cv_max:
        raise GridNotFoundError(f"Khoảng cách hàng/cột không đều (CV={lat.spacing_cv:.3f})")
    norm_w, paper_w, _k2 = compute_norm(cur_gray, cfg)
    thr_show = paper_w - float(np.median(cfg.threshold_deltas))
    binary = ((norm_w < thr_show).astype(np.uint8)) * 255
    rs = _ring_scores(norm_w, paper_w, lat.xs, lat.ys, lat.radius)
    if scale != 1.0:
        # đưa M_acc về ánh xạ ảnh gốc -> ảnh warped (gồm cả hệ số phóng to)
        M_acc = _compose(M_acc, np.array([[scale, 0.0, 0.0], [0.0, scale, 0.0]]))
    return RegionGeometry(warped=cur_gray, binary=binary, norm=norm_w, M=M_acc, scale=scale,
                          lattice=lat, angle=float(angle_acc), blobs=cur_blobs,
                          orig_size=(orig_w, orig_h), paper=float(paper_w),
                          thresholds=[paper_w - float(d) for d in cfg.threshold_deltas],
                          ring_scores=rs)


def prepare_region(gray: np.ndarray, cfg: Config, methods=("lines", "ringness", "contours"),
                   check_span: bool = True) -> RegionGeometry:
    """Định vị lưới 6x10 trên vùng SBD.

    methods: thứ tự các phương pháp được phép thử:
      - "lines"    : mạng đường kẻ + hình chiếu + khớp lược đồ (phương pháp chính)
      - "ringness" : bộ lọc vòng bong bóng (dự phòng khi đường kẻ quá mờ/đứt)
      - "contours" : contour bong bóng trên dải ngưỡng (dự phòng cuối)
    """
    gray = to_gray(gray)
    errors = {}
    for name in methods:
        try:
            if name == "lines":
                return _prepare_by_lines(gray, cfg)
            if name == "ringness":
                return _prepare_by_ringness(gray, cfg, check_span=check_span)
            if name == "contours":
                return _prepare_by_contours(gray, cfg)
            raise ValueError(f"Phương pháp định vị không hợp lệ: {name}")
        except GridNotFoundError as e:
            errors[name] = e.message
    detail = "; ".join(f"{k} thất bại ({v})" for k, v in errors.items())
    raise GridNotFoundError(
        f"Không định vị được lưới {cfg.n_cols}x{cfg.n_rows}: {detail}", details=errors)


def map_point_to_original(geom: RegionGeometry, x: float, y: float) -> tuple:
    """Đưa điểm từ hệ tọa độ ảnh warped về hệ tọa độ ảnh gốc."""
    Minv = cv2.invertAffineTransform(geom.M)
    p = _apply_affine(Minv, np.array([[x, y]], dtype=np.float64))[0]
    return float(p[0]), float(p[1])
