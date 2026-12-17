"""Sinh bộ biến thể từ 3 ảnh phiếu THẬT (tests/real_images) để kiểm thử điều kiện chụp/scan.

Mỗi ảnh nguồn được tạo 12 biến thể với tổ hợp biến đổi ngẫu nhiên (xoay, nhòe, nhiễu,
đổi sáng/tương phản, gradient, co giãn, nén JPEG; riêng ảnh trang A4 thêm lề trắng và
co giãn như khi chụp/scan lại). Ground truth giữ nguyên theo ảnh nguồn:
  - real_01 (SBD 002345)      : sbd = "002345", mode region
  - real_02 (không tô SBD)    : sbd = null, digits toàn null, 6 cảnh báo empty_column, mode region
  - real_03 (trang A4, 012345): sbd = "012345", mode page

Kết quả: tests/real_variants/*.png và tests/real_variants/labels.json
"""

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "tests" / "real_images"
OUT_DIR = ROOT / "tests" / "real_variants"

SOURCES = [
    {"file": "real_01_sbd_002345.jpg", "mode": "region", "sbd": "002345",
     "digits": [0, 0, 2, 3, 4, 5], "warnings": []},
    {"file": "real_02_empty_sbd.png", "mode": "region", "sbd": None,
     "digits": [None] * 6,
     "warnings": [{"code": "empty_column", "col": c} for c in range(1, 7)]},
    {"file": "real_03_page_012345.jpg", "mode": "page", "sbd": "012345",
     "digits": [0, 1, 2, 3, 4, 5], "warnings": []},
]
PER_SOURCE = 12


def paper_color(img: np.ndarray):
    """Màu giấy ước lượng từ viền ảnh (trung vị)."""
    h, w = img.shape[:2]
    border = np.concatenate([img[0, :, :], img[-1, :, :], img[:, 0, :], img[:, -1, :]], axis=0)
    return tuple(int(v) for v in np.median(border, axis=0))


def pad_border(img: np.ndarray, pad: int, color) -> np.ndarray:
    if pad <= 0:
        return img
    return cv2.copyMakeBorder(img, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=color)


def rotate_img(img: np.ndarray, angle: float, border) -> np.ndarray:
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=border)


def scale_img(img: np.ndarray, s: float) -> np.ndarray:
    if abs(s - 1.0) < 1e-3:
        return img
    h, w = img.shape[:2]
    interp = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
    return cv2.resize(img, (max(16, int(round(w * s))), max(16, int(round(h * s)))),
                      interpolation=interp)


def lighting_gradient(img: np.ndarray, g: float) -> np.ndarray:
    if abs(g) < 1e-3:
        return img
    h, w = img.shape[:2]
    ramp = (1.0 + g * np.linspace(-0.5, 0.5, w)[None, :])[..., None]
    return np.clip(img.astype(np.float32) * ramp, 0, 255).astype(np.uint8)


def gain_offset(img: np.ndarray, alpha: float, beta: float) -> np.ndarray:
    return np.clip(img.astype(np.float32) * alpha + beta, 0, 255).astype(np.uint8)


def add_noise(img: np.ndarray, rng, sigma: float) -> np.ndarray:
    if sigma <= 0:
        return img
    return np.clip(img.astype(np.float32) + rng.normal(0, sigma, img.shape), 0, 255).astype(np.uint8)


