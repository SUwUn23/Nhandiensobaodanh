"""Chạy toàn bộ quy trình kiểm thử: sinh dữ liệu (nếu cần) rồi đo đánh giá.

Cách dùng:
    python tests/run_all.py            # sinh lại bộ dữ liệu rồi đánh giá
    python tests/run_all.py --no-gen   # chỉ đánh giá trên bộ dữ liệu đã có
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    no_gen = "--no-gen" in sys.argv
    if not no_gen:
        print("== Bước 1/2: sinh bộ dữ liệu kiểm thử (100 ảnh) ==")
        subprocess.run([sys.executable, str(ROOT / "tests" / "gen_dataset.py")], check=True)
    else:
        print("== Bỏ qua sinh dữ liệu (--no-gen) ==")
    print("== Bước 2/2: đo đánh giá trên bộ dữ liệu ==")
    r = subprocess.run([sys.executable, str(ROOT / "tests" / "evaluate.py")])
    print("\nKết quả chi tiết: outputs/eval_report.json, outputs/eval_summary.csv, "
          "outputs/eval_failures.csv")
    sys.exit(r.returncode)


if __name__ == "__main__":
    main()
