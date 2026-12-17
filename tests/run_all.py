"""Chạy toàn bộ quy trình kiểm thử: sinh dữ liệu (nếu cần) rồi đo trên cả bộ tổng hợp và ảnh thật.

Cách dùng:
    python tests/run_all.py            # sinh lại bộ 100 ảnh tổng hợp rồi đánh giá
    python tests/run_all.py --no-gen   # chỉ đánh giá trên dữ liệu đã có
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    no_gen = "--no-gen" in sys.argv
    steps = []
    if not no_gen:
        print("== Bước 1/6: sinh bộ dữ liệu kiểm thử tổng hợp (100 ảnh) ==")
        subprocess.run([sys.executable, str(ROOT / "tests" / "gen_dataset.py")], check=True)
    else:
        print("== Bỏ qua sinh dữ liệu tổng hợp (--no-gen) ==")
    steps.append(("đo đánh giá trên bộ 100 ảnh tổng hợp",
                  [sys.executable, str(ROOT / "tests" / "evaluate.py")]))
    steps.append(("đo đánh giá trên 3 ảnh phiếu thật gốc + 36 biến thể",
                  [sys.executable, str(ROOT / "tests" / "evaluate_real.py")]))
    for name, label in (("real_variants_holdout", "bộ giữ lại 60 biến thể (hạt giống mới)"),
                        ("real_variants_hard", "bộ khó 60 biến thể (tham số khắt khe hơn)")):
        folder = ROOT / "tests" / name
        if not (folder / "labels.json").exists():
            print(f"== Thiếu {name}: sinh lại bằng tests/gen_real_variants.py ==")
            subprocess.run([sys.executable, str(ROOT / "tests" / "gen_real_variants.py"),
                            "--seed", "20261217" if "holdout" in name else "20261218",
                            "--per", "20", "--out", str(folder)]
                           + (["--hard"] if "hard" in name else []), check=True)
        steps.append((f"đo đánh giá trên {label}",
                      [sys.executable, str(ROOT / "tests" / "evaluate_real.py"),
                       "--holdout", str(folder)]))
    steps.append(("đo hiệu năng 35 ảnh toàn trang A4",
                  [sys.executable, str(ROOT / "tests" / "benchmark_pages.py")]))
    results = []
    for k, (label, cmd) in enumerate(steps, start=2):
        print(f"== Bước {k}/{len(steps) + 1}: {label} ==")
        results.append(subprocess.run(cmd))
    print("\nKết quả chi tiết: outputs/eval_report.json, outputs/eval_real_report.json, "
          "outputs/eval_real_holdout_report.json, outputs/eval_real_hard_report.json, "
          "outputs/benchmark_pages.json")
    sys.exit(0 if all(r.returncode == 0 for r in results) else 1)


if __name__ == "__main__":
    main()
