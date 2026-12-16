"""Sinh bộ dữ liệu kiểm thử tổng hợp có ground truth cho module sbd_reader.

Gồm 5 nhóm ảnh vùng SBD (region) và 1 nhóm ảnh A4 toàn trang (page):
  - variant   : ảnh mẫu gốc (SBD 000319) + biến đổi hình học/quang học
  - random_sbd: đổi ô tô để sinh SBD ngẫu nhiên (kể cả số 0 đứng đầu)
  - partial   : tô nhạt / tô không kín (~70% diện tích)
  - multi     : một cột tô 2 ô (ô đậm hơn là ô đúng) -> cảnh báo multi_mark
  - empty     : một cột không tô ô nào -> cảnh báo empty_column
  - page      : ảnh A4 dọc tổng hợp (tiêu đề + lưới SBD + lưới đáp án gây nhiễu)

Kết quả: tests/dataset/*.png và tests/dataset/labels.json
"""

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
ASSET = ROOT / "assets" / "sample_sbd.png"
OUT_DIR = ROOT / "tests" / "dataset"

# Hình học lưới trên ảnh mẫu (117 x 272): tâm ô (hàng i, cột j)
def cell_center(i: int, j: int) -> tuple:
    cx = int(15 + 17.5 * j + 0.5)
    cy = int(19 + 26.0 * i + 0.5)
    return cx, cy


HALF = 7                       # nửa kích thước patch quanh tâm bong bóng
BASE_FILLED = [(0, 0), (0, 1), (0, 2), (1, 4), (3, 3), (9, 5)]   # (hàng, cột 0-based)
BASE_SBD = "000319"


def _get_patch(img, cx, cy, half=HALF):
    return img[cy - half:cy + half + 1, cx - half:cx + half + 1].copy()


def _put_patch(img, cx, cy, patch, half=HALF):
    img[cy - half:cy + half + 1, cx - half:cx + half + 1] = patch


class TemplateBank:
    """Các mẫu patch: bong bóng trống theo từng hàng và blob tô thật từ ảnh mẫu."""

    def __init__(self, base: np.ndarray):
        self.base = base
        # bong bóng trống theo hàng: lấy ô trống đầu tiên của hàng đó trong ảnh mẫu
        self.empty_by_row = {}
        for i in range(10):
            for j in range(6):
                if (i, j) not in BASE_FILLED:
                    cx, cy = cell_center(i, j)
                    self.empty_by_row[i] = _get_patch(base, cx, cy)
                    break
        # blob tô thật: ô (0, 0)
        cx, cy = cell_center(0, 0)
        self.blob_patch = _get_patch(base, cx, cy).astype(np.float32)
        gray = cv2.cvtColor(self.blob_patch.astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32)
        paper = float(np.percentile(gray, 90))
        dark = float(gray.min())
        # mặt nạ mềm: 1 trong lòng blob, 0 ngoài
        mask = np.clip((paper - gray - 12.0) / max(paper - dark - 20.0, 1.0), 0.0, 1.0)
        mask = cv2.GaussianBlur(mask, (0, 0), 0.8)
        self.blob_mask = mask.astype(np.float32)


def make_filled_image(base: np.ndarray, bank: TemplateBank, fills: list) -> np.ndarray:
    """Sinh ảnh vùng SBD với danh sách ô tô `fills`.

    fills: list các tuple (row, col, strength, partial_angle_or_None)
    """
    img = base.copy()
    # 1) xóa các ô đang tô trong ảnh mẫu
    for (i, j) in BASE_FILLED:
        cx, cy = cell_center(i, j)
        _put_patch(img, cx, cy, bank.empty_by_row[i])
    # 2) dán blob tô vào các ô cần tô
    h, w = bank.blob_mask.shape
    yy, xx = np.mgrid[0:h, 0:w]
    dx = xx - (w - 1) / 2.0
    dy = yy - (h - 1) / 2.0
    R = (w - 1) / 2.0
    for (i, j, strength, partial_angle) in fills:
        cx, cy = cell_center(i, j)
        empty = bank.empty_by_row[i].astype(np.float32)
        mask = bank.blob_mask.copy()
        if partial_angle is not None:
            a = np.radians(partial_angle)
            # giữ lại ~70% diện tích đĩa: cắt bỏ phần có hình chiếu > 0.45R
            keep = (dx * np.cos(a) + dy * np.sin(a)) < 0.45 * R
            mask = mask * keep.astype(np.float32)
        new = empty + strength * mask[..., None] * (bank.blob_patch - empty)
        _put_patch(img, cx, cy, np.clip(new, 0, 255).astype(np.uint8))
    return img


