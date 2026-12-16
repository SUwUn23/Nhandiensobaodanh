"""Đánh giá module sbd_reader trên bộ 3 ảnh phiếu THẬT (tests/real_images).

Kiểm tra:
  - SBD nhận được so với nhãn (hoặc phải là null nếu ảnh không tô SBD)
  - ảnh không tô SBD: sbd phải là None, status = "undetermined", mọi cột digit = None,
    KHÔNG được trả chuỗi số đoán; chế độ strict phải ném SBDReadError
  - chế độ chạy (region/page), cảnh báo, thời gian

Kết quả: outputs/eval_real_report.json, outputs/eval_real_summary.csv
"""

import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sbd_reader import Config, SBDReadError, recognize  # noqa: E402

REAL_DIR = ROOT / "tests" / "real_images"
OUT = ROOT / "outputs"


def evaluate_real(verbose: bool = True) -> dict:
    labels = json.loads((REAL_DIR / "labels.json").read_text(encoding="utf-8"))
    cfg = Config(mode="auto", strict=False)
    rows = []
    for it in labels["items"]:
        path = REAL_DIR / it["file"]
        exp_sbd = it.get("sbd")
        rec = {"file": it["file"], "mode_expected": it.get("mode"), "sbd_expected": exp_sbd}
        t0 = time.perf_counter()
        try:
            res = recognize(path, cfg)
            rec["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            rec["ok"] = True
            rec["sbd"] = res["sbd"]
            rec["sbd_pattern"] = res["sbd_pattern"]
            rec["status"] = res["status"]
            rec["mode"] = res["mode"]
            rec["method"] = res["grid"]["method"]
            rec["warning_codes"] = sorted({w["code"] for w in res["warnings"]})
            rec["n_empty_columns"] = sum(1 for w in res["warnings"] if w["code"] == "empty_column")
            rec["digits"] = [d["digit"] for d in res["digits"]]
            rec["mode_ok"] = (res["mode"] == it.get("mode"))
            if exp_sbd is None:
                # Ảnh không tô SBD: không được trả chuỗi số, phải đánh dấu chưa xác định
                rec["sbd_ok"] = bool(res["sbd"] is None and res["status"] == "undetermined"
                                     and all(d["digit"] is None for d in res["digits"]))
                rec["expected_status"] = "undetermined"
            else:
                rec["sbd_ok"] = bool(res["sbd"] == exp_sbd and res["status"] in ("ok", "warning"))
                rec["expected_status"] = "ok/warning"
            if exp_sbd is None:
                # ảnh không tô SBD: cả 6 cột phải có cảnh báo empty_column
                rec["warnings_ok"] = (rec["n_empty_columns"] == 6)
            else:
                rec["warnings_ok"] = (not rec["warning_codes"] or
                                      all(c in ("near_threshold", "low_margin")
                                          for c in rec["warning_codes"]))
        except Exception as e:  # noqa: BLE001
            rec["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            rec["ok"] = False
            rec["error"] = f"{type(e).__name__}: {e}"
            rec["sbd"] = None
            rec["status"] = "error"
            rec["mode_ok"] = rec["sbd_ok"] = rec["warnings_ok"] = False

        # chế độ strict: ảnh không tô SBD phải ném lỗi; ảnh có SBD phải chạy bình thường
        expect_raise = (exp_sbd is None)
        try:
            recognize(path, Config(mode="auto", strict=True))
            raised = False
        except SBDReadError:
            raised = True
        except Exception:  # noqa: BLE001
            raised = True
        rec["strict_expected_raise"] = expect_raise
        rec["strict_raised"] = raised
        rec["strict_ok"] = (raised == expect_raise)
        rec["pass"] = bool(rec["ok"] and rec["mode_ok"] and rec["sbd_ok"]
                           and rec["warnings_ok"] and rec["strict_ok"])
        rows.append(rec)

    n = len(rows)
    overall = {
        "n": n,
        "pass_rate": round(sum(r["pass"] for r in rows) / n, 4) if n else 0.0,
        "sbd_acc": round(sum(r["sbd_ok"] for r in rows) / n, 4) if n else 0.0,
        "mode_acc": round(sum(r["mode_ok"] for r in rows) / n, 4) if n else 0.0,
        "warnings_acc": round(sum(r["warnings_ok"] for r in rows) / n, 4) if n else 0.0,
        "strict_acc": round(sum(r["strict_ok"] for r in rows) / n, 4) if n else 0.0,
        "time_mean_ms": round(sum(r["elapsed_ms"] for r in rows) / n, 2) if n else 0.0,
    }
    report = {"overall": overall, "items": rows}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "eval_real_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                               encoding="utf-8")
    with open(OUT / "eval_real_summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        cols = ["file", "mode_expected", "mode", "method", "sbd_expected", "sbd", "sbd_pattern",
                "status", "digits", "warning_codes", "sbd_ok", "mode_ok", "warnings_ok",
                "strict_ok", "pass", "elapsed_ms", "error"]
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)

    if verbose:
        print(f"\n=== Kiểm thử ảnh phiếu thật ({n} ảnh) ===")
        for r in rows:
            sbd_txt = r.get("sbd") if r.get("sbd") else f"None (mẫu {r.get('sbd_pattern')})"
            print(f"  {r['file']}: sbd={sbd_txt} | status={r.get('status')} | mode={r.get('mode')} "
                  f"({r.get('method')}) | cảnh báo={r.get('warning_codes')} | strict_ok={r['strict_ok']} "
                  f"| {'ĐẠT' if r['pass'] else 'KHÔNG ĐẠT'} | {r['elapsed_ms']} ms")
        o = overall
        print(f"  Tổng: {sum(r['pass'] for r in rows)}/{n} ảnh đạt "
              f"(SBD/trạng thái đúng: {sum(r['sbd_ok'] for r in rows)}/{n}, "
              f"cảnh báo đúng: {sum(r['warnings_ok'] for r in rows)}/{n}, "
              f"strict đúng: {sum(r['strict_ok'] for r in rows)}/{n})")
    return report


if __name__ == "__main__":
    evaluate_real()
