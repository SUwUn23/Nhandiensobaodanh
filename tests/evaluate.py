"""Đánh giá module sbd_reader trên bộ dữ liệu kiểm thử tổng hợp (tests/dataset).

Đo thực tế:
  - accuracy theo chữ số (trên các cột có ground truth)
  - accuracy theo chuỗi (đúng cả 6 ký tự, chỉ tính ảnh có ground truth đầy đủ)
  - hành vi với ảnh có cột trống: SBD phải là null, status = "undetermined",
    cột trống phải có digit = null (KHÔNG được trả chuỗi số đoán)
  - độ chính xác phát hiện cảnh báo empty_column / multi_mark
  - hành vi chế độ strict (phải ném SBDReadError ở ca mơ hồ)
  - thời gian chạy trung bình / trung vị

Kết quả: outputs/eval_report.json, outputs/eval_summary.csv, outputs/eval_failures.csv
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

DATASET = ROOT / "tests" / "dataset"
OUT = ROOT / "outputs"


def evaluate(verbose: bool = True) -> dict:
    labels = json.loads((DATASET / "labels.json").read_text(encoding="utf-8"))
    items = labels["items"]
    cfg = Config(mode="auto", strict=False)
    rows = []
    failures = []

    for it in items:
        path = DATASET / it["file"]
        exp_digits = it["digits"]
        exp_sbd = it["sbd"]
        exp_warn = it["warnings"]
        rec = {"file": it["file"], "category": it["category"], "mode_expected": it["mode"],
               "sbd_expected": exp_sbd, "digits_expected": exp_digits,
               "warnings_expected": exp_warn}
        t0 = time.perf_counter()
        try:
            res = recognize(path, cfg)
            rec["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            rec["ok"] = True
            rec["sbd"] = res["sbd"]
            rec["sbd_pattern"] = res["sbd_pattern"]
            rec["status"] = res["status"]
            rec["mode"] = res["mode"]
            rec["warnings"] = [{"code": w["code"], "col": w["col"]} for w in res["warnings"]]
            rec["warning_codes"] = sorted({w["code"] for w in res["warnings"]})
            rec["threshold"] = res["threshold"]
            rec["eff_threshold"] = res.get("effective_threshold", res["threshold"])
            rec["chosen_scores"] = [d["score"] for d in res["digits"]]
            rec["runner_scores"] = [d["runner_score"] for d in res["digits"]]
            rec["digits"] = [d["digit"] for d in res["digits"]]
            rec["determined"] = [d["determined"] for d in res["digits"]]

            rec["mode_ok"] = (res["mode"] == it["mode"])
            # chữ số: chỉ tính các cột có ground truth
            n_dig = 0
            n_dig_ok = 0
            for j, exp in enumerate(exp_digits):
                if exp is None:
                    continue
                n_dig += 1
                if res["digits"][j]["digit"] == exp:
                    n_dig_ok += 1
            rec["digit_total"] = n_dig
            rec["digit_ok"] = n_dig_ok

            # trạng thái xác định / chưa xác định
            empty_cols_expected = [j for j, e in enumerate(exp_digits) if e is None]
            if exp_sbd is None:
                # Ảnh có cột trống: BẮT BUỘC không được trả chuỗi SBD; cột trống phải có
                # digit/row và toàn bộ tọa độ nhận diện (x,y,w,h,cx,cy) = None
                cols_ok = all(
                    res["digits"][j]["digit"] is None and res["digits"][j]["row"] is None
                    and all(res["digits"][j].get(k) is None for k in ("x", "y", "w", "h", "cx", "cy"))
                    for j in empty_cols_expected)
                rec["undetermined_ok"] = bool(res["sbd"] is None and cols_ok
                                              and res["status"] == "undetermined")
                rec["string_ok"] = None
            else:
                rec["undetermined_ok"] = bool(res["sbd"] == exp_sbd
                                              and res["status"] in ("ok", "warning"))
                rec["string_ok"] = (res["sbd"] == exp_sbd)

            found = {(w["code"], w["col"]) for w in res["warnings"]}
            need = {(w["code"], w["col"]) for w in exp_warn}
            rec["warn_need"] = len(need)
            rec["warn_hit"] = len(need & found)
            rec["warn_extra"] = sorted(
                [list(x) for x in (found - need) if x[0] in ("empty_column", "multi_mark")])
            multi_ok = True
            for w in exp_warn:
                if w["code"] == "multi_mark":
                    multi_ok = multi_ok and (res["digits"][w["col"] - 1]["digit"] == w["chosen"])
            rec["multi_choice_ok"] = multi_ok
        except Exception as e:  # noqa: BLE001
            rec["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            rec["ok"] = False
            rec["error"] = f"{type(e).__name__}: {e}"
            rec["sbd"] = None
            rec["sbd_pattern"] = None
            rec["status"] = "error"
            rec["mode_ok"] = False
            rec["digit_total"] = sum(1 for d in exp_digits if d is not None)
            rec["digit_ok"] = 0
            rec["string_ok"] = False if exp_sbd is not None else None
            rec["undetermined_ok"] = False
            rec["warn_need"] = len(exp_warn)
            rec["warn_hit"] = 0
            rec["warn_extra"] = []
            rec["multi_choice_ok"] = False

        # Chế độ strict: chỉ chấp nhận SBDReadError cho ca cần từ chối; ngoại lệ khác
        # (TypeError, ValueError, lỗi OpenCV...) là lỗi chương trình -> kiểm thử KHÔNG đạt.
        exp_fatal = any(w["code"] in ("empty_column", "multi_mark") for w in exp_warn)
        strict_raised = False
        strict_error = ""
        try:
            recognize(path, Config(mode="auto", strict=True))
        except SBDReadError:
            strict_raised = True
        except Exception as e:  # noqa: BLE001
            strict_error = f"{type(e).__name__}: {e}"
        rec["strict_expected_raise"] = exp_fatal
        rec["strict_raised"] = strict_raised
        rec["strict_error"] = strict_error
        rec["strict_ok"] = bool(strict_raised == exp_fatal and not strict_error)

        bad = (not rec["ok"]) or (not rec["mode_ok"]) or rec["digit_ok"] != rec["digit_total"] \
            or rec["string_ok"] is False or (not rec["undetermined_ok"]) \
            or rec["warn_hit"] != rec["warn_need"] or (not rec["multi_choice_ok"]) \
            or (not rec["strict_ok"])
        rec["pass"] = not bad
        if bad:
            failures.append(rec)
        rows.append(rec)

    cats = []
    for c in ["variant", "random_sbd", "partial", "multi", "empty", "page"]:
        rs = [r for r in rows if r["category"] == c]
        if not rs:
            continue
        n = len(rs)
        dt = sum(r["digit_total"] for r in rs)
        do = sum(r["digit_ok"] for r in rs)
        s_rs = [r for r in rs if r["string_ok"] is not None]
        times = [r["elapsed_ms"] for r in rs]
        cats.append({
            "category": c, "n": n,
            "ok_rate": round(sum(r["ok"] for r in rs) / n, 4),
            "mode_acc": round(sum(r["mode_ok"] for r in rs) / n, 4),
            "digit_acc": round(do / dt, 4) if dt else None,
            "digit_ok": do, "digit_total": dt,
            "string_acc": round(sum(r["string_ok"] for r in s_rs) / len(s_rs), 4) if s_rs else None,
            "undetermined_acc": round(sum(r["undetermined_ok"] for r in rs) / n, 4),
            "warn_recall": round(sum(r["warn_hit"] for r in rs) / max(1, sum(r["warn_need"] for r in rs)), 4)
            if sum(r["warn_need"] for r in rs) else None,
            "warn_need": sum(r["warn_need"] for r in rs),
            "warn_hit": sum(r["warn_hit"] for r in rs),
            "warn_extra": sum(len(r["warn_extra"]) for r in rs),
            "strict_acc": round(sum(r["strict_ok"] for r in rs) / n, 4),
            "time_mean_ms": round(statistics.mean(times), 2),
            "time_median_ms": round(statistics.median(times), 2),
            "time_max_ms": round(max(times), 2),
        })

    n = len(rows)
    dt = sum(r["digit_total"] for r in rows)
    do = sum(r["digit_ok"] for r in rows)
    s_rs = [r for r in rows if r["string_ok"] is not None]
    times = [r["elapsed_ms"] for r in rows]
    overall = {
        "n": n,
        "ok_rate": round(sum(r["ok"] for r in rows) / n, 4),
        "mode_acc": round(sum(r["mode_ok"] for r in rows) / n, 4),
        "digit_acc": round(do / dt, 4) if dt else None,
        "digit_ok": do, "digit_total": dt,
        "string_acc": round(sum(r["string_ok"] for r in s_rs) / len(s_rs), 4) if s_rs else None,
        "string_ok": sum(r["string_ok"] for r in s_rs), "string_total": len(s_rs),
        "undetermined_acc": round(sum(r["undetermined_ok"] for r in rows) / n, 4),
        "warn_need": sum(r["warn_need"] for r in rows),
        "warn_hit": sum(r["warn_hit"] for r in rows),
        "warn_recall": round(sum(r["warn_hit"] for r in rows) / max(1, sum(r["warn_need"] for r in rows)), 4),
        "warn_extra": sum(len(r["warn_extra"]) for r in rows),
        "strict_acc": round(sum(r["strict_ok"] for r in rows) / n, 4),
        "pass_rate": round(sum(r["pass"] for r in rows) / n, 4),
        "time_mean_ms": round(statistics.mean(times), 2),
        "time_median_ms": round(statistics.median(times), 2),
        "time_max_ms": round(max(times), 2),
        "time_p95_ms": round(sorted(times)[int(0.95 * (n - 1))], 2),
    }

    # ---- Thống kê biên an toàn điểm số và cảnh báo ----
    all_chosen, all_runner, all_margin = [], [], []
    for r in rows:
        if not r["ok"]:
            continue
        for c, ru in zip(r["chosen_scores"], r["runner_scores"]):
            if c is None or ru is None:
                continue
            if c > r.get("eff_threshold", r["threshold"]):
                all_chosen.append(c)
                all_runner.append(ru)
                all_margin.append(c - ru)
    all_thr = [r["threshold"] for r in rows if r["ok"]]
    warn_counts = {}
    for r in rows:
        for c in r.get("warning_codes", []):
            warn_counts[c] = warn_counts.get(c, 0) + 1
    margin_stats = {
        "threshold_min": round(min(all_thr), 4) if all_thr else None,
        "threshold_max": round(max(all_thr), 4) if all_thr else None,
        "threshold_mean": round(statistics.mean(all_thr), 4) if all_thr else None,
        "chosen_score_min": round(min(all_chosen), 4) if all_chosen else None,
        "chosen_score_mean": round(statistics.mean(all_chosen), 4) if all_chosen else None,
        "runner_score_max": round(max(all_runner), 4) if all_runner else None,
        "runner_score_mean": round(statistics.mean(all_runner), 4) if all_runner else None,
        "margin_min": round(min(all_margin), 4) if all_margin else None,
        "margin_mean": round(statistics.mean(all_margin), 4) if all_margin else None,
        "warning_counts": warn_counts,
    }

    report = {"dataset_seed": labels.get("seed"), "overall": overall,
              "score_margins": margin_stats,
              "by_category": cats, "n_failures": len(failures), "failures": failures}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "eval_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                          encoding="utf-8")
    with open(OUT / "eval_summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        cols = ["category", "n", "ok_rate", "mode_acc", "digit_acc", "digit_ok", "digit_total",
                "string_acc", "undetermined_acc", "warn_recall", "warn_hit", "warn_need",
                "warn_extra", "strict_acc", "time_mean_ms", "time_median_ms", "time_max_ms"]
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for c in cats:
            w.writerow(c)
        w.writerow({**overall, "category": "TOTAL"})
    with open(OUT / "eval_failures.csv", "w", newline="", encoding="utf-8-sig") as f:
        cols = ["file", "category", "sbd_expected", "sbd", "sbd_pattern", "status",
                "digits_expected", "digits", "mode_expected", "mode", "warn_need", "warn_hit",
                "warn_extra", "strict_expected_raise", "strict_raised", "error"]
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in failures:
            w.writerow(r)

    if verbose:
        print(f"{'Nhóm':<12}{'N':>4}{'OK':>7}{'Mode':>7}{'Chữ số':>9}{'Chuỗi':>8}"
              f"{'Cảnh báo':>11}{'Strict':>8}{'TB ms':>8}{'Max ms':>8}")
        for c in cats:
            print(f"{c['category']:<12}{c['n']:>4}{c['ok_rate']:>7.3f}{c['mode_acc']:>7.3f}"
                  f"{(c['digit_acc'] if c['digit_acc'] is not None else 0):>9.4f}"
                  f"{(c['string_acc'] if c['string_acc'] is not None else 0):>8.3f}"
                  f"{(c['warn_recall'] if c['warn_recall'] is not None else 0):>11.3f}"
                  f"{c['strict_acc']:>8.3f}{c['time_mean_ms']:>8.1f}{c['time_max_ms']:>8.1f}")
        o = overall
        print("-" * 82)
        print(f"{'TỔNG':<12}{o['n']:>4}{o['ok_rate']:>7.3f}{o['mode_acc']:>7.3f}"
              f"{o['digit_acc']:>9.4f}{o['string_acc']:>8.3f}{o['warn_recall']:>11.3f}"
              f"{o['strict_acc']:>8.3f}{o['time_mean_ms']:>8.1f}{o['time_max_ms']:>8.1f}")
        print(f"\nChữ số đúng: {o['digit_ok']}/{o['digit_total']}; chuỗi đúng: "
              f"{o['string_ok']}/{o['string_total']}; cảnh báo đúng: {o['warn_hit']}/{o['warn_need']} "
              f"(cảnh báo thừa loại nặng: {o['warn_extra']}); trạng thái xác định/chưa xác định đúng: "
              f"{sum(r['undetermined_ok'] for r in rows)}/{o['n']}; ảnh đạt toàn bộ tiêu chí: "
              f"{sum(r['pass'] for r in rows)}/{o['n']}")
        m = margin_stats
        print(f"Biên điểm: ngưỡng {m['threshold_min']}–{m['threshold_max']} (TB {m['threshold_mean']}); "
              f"điểm ô thắng min {m['chosen_score_min']} / TB {m['chosen_score_mean']}; "
              f"điểm ô nhì max {m['runner_score_max']} / TB {m['runner_score_mean']}; "
              f"khoảng cách thắng–nhì min {m['margin_min']} / TB {m['margin_mean']}")
        print(f"Số cảnh báo theo loại (chế độ lenient): {m['warning_counts']}")
        if failures:
            print(f"\n{len(failures)} ảnh chưa đạt:")
            for r in failures[:15]:
                print(f"  - {r['file']}: mong đợi sbd={r['sbd_expected']} / nhận sbd={r.get('sbd')} "
                      f"pattern={r.get('sbd_pattern')} status={r.get('status')} "
                      f"| mode {r['mode_expected']}->{r.get('mode')} "
                      f"| cảnh báo {r['warn_hit']}/{r['warn_need']} extra={r['warn_extra']} "
                      f"| strict_ok={r['strict_ok']} {r.get('strict_error', '')} {r.get('error', '')}")
    return report


if __name__ == "__main__":
    evaluate()