# ----------------------------------------------------------------------------
# Các phép biến đổi ảnh
# ----------------------------------------------------------------------------

def pad_paper(img: np.ndarray, pad: int = 12) -> np.ndarray:
    return cv2.copyMakeBorder(img, pad, pad, pad, pad, cv2.BORDER_REPLICATE)


def rotate_img(img: np.ndarray, angle: float, border=(246, 243, 240)) -> np.ndarray:
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=border)


def scale_img(img: np.ndarray, s: float) -> np.ndarray:
    if abs(s - 1.0) < 1e-3:
        return img
    h, w = img.shape[:2]
    interp = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
    return cv2.resize(img, (max(8, int(round(w * s))), max(8, int(round(h * s)))), interpolation=interp)


def lighting_gradient(img: np.ndarray, g: float) -> np.ndarray:
    if abs(g) < 1e-3:
        return img
    h, w = img.shape[:2]
    ramp = (1.0 + g * (np.linspace(-0.5, 0.5, w)[None, :]))[..., None]
    return np.clip(img.astype(np.float32) * ramp, 0, 255).astype(np.uint8)


def gain_offset(img: np.ndarray, alpha: float, beta: float) -> np.ndarray:
    return np.clip(img.astype(np.float32) * alpha + beta, 0, 255).astype(np.uint8)


def add_noise(img: np.ndarray, rng, sigma: float) -> np.ndarray:
    if sigma <= 0:
        return img
    noise = rng.normal(0.0, sigma, img.shape).astype(np.float32)
    return np.clip(img.astype(np.float32) + noise, 0, 255).astype(np.uint8)


def blur_img(img: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0.05:
        return img
    return cv2.GaussianBlur(img, (0, 0), sigma)


def jpeg_roundtrip(img: np.ndarray, quality: int) -> np.ndarray:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    if not ok:
        return img
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)


def random_region_variant(img: np.ndarray, rng, strength: float = 1.0) -> tuple:
    """Áp dụng tổ hợp biến đổi ngẫu nhiên cho ảnh vùng SBD. Trả về (ảnh, params)."""
    p = {}
    base = pad_paper(img, 12)
    p["gradient"] = round(float(rng.uniform(-0.18, 0.18)), 3)
    base = lighting_gradient(base, p["gradient"])
    p["alpha"] = round(float(rng.uniform(0.88, 1.12)), 3)
    p["beta"] = round(float(rng.uniform(-14, 12)), 2)
    base = gain_offset(base, p["alpha"], p["beta"])
    p["blur"] = round(float(rng.uniform(0.0, 0.9)) * strength, 3)
    base = blur_img(base, p["blur"])
    p["noise"] = round(float(rng.uniform(0.0, 7.0)) * strength, 2)
    base = add_noise(base, rng, p["noise"])
    p["rotate"] = round(float(rng.uniform(-5.0, 5.0)) * strength, 2)
    base = rotate_img(base, p["rotate"])
    p["scale"] = round(float(rng.uniform(0.75, 1.6)), 3)
    base = scale_img(base, p["scale"])
    p["jpeg"] = int(rng.choice([50, 65, 80, 92, 0]))
    if p["jpeg"] > 0:
        base = jpeg_roundtrip(base, p["jpeg"])
    return base, p


# ----------------------------------------------------------------------------
# Sinh ảnh A4 toàn trang
# ----------------------------------------------------------------------------

