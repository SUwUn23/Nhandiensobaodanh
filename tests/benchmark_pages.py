"""Đo hiệu năng xử lý ảnh toàn trang A4 cùng kích thước (1240 x 1754) và tạo ảnh trang thật cùng cỡ.

Bộ đo gồm:
  - 25 ảnh A4 tổng hợp trong tests/dataset/page_*.png (đã có sẵn, 1240 x 1754)
  - 10 biến thể trang THẬT cùng kích thước 1240 x 1754, sinh từ
    tests/real_images/real_03_page_012345.jpg (phóng lên cỡ A4, thêm lề trắng, xoay nhẹ,
    nhiễu, nén JPEG) -> tests/bench_pages/realpage_*.png

Kết quả: outputs/benchmark_pages.json
"""

import json
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sbd_reader import Config, recognize  # noqa: E402

OUT = ROOT / "outputs"
BENCH_DIR = ROOT / "tests" / "bench_pages"
A4 = (1240, 1754)  # rộng x cao


def make_real_pages(seed: int = 20261216, n: int = 10) -> list:
    """Sinh n ảnh trang thật cỡ A4 1240 x 1754 từ ảnh trang thật gốc."""
    rng = np.random.default_rng(seed)
    src = cv2.imread(str(ROOT / "tests" / "real_images" / "real_03_page_012345.jpg"))
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    for old in BENCH_DIR.glob("*.png"):
        old.unlink()
    files = []
    for k in range(1, n + 1):
        s = 1240.0 / src.shape[1]
        im = cv2.resize(src, (A4[0], int(round(src.shape[0] * s))), interpolation=cv2.INTER_CUBIC)
        canvas = np.full((A4[1], A4[0], 3), 250, np.uint8)
        y0 = int(rng.integers(40, 160))
        x0 = int(rng.integers(0, max(1, A4[0] - im.shape[1])))
        h = min(im.shape[0], A4[1] - y0)
        w = min(im.shape[1], A4[0] - x0)
        canvas[y0:y0 + h, x0:x0 + w] = im[:h, :w]
        ang = float(rng.uniform(-1.6, 1.6))
        M = cv2.getRotationMatrix2D((A4[0] / 2.0, A4[1] / 2.0), ang, 1.0)
        canvas = cv2.warpAffine(canvas, M, A4, flags=cv2.INTER_LINEAR,
                                borderMode=cv2.BORDER_CONSTANT, borderValue=(250, 250, 250))
        canvas = np.clip(canvas.astype(np.float32) * float(rng.uniform(0.95, 1.05))
                         + rng.normal(0, float(rng.uniform(0.5, 2.5)), canvas.shape), 0, 255).astype(np.uint8)
        q = int(rng.choice([70, 80, 90]))
        ok, buf = cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, q])
        canvas = cv2.imdecode(buf, cv2.IMREAD_COLOR) if ok else canvas
        p = BENCH_DIR / f"realpage_{k:02d}.png"
        cv2.imwrite(str(p), canvas)
        files.append(p)
    return files


def measure(paths: list, cfg: Config, expected: dict) -> dict:
    times, ok, correct, modes = [], 0, 0, {}
    for p in paths:
        t0 = time.perf_counter()
        try:
            r = recognize(p, cfg)
            ok += 1
            modes[r["mode"]] = modes.get(r["mode"], 0) + 1
            if r["sbd"] == expected[p.name]:
                correct += 1
        except Exception:  # noqa: BLE001
            pass
        times.append((time.perf_counter() - t0) * 1000.0)
    times_sorted = sorted(times)
    n = len(times)
    return {
        "n": n, "ok": ok, "correct": correct, "modes": modes,
        "mean_ms": round(statistics.mean(times), 1),
        "median_ms": round(statistics.median(times), 1),
        "p95_ms": round(times_sorted[min(n - 1, int(0.95 * (n - 1)))], 1),
        "max_ms": round(max(times), 1),
        "min_ms": round(min(times), 1),
    }


def main():
    cfg = Config(mode="auto")
    synth = sorted((ROOT / "tests" / "dataset").glob("page_*.png"))
    labels = json.loads((ROOT / "tests" / "dataset" / "labels.json").read_text(encoding="utf-8"))["items"]
    expected = {it["file"]: it["sbd"] for it in labels if it["category"] == "page"}
    real_pages = make_real_pages()
    for p in real_pages:
        expected[p.name] = "012345"
    res = {
        "size": {"width": A4[0], "height": A4[1]},
        "synthetic_pages": measure(synth, cfg, expected),
        "real_pages": measure(real_pages, cfg, expected),
        "all": measure(synth + real_pages, cfg, expected),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "benchmark_pages.json").write_text(json.dumps(res, ensure_ascii=False, indent=1),
                                              encoding="utf-8")
    for k in ("synthetic_pages", "real_pages", "all"):
        r = res[k]
        print(f"{k:<16} n={r['n']:>2} ok={r['ok']:>2} đúng SBD={r['correct']:>2} modes={r['modes']} | "
              f"TB {r['mean_ms']} ms | trung vị {r['median_ms']} ms | p95 {r['p95_ms']} ms | "
              f"max {r['max_ms']} ms")


if __name__ == "__main__":
    main()