def blur_img(img: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0.05:
        return img
    return cv2.GaussianBlur(img, (0, 0), sigma)


def jpeg_roundtrip(img: np.ndarray, quality: int) -> np.ndarray:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    return cv2.imdecode(buf, cv2.IMREAD_COLOR) if ok else img


def make_variant(img: np.ndarray, rng, is_page: bool, hard: bool = False,
                 extreme: bool = False):
    """Áp dụng tổ hợp biến đổi chụp/scan ngẫu nhiên. Trả về (ảnh, params).

    hard=False, extreme=False: dải biến đổi tiêu chuẩn (bộ tests/real_variants).
    hard=True : dải khó hơn (xoay/nhòe/nhiễu/lề/co giãn mạnh hơn, JPEG thấp hơn).
    extreme=True: dải cực khó để dò giới hạn chịu đựng (thu nhỏ tới 0,62 lần, xoay
                tới ±8°, nhòe tới 1,2, nhiễu tới 10, JPEG tới 35).
    """
    p = {}
    border = paper_color(img)
    if is_page:
        # thêm lề trắng ngẫu nhiên như khi scan/chụp lệch trang
        if extreme:
            t, l, r, b = (int(rng.integers(0, 150)), int(rng.integers(0, 120)),
                          int(rng.integers(0, 120)), int(rng.integers(0, 230)))
            sc, rot, bl, ns = (0.68, 1.38), 6.5, 1.3, 10.0
        elif hard:
            t, l, r, b = (int(rng.integers(0, 110)), int(rng.integers(0, 90)),
                          int(rng.integers(0, 90)), int(rng.integers(0, 200)))
            sc, rot, bl, ns = (0.80, 1.25), 4.5, 1.0, 7.0
        else:
            t, l, r, b = (int(rng.integers(0, 80)), int(rng.integers(0, 60)),
                          int(rng.integers(0, 60)), int(rng.integers(0, 160)))
            sc, rot, bl, ns = (0.85, 1.2), 3.2, 0.7, 5.0
        base = cv2.copyMakeBorder(img, t, b, l, r, cv2.BORDER_CONSTANT, value=(250, 250, 250))
        p["pad"] = [t, b, l, r]
    else:
        base = pad_border(img, 10, border)
        if extreme:
            sc, rot, bl, ns = (0.62, 1.40), 8.0, 1.2, 9.0
        elif hard:
            sc, rot, bl, ns = (0.72, 1.35), 6.0, 1.0, 8.0
        else:
            sc, rot, bl, ns = (0.8, 1.3), 4.5, 0.8, 6.0
    p["scale"] = round(float(rng.uniform(*sc)), 3)
    p["rotate"] = round(float(rng.uniform(-rot, rot)), 2)
    p["blur"] = round(float(rng.uniform(0.0, bl)), 3)
    p["noise"] = round(float(rng.uniform(0.0, ns)), 2)
    p["gradient"] = round(float(rng.uniform(-0.14, 0.14)), 3)
    p["alpha"] = round(float(rng.uniform(0.88, 1.12)), 3)
    p["beta"] = round(float(rng.uniform(-12, 10)), 2)
    if extreme:
        p["jpeg"] = int(rng.choice([35, 45, 55, 70, 0]))
    elif hard:
        p["jpeg"] = int(rng.choice([45, 55, 70, 85, 0]))
    else:
        p["jpeg"] = int(rng.choice([55, 70, 85, 0]))

    out = lighting_gradient(base, p["gradient"])
    out = gain_offset(out, p["alpha"], p["beta"])
    out = blur_img(out, p["blur"])
    out = add_noise(out, rng, p["noise"])
    out = rotate_img(out, p["rotate"], paper_color(out) if not is_page else (250, 250, 250))
    out = scale_img(out, p["scale"])
    if p["jpeg"] > 0:
        out = jpeg_roundtrip(out, p["jpeg"])
    return out, p


def generate(seed: int = 20261216, out_dir: Path | None = None, per: int = PER_SOURCE,
             hard: bool = False, extreme: bool = False, verbose: bool = True) -> Path:
    rng = np.random.default_rng(seed)
    out_dir = Path(out_dir) if out_dir is not None else OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.png"):
        old.unlink()
    labels = []
    for si, src in enumerate(SOURCES, start=1):
        img = cv2.imread(str(SRC_DIR / src["file"]), cv2.IMREAD_COLOR)
        if img is None:
            raise FileNotFoundError(SRC_DIR / src["file"])
        is_page = (src["mode"] == "page")
        for k in range(1, per + 1):
            out, params = make_variant(img, rng, is_page, hard=hard, extreme=extreme)
            name = f"realv_{si:02d}_{k:02d}.png"
            cv2.imwrite(str(out_dir / name), out)
            labels.append({
                "file": name, "source": src["file"], "category": "real_variant",
                "mode": src["mode"], "sbd": src["sbd"], "digits": src["digits"],
                "warnings": src["warnings"], "params": params,
            })
    with open(out_dir / "labels.json", "w", encoding="utf-8") as f:
        json.dump({"seed": seed, "hard": bool(hard), "extreme": bool(extreme),
                   "count": len(labels), "items": labels}, f,
                  ensure_ascii=False, indent=1)
    if verbose:
        print(f"Đã sinh {len(labels)} biến thể ảnh thật vào {out_dir}")
    return out_dir


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Sinh bộ biến thể từ 3 ảnh phiếu thật")
    ap.add_argument("seed_pos", nargs="?", type=int, default=None, help="(cách cũ) hạt giống")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--per", type=int, default=PER_SOURCE)
    ap.add_argument("--hard", action="store_true")
    ap.add_argument("--extreme", action="store_true")
    args = ap.parse_args()
    seed = args.seed if args.seed is not None else (args.seed_pos if args.seed_pos is not None else 20261216)
    generate(seed, out_dir=args.out, per=args.per, hard=args.hard, extreme=args.extreme)