def _draw_answer_grid(page: np.ndarray, rng) -> None:
    """Vẽ lưới đáp án A/B/C/D gây nhiễu (4 cột x 35 hàng bong bóng trống)."""
    x0 = int(rng.integers(640, 760))
    y0 = int(rng.integers(420, 560))
    dx, dy, r = 44, 36, 11
    rows, cols = 35, 4
    color = (110, 110, 110)
    for j in range(cols):
        cv2.putText(page, "ABCD"[j], (x0 + j * dx - 6, y0 - 22),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (60, 60, 60), 1, cv2.LINE_AA)
        for i in range(rows):
            cv2.circle(page, (x0 + j * dx, y0 + i * dy), r, color, 2, cv2.LINE_AA)


def make_page(rng, grid_img: np.ndarray, sbd: str) -> tuple:
    """Ghép ảnh vùng SBD vào trang A4 dọc tổng hợp và áp dụng biến đổi. Trả về (page, params)."""
    H, W = 1754, 1240
    page = np.full((H, W, 3), 250, np.uint8)
    # tiêu đề + nhãn (chữ ASCII mô phỏng tờ phiếu)
    cv2.putText(page, "PHIEU TRA LOI TRAC NGHIEM", (240, 130),
                cv2.FONT_HERSHEY_SIMPLEX, 1.1, (50, 50, 50), 2, cv2.LINE_AA)
    cv2.putText(page, "SO BAO DANH", (90, 330),
                cv2.FONT_HERSHEY_SIMPLEX, 0.85, (30, 30, 30), 2, cv2.LINE_AA)
    cv2.putText(page, "Thoi gian lam bai: 90 phut", (700, 130),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (70, 70, 70), 1, cv2.LINE_AA)

    # lưới SBD: phóng to ảnh vùng SBD và dán vào nửa trên trang
    p = {}
    p["grid_scale"] = round(float(rng.uniform(1.8, 2.6)), 3)
    grid = pad_paper(grid_img, 6)
    grid = scale_img(grid, p["grid_scale"])
    gh, gw = grid.shape[:2]
    px = int(rng.integers(70, 150))
    py = int(rng.integers(350, 430))
    page[py:py + gh, px:px + gw] = grid
    p["grid_pos"] = [px, py, gw, gh]
    _draw_answer_grid(page, rng)

    p["gradient"] = round(float(rng.uniform(-0.15, 0.15)), 3)
    page = lighting_gradient(page, p["gradient"])
    p["blur"] = round(float(rng.uniform(0.0, 0.6)), 3)
    page = blur_img(page, p["blur"])
    p["noise"] = round(float(rng.uniform(0.0, 5.0)), 2)
    page = add_noise(page, rng, p["noise"])
    p["rotate"] = round(float(rng.uniform(-3.5, 3.5)), 2)
    page = rotate_img(page, p["rotate"], border=(250, 250, 250))
    p["jpeg"] = int(rng.choice([60, 75, 88, 0]))
    if p["jpeg"] > 0:
        page = jpeg_roundtrip(page, p["jpeg"])
    return page, p


# ----------------------------------------------------------------------------
# Sinh bộ dữ liệu
# ----------------------------------------------------------------------------

def _random_sbd(rng) -> str:
    return "".join(str(int(d)) for d in rng.integers(0, 10, size=6))


def _fills_from_sbd(sbd: str, rng, strengths=None):
    fills = []
    for j, ch in enumerate(sbd):
        s = float(strengths[j]) if strengths is not None else round(float(rng.uniform(0.9, 1.15)), 2)
        fills.append((int(ch), j, s, None))
    return fills


