"""Chạy toàn bộ quy trình kiểm thử: sinh dữ liệu (nếu cần) rồi đo trên cả bộ tổng hợp và ảnh thật.

Cách dùng:
    python tests/run_all.py            # sinh lại bộ 100 ảnh tổng hợp rồi đánh giá
    python tests/run_all.py --no-gen   # chỉ đánh giá trên dữ liệu đã có
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


# Các bộ biến thể ảnh thật: (thư mục, hạt giống, per, hard, extreme, nhãn)
VARIANT_SETS = [
    ("real_variants_holdout", 20261217, 20, False, False, "bộ giữ lại 60 biến thể (dải chuẩn, hạt giống mới)"),
    ("real_variants_hard", 20261218, 20, True, False, "bộ khó 60 biến thể (tham số khắt khe hơn)"),
    ("real_variants_hard2", 20261219, 20, True, False, "bộ khó 2 – 60 biến thể (hạt giống khác, xác nhận độc lập)"),
    ("real_variants_stress", 20261220, 20, False, True, "bộ cực khó 60 biến thể (dò giới hạn chịu đựng)"),
]


def _ensure_variant_set(name: str, seed: int, per: int, hard: bool, extreme: bool) -> Path:
    folder = ROOT / "tests" / name
    if not (folder / "labels.json").exists():
        print(f"== Thiếu {name}: sinh lại bằng tests/gen_real_variants.py ==")
        cmd = [sys.executable, str(ROOT / "tests" / "gen_real_variants.py"),
               "--seed", str(seed), "--per", str(per), "--out", str(folder)]
        if hard:
            cmd.append("--hard")
        if extreme:
            cmd.append("--extreme")
        subprocess.run(cmd, check=True)
    return folder


def main():
    no_gen = "--no-gen" in sys.argv
    if not no_gen:
        print("== Bước 1/7: sinh bộ dữ liệu kiểm thử tổng hợp (100 ảnh) ==")
        subprocess.run([sys.executable, str(ROOT / "tests" / "gen_dataset.py")], check=True)
    else:
        print("== Bỏ qua sinh dữ liệu tổng hợp (--no-gen) ==")
    steps = [
        ("đo đánh giá trên bộ 100 ảnh tổng hợp",
         [sys.executable, str(ROOT / "tests" / "evaluate.py")]),
        ("đo đánh giá trên 3 ảnh phiếu thật gốc + 36 biến thể",
         [sys.executable, str(ROOT / "tests" / "evaluate_real.py")]),
    ]
    for name, seed, per, hard, extreme, label in VARIANT_SETS:
        folder = _ensure_variant_set(name, seed, per, hard, extreme)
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
          "outputs/eval_real_hard2_report.json, outputs/eval_real_stress_report.json, "
          "outputs/benchmark_pages.json")
    sys.exit(0 if all(r.returncode == 0 for r in results) else 1)


if __name__ == "__main__":
    main()
