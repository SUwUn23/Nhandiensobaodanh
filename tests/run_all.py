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
    if not no_gen:
        print("== Bước 1/3: sinh bộ dữ liệu kiểm thử tổng hợp (100 ảnh) ==")
        subprocess.run([sys.executable, str(ROOT / "tests" / "gen_dataset.py")], check=True)
    else:
        print("== Bỏ qua sinh dữ liệu (--no-gen) ==")
    print("== Bước 2/3: đo đánh giá trên bộ 100 ảnh tổng hợp ==")
    r1 = subprocess.run([sys.executable, str(ROOT / "tests" / "evaluate.py")])
    print("== Bước 3/3: đo đánh giá trên bộ 3 ảnh phiếu thật ==")
    r2 = subprocess.run([sys.executable, str(ROOT / "tests" / "evaluate_real.py")])
    print("\nKết quả chi tiết: outputs/eval_report.json, outputs/eval_summary.csv, "
          "outputs/eval_real_report.json, outputs/eval_real_summary.csv")
    sys.exit(0 if (r1.returncode == 0 and r2.returncode == 0) else 1)


if __name__ == "__main__":
    main()