def generate(seed: int = 20261216, verbose: bool = True) -> Path:
    rng = np.random.default_rng(seed)
    base = cv2.imread(str(ASSET), cv2.IMREAD_COLOR)
    if base is None:
        raise FileNotFoundError(f"Không đọc được ảnh mẫu: {ASSET}")
    bank = TemplateBank(base)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for old in OUT_DIR.glob("*.png"):
        old.unlink()

    labels = []
    idx = {"variant": 0, "random_sbd": 0, "partial": 0, "multi": 0, "empty": 0, "page": 0}

    def add(category, img, sbd, digits, warnings, params, mode):
        idx[category] += 1
        name = f"{category}_{idx[category]:03d}.png"
        cv2.imwrite(str(OUT_DIR / name), img)
        labels.append({"file": name, "mode": mode, "category": category, "sbd": sbd,
                       "digits": digits, "warnings": warnings, "params": params})

    # 1) variant: ảnh mẫu + biến đổi, SBD 000319
    for _ in range(15):
        img, p = random_region_variant(base, rng)
        add("variant", img, BASE_SBD, [int(c) for c in BASE_SBD], [], p, "region")

    # 2) random_sbd: SBD ngẫu nhiên + biến đổi
    for _ in range(30):
        sbd = _random_sbd(rng)
        fills = _fills_from_sbd(sbd, rng)
        grid = make_filled_image(base, bank, fills)
        img, p = random_region_variant(grid, rng)
        p["fills"] = [(r, c, s) for (r, c, s, _pa) in fills]
        add("random_sbd", img, sbd, [int(c) for c in sbd], [], p, "region")

    # 3) partial: tô nhạt / tô không kín ~70% diện tích
    for _ in range(10):
        sbd = _random_sbd(rng)
        strengths = [round(float(rng.uniform(0.8, 1.0)), 2) for _ in range(6)]
        fills = []
        for j, ch in enumerate(sbd):
            partial = None
            if rng.random() < 0.7:
                partial = float(rng.uniform(0, 360))
            fills.append((int(ch), j, strengths[j], partial))
        grid = make_filled_image(base, bank, fills)
        img, p = random_region_variant(grid, rng)
        p["fills"] = [(r, c, s, pa) for (r, c, s, pa) in fills]
        add("partial", img, sbd, [int(c) for c in sbd], [], p, "region")

    # 4) multi: một cột tô 2 ô, ô đậm hơn (1.2) là ô đúng, ô kia 0.85
    for _ in range(10):
        sbd = _random_sbd(rng)
        fills = _fills_from_sbd(sbd, rng)
        col = int(rng.integers(0, 6))
        correct = int(sbd[col])
        other = int(rng.choice([d for d in range(10) if d != correct]))
        fills = [(r, c, (1.2 if c == col else s), pa) for (r, c, s, pa) in fills]
        fills.append((other, col, 0.85, None))
        grid = make_filled_image(base, bank, fills)
        img, p = random_region_variant(grid, rng)
        p["fills"] = [(r, c, s) for (r, c, s, _pa) in fills]
        p["multi_col"] = col + 1
        p["multi_other_row"] = other
        add("multi", img, sbd, [int(c) for c in sbd],
            [{"code": "multi_mark", "col": col + 1, "chosen": correct}], p, "region")

    # 5) empty: một cột không tô ô nào
    for _ in range(10):
        sbd = _random_sbd(rng)
        col = int(rng.integers(0, 6))
        fills = [(int(ch), j, round(float(rng.uniform(0.95, 1.15)), 2), None)
                 for j, ch in enumerate(sbd) if j != col]
        grid = make_filled_image(base, bank, fills)
        img, p = random_region_variant(grid, rng)
        p["fills"] = [(r, c, s) for (r, c, s, _pa) in fills]
        p["empty_col"] = col + 1
        digits = [int(c) for c in sbd]
        digits[col] = None
        add("empty", img, None, digits,
            [{"code": "empty_column", "col": col + 1}], p, "region")

    # 6) page: ảnh A4 tổng hợp
    for _ in range(25):
        sbd = _random_sbd(rng)
        fills = _fills_from_sbd(sbd, rng)
        grid = make_filled_image(base, bank, fills)
        page, p = make_page(rng, grid, sbd)
        p["fills"] = [(r, c, s) for (r, c, s, _pa) in fills]
        add("page", page, sbd, [int(c) for c in sbd], [], p, "page")

    with open(OUT_DIR / "labels.json", "w", encoding="utf-8") as f:
        json.dump({"seed": seed, "count": len(labels), "items": labels}, f,
                  ensure_ascii=False, indent=1)
    if verbose:
        print(f"Đã sinh {len(labels)} ảnh vào {OUT_DIR}")
        for k, v in idx.items():
            print(f"  {k}: {v}")
    return OUT_DIR


if __name__ == "__main__":
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 20261216
    generate(seed)
