"""Giao diện dòng lệnh cho module nhận diện số báo danh."""

import argparse
import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from .config import Config
from .errors import SBDReadError
from .pipeline import recognize
from .visualize import annotate, save_debug

IMG_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m sbd_reader",
        description="Nhận diện số báo danh trên phiếu trả lời trắc nghiệm (OpenCV + Python).")
    p.add_argument("inputs", nargs="+", help="đường dẫn tệp ảnh hoặc thư mục chứa ảnh")
    p.add_argument("--out", default="outputs", help="thư mục đầu ra (mặc định: outputs)")
    p.add_argument("--mode", choices=["auto", "region", "page"], default="auto",
                   help="auto: thử vùng SBD trước, thất bại mới dò toàn trang")
    p.add_argument("--strict", action="store_true",
                   help="ném lỗi khi có cột trống hoặc cột tô nhiều ô")
    p.add_argument("--debug", action="store_true",
                   help="lưu ảnh trung gian vào <out>/debug/<tên_ảnh>/")
    return p


def _collect_files(inputs) -> list:
    files = []
    for item in inputs:
        p = Path(item)
        if p.is_dir():
            for f in sorted(p.iterdir()):
                if f.is_file() and f.suffix.lower() in IMG_EXTS:
                    files.append(f)
        elif p.is_file():
            files.append(p)
        else:
            print(f"[CẢNH BÁO] Không tìm thấy: {item}", file=sys.stderr)
    return files


def process_one(path: Path, cfg: Config, out_dir: Path) -> dict:
    """Xử lý một ảnh: nhận diện, ghi annotated/json/txt/debug. Trả về dòng summary."""
    stem = path.stem
    info = {}
    try:
        res = recognize(path, cfg, geometry_out=info if cfg.debug else None)
    except SBDReadError as e:
        return {"file": path.name, "mode": cfg.mode, "sbd": "", "warnings": "",
                "threshold": "", "elapsed_ms": "", "status": "error", "error": e.message}
    except Exception as e:  # noqa: BLE001 - ghi nhận mọi lỗi vào bảng tổng hợp
        return {"file": path.name, "mode": cfg.mode, "sbd": "", "warnings": "",
                "threshold": "", "elapsed_ms": "", "status": "error",
                "error": f"{type(e).__name__}: {e}"}

    # 1) JSON đầy đủ
    with open(out_dir / f"{stem}.json", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    # 2) File text chỉ chứa chuỗi SBD
    with open(out_dir / f"{stem}.txt", "w", encoding="utf-8") as f:
        f.write(res["sbd"] + "\n")
    # 3) Ảnh annotated
    img = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
    ann = annotate(img, res, cfg)
    cv2.imwrite(str(out_dir / f"{stem}_annotated.png"), ann)
    # 4) Ảnh debug
    if cfg.debug and info:
        save_debug(out_dir / "debug", stem, img, res, info, cfg)

    codes = ",".join(sorted({w["code"] for w in res["warnings"]}))
    return {"file": path.name, "mode": res["mode"], "sbd": res["sbd"], "warnings": codes,
            "threshold": res["threshold"], "elapsed_ms": res["elapsed_ms"],
            "status": "ok", "error": ""}


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    cfg = Config(mode=args.mode, strict=args.strict, debug=args.debug)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = _collect_files(args.inputs)
    if not files:
        print("Không có ảnh nào để xử lý.", file=sys.stderr)
        return 2

    rows = []
    for f in files:
        row = process_one(f, cfg, out_dir)
        rows.append(row)
        if row["status"] == "ok":
            warn = f" | cảnh báo: {row['warnings']}" if row["warnings"] else ""
            print(f"{f.name}: SBD = {row['sbd']}  (mode={row['mode']}, "
                  f"ngưỡng={row['threshold']}, {row['elapsed_ms']} ms){warn}")
        else:
            print(f"{f.name}: LỖI - {row['error']}", file=sys.stderr)

    summary = out_dir / "batch_summary.csv"
    with open(summary, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["file", "mode", "sbd", "warnings",
                                          "threshold", "elapsed_ms", "status", "error"])
        w.writeheader()
        w.writerows(rows)

    n_ok = sum(1 for r in rows if r["status"] == "ok")
    print(f"\nĐã xử lý {len(rows)} ảnh: {n_ok} thành công, {len(rows) - n_ok} lỗi. "
          f"Kết quả trong: {out_dir.resolve()}")
    return 0 if n_ok == len(rows) else 1
