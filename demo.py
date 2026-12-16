"""Demo chạy module sbd_reader trên ảnh mẫu và một ảnh A4 tổng hợp.

Sinh ra:
  outputs/sample_sbd_annotated.png, sample_sbd.json, sample_sbd.txt
  outputs/debug/sample_sbd/01..08 (ảnh trung gian từng bước)
  outputs/demo_page_annotated.png, demo_page.json
  outputs/demo_page_debug/01..08 (nếu có ảnh trang)
"""

import json
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from sbd_reader import Config, annotate, recognize, save_debug  # noqa: E402

OUT = ROOT / "outputs"


def run_one(img_path: Path, out_dir: Path, stem: str, cfg: Config) -> dict:
    info = {}
    res = recognize(img_path, cfg, geometry_out=info if cfg.debug else None)
    out_dir.mkdir(parents=True, exist_ok=True)
    img = cv2.imread(str(img_path), cv2.IMREAD_COLOR)
    cv2.imwrite(str(out_dir / f"{stem}_annotated.png"), annotate(img, res, cfg))
    (out_dir / f"{stem}.json").write_text(json.dumps(res, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    (out_dir / f"{stem}.txt").write_text((res["sbd"] or res["sbd_pattern"]) + "\n", encoding="utf-8")
    if cfg.debug and info:
        save_debug(out_dir / "debug", stem, img, res, info, cfg)
    sbd_txt = res["sbd"] if res.get("sbd") else f"KHONG XAC DINH (mau {res.get('sbd_pattern')})"
    print(f"[{stem}] SBD = {sbd_txt} | trạng thái = {res.get('status')} | mode = {res['mode']} | "
          f"ngưỡng = {res['threshold']} | {res['elapsed_ms']} ms | "
          f"cảnh báo = {[w['code'] for w in res['warnings']] or 'không'}")
    return res


def main():
    cfg = Config(mode="auto", debug=True)
    run_one(ROOT / "assets" / "sample_sbd.png", OUT, "sample_sbd", cfg)

    page = ROOT / "tests" / "dataset" / "page_001.png"
    if page.exists():
        res = run_one(page, OUT, "demo_page", cfg)
        print("   vùng SBD cắt được trên trang:", res.get("region", {}).get("bbox"))


if __name__ == "__main__":
    main()
