"""Đánh giá module sbd_reader trên ảnh phiếu THẬT và bộ biến thể của ảnh thật.

Hai nhóm:
  - origin  : 3 ảnh gốc trong tests/real_images/ (ground truth: labels.json)
  - variant : các biến thể chụp/scan trong tests/real_variants/ (gen_real_variants.py)

Kiểm tra:
  - SBD nhận được so với nhãn (hoặc phải là null nếu ảnh không tô SBD)
  - ảnh không tô SBD: sbd = None, status = "undetermined", mọi cột digit/row/tọa độ = None,
    KHÔNG được trả chuỗi số đoán; đủ 6 cảnh báo empty_column
  - chế độ chạy (region/page) và thời gian
  - chế độ strict: ảnh cần từ chối PHẢI ném đúng SBDReadError; ngoại lệ khác là lỗi -> không đạt;
    ảnh bình thường không được ném lỗi

Kết quả: outputs/eval_real_report.json, outputs/eval_real_summary.csv
"""

import csv
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sbd_reader import Config, SBDReadError, recognize  # noqa: E402

OUT = ROOT / "outputs"
GROUPS = [("origin", ROOT / "tests" / "real_images"),
          ("variant", ROOT / "tests" / "real_variants")]


def _check_item(it: dict, folder: Path, cfg: Config) -> dict:
    path = folder / it["file"]
    exp_sbd = it.get("sbd")
    exp_digits = it.get("digits")
    exp_warn = it.get("warnings", [])
    rec = {"file": it["file"], "sbd_expected": exp_sbd, "mode_expected": it.get("mode")}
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
        rec["digits"] = [d["digit"] for d in res["digits"]]
        rec["mode_ok"] = (res["mode"] == it.get("mode"))

        # chữ số: so trên các cột có ground truth
        if exp_digits is not None:
            known = [j for j, e in enumerate(exp_digits) if e is not None]
            rec["digits_ok"] = all(res["digits"][j]["digit"] == exp_digits[j] for j in known)
        else:
            rec["digits_ok"] = True

        if exp_sbd is None:
            # Ảnh không tô SBD: không được trả chuỗi số, cột trống phải có tọa độ null
            cols_ok = all(
                res["digits"][j]["digit"] is None and res["digits"][j]["row"] is None
                and all(res["digits"][j].get(k) is None for k in ("x", "y", "w", "h", "cx", "cy"))
                for j in range(6))
            rec["sbd_ok"] = bool(res["sbd"] is None and res["status"] == "undetermined" and cols_ok)
        else:
            rec["sbd_ok"] = bool(res["sbd"] == exp_sbd and res["status"] in ("ok", "warning"))

        # cảnh báo
        found = {(w["code"], w["col"]) for w in res["warnings"]}
        need = {(w["code"], w["col"]) for w in exp_warn}
        rec["warn_need"] = len(need)
        rec["warn_hit"] = len(need & found)
        rec["warn_extra"] = sorted([list(x) for x in (found - need)
                                    if x[0] in ("empty_column", "multi_mark")])
        rec["warnings_ok"] = bool(rec["warn_hit"] == rec["warn_need"] and not rec["warn_extra"])
    except Exception as e:  # noqa: BLE001
        rec["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        rec["ok"] = False
        rec["error"] = f"{type(e).__name__}: {e}"
        rec["sbd"] = None
        rec["status"] = "error"
        rec["mode_ok"] = rec["sbd_ok"] = rec["warnings_ok"] = rec["digits_ok"] = False
        rec["warn_need"] = len(exp_warn)
        rec["warn_hit"] = 0
        rec["warn_extra"] = []

    # strict: ảnh không tô SBD phải ném đúng SBDReadError; ảnh khác phải chạy bình thường
    expect_raise = (exp_sbd is None)
    strict_raised = False
    strict_error = ""
    try:
        recognize(path, Config(mode="auto", strict=True))
    except SBDReadError:
        strict_raised = True
    except Exception as e:  # noqa: BLE001
        strict_error = f"{type(e).__name__}: {e}"
    rec["strict_expected_raise"] = expect_raise
    rec["strict_raised"] = strict_raised
    rec["strict_error"] = strict_error
    rec["strict_ok"] = bool(strict_raised == expect_raise and not strict_error)

    rec["pass"] = bool(rec["ok"] and rec["mode_ok"] and rec["sbd_ok"] and rec["digits_ok"]
                       and rec["warnings_ok"] and rec["strict_ok"])
    return rec


def evaluate_real(verbose: bool = True, holdout: Path | None = None) -> dict:
    cfg = Config(mode="auto", strict=False)
    rows = []
    groups = {}
    group_list = list(GROUPS)
    if holdout is not None:
        # Bộ giữ lại (held-out): chỉ đánh giá các biến thể trong thư mục này, ghi báo cáo riêng
        group_list = [("holdout", Path(holdout))]
    for gname, folder in group_list:
        lpath = folder / "labels.json"
        if not lpath.exists():
            continue
        items = json.loads(lpath.read_text(encoding="utf-8"))["items"]
        g_rows = []
        for it in items:
            rec = _check_item(it, folder, cfg)
            rec["group"] = gname
            g_rows.append(rec)
            rows.append(rec)
        groups[gname] = g_rows

    def summarize(rs):
        n = len(rs)
        if n == 0:
            return {}
        times = [r["elapsed_ms"] for r in rs]
        return {
            "n": n,
            "pass_rate": round(sum(r["pass"] for r in rs) / n, 4),
            "sbd_acc": round(sum(r["sbd_ok"] for r in rs) / n, 4),
            "digits_acc": round(sum(r["digits_ok"] for r in rs) / n, 4),
            "mode_acc": round(sum(r["mode_ok"] for r in rs) / n, 4),
            "warnings_acc": round(sum(r["warnings_ok"] for r in rs) / n, 4),
            "strict_acc": round(sum(r["strict_ok"] for r in rs) / n, 4),
            "time_mean_ms": round(statistics.mean(times), 2),
            "time_median_ms": round(statistics.median(times), 2),
            "time_max_ms": round(max(times), 2),
        }

    by_group = {g: summarize(rs) for g, rs in groups.items()}
    overall = summarize(rows)
    report = {"overall": overall, "by_group": by_group, "items": rows}
    OUT.mkdir(parents=True, exist_ok=True)
    if holdout is not None:
        tag = Path(holdout).name.replace("real_variants_", "") or "holdout"
        stem = f"eval_real_{tag}"
    else:
        stem = "eval_real"
    (OUT / f"{stem}_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                             encoding="utf-8")
    with open(OUT / f"{stem}_summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        cols = ["group", "file", "mode_expected", "mode", "method", "sbd_expected", "sbd",
                "sbd_pattern", "status", "digits", "warning_codes", "sbd_ok", "digits_ok",
                "mode_ok", "warnings_ok", "strict_ok", "pass", "elapsed_ms", "error"]
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)

    if verbose:
        title = (f"Bộ giữ lại (held-out): {Path(holdout).name}" if holdout is not None
                 else "Ảnh phiếu thật và biến thể")
        print(f"\n=== Kiểm thử {title} ({len(rows)} ảnh) ===")
        for gname, g_rows in groups.items():
            fails = [r for r in g_rows if not r["pass"]]
            o = by_group[gname]
            print(f"  [{gname}] {o['n']} ảnh: đạt {sum(r['pass'] for r in g_rows)}/{o['n']} | "
                  f"SBD/trạng thái {sum(r['sbd_ok'] for r in g_rows)}/{o['n']} | "
                  f"chữ số {sum(r['digits_ok'] for r in g_rows)}/{o['n']} | "
                  f"cảnh báo {sum(r['warnings_ok'] for r in g_rows)}/{o['n']} | "
                  f"strict {sum(r['strict_ok'] for r in g_rows)}/{o['n']} | "
                  f"TB {o['time_mean_ms']} ms, max {o['time_max_ms']} ms")
            if gname == "origin":
                for r in g_rows:
                    sbd_txt = r.get("sbd") if r.get("sbd") else f"None (mẫu {r.get('sbd_pattern')})"
                    print(f"    - {r['file']}: sbd={sbd_txt} | status={r.get('status')} | "
                          f"mode={r.get('mode')} ({r.get('method')}) | cảnh báo={r.get('warning_codes')} | "
                          f"{'ĐẠT' if r['pass'] else 'KHÔNG ĐẠT'} | {r['elapsed_ms']} ms")
            for r in fails[:12]:
                print(f"    ! {r['file']}: sbd={r.get('sbd')} status={r.get('status')} "
                      f"mode={r.get('mode')} digits={r.get('digits')} "
                      f"warn={r.get('warn_hit')}/{r.get('warn_need')} extra={r.get('warn_extra')} "
                      f"strict_ok={r['strict_ok']} {r.get('strict_error', '')} {r.get('error', '')}")
    return report


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Đánh giá trên ảnh thật và biến thể")
    ap.add_argument("--holdout", default=None, help="thư mục bộ giữ lại (ghi báo cáo riêng)")
    args = ap.parse_args()
    evaluate_real(holdout=Path(args.holdout) if args.holdout else None)
