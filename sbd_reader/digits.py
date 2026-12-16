"""Phần (b): chấm điểm độ tối từng ô, phân loại bằng Otsu, xuất chuỗi SBD và cảnh báo."""

import numpy as np

from .config import Config
from .errors import SBDReadError
from .grid import RegionGeometry
from .preprocess import estimate_background, otsu_threshold


def score_cells(geom: RegionGeometry, cfg: Config):
    """Tính điểm 'độ tối' cho từng ô của lưới.

    Điểm = 1 - độ sáng chuẩn hóa trung bình trong đĩa bán kính inner_disc_factor * R
    quanh tâm ô. Ô được tô kín cho điểm cao (gần 1), ô trống chỉ có nét in mảnh cho
    điểm thấp.

    Trả về (scores: mảng n_rows x n_cols, norm: ảnh chuẩn hóa ánh sáng).
    """
    gray = geom.warped
    xs, ys, R = geom.lattice.xs, geom.lattice.ys, geom.lattice.radius

    k = int(round(1.8 * 2.0 * R))   # kernel lớn hơn đường kính bong bóng
    if k % 2 == 0:
        k += 1
    k = max(9, k)
    bg = estimate_background(gray, k)
    norm = np.clip(gray.astype(np.float32) / np.maximum(bg, 1.0), 0.0, 1.3)

    r_in = max(1.5, cfg.inner_disc_factor * R)
    h, w = norm.shape
    scores = np.zeros((len(ys), len(xs)), dtype=np.float64)
    for i, cy in enumerate(ys):
        for j, cx in enumerate(xs):
            x0 = max(0, int(np.floor(cx - r_in)))
            x1 = min(w, int(np.ceil(cx + r_in)) + 1)
            y0 = max(0, int(np.floor(cy - r_in)))
            y1 = min(h, int(np.ceil(cy + r_in)) + 1)
            if x1 <= x0 or y1 <= y0:
                continue
            yy, xx = np.mgrid[y0:y1, x0:x1]
            mask = ((xx - cx) ** 2 + (yy - cy) ** 2) <= r_in * r_in
            if not mask.any():
                continue
            scores[i, j] = 1.0 - float(norm[y0:y1, x0:x1][mask].mean())
    return scores, norm


def classify(scores: np.ndarray, cfg: Config):
    """Phân loại ô được tô cho từng cột và sinh cảnh báo.

    Trả về dict:
        sbd: chuỗi số báo danh n_cols ký tự nếu mọi cột đều xác định được chữ số;
             None nếu có ít nhất một cột trống (chưa xác định được SBD)
        sbd_pattern: mẫu hiển thị, cột chưa xác định ghi '?' (ví dụ '8?9678')
        status: 'ok' (đủ 6 chữ số, không cảnh báo) | 'warning' (đủ 6 chữ số nhưng có
                cảnh báo, ví dụ multi_mark) | 'undetermined' (có cột trống)
        digits: danh sách thông tin từng cột (col, row, digit, determined, best_guess,
                score, best_guess_score, runner_up, runner_score, above_threshold);
                digit = None với cột trống
        warnings: danh sách cảnh báo
        threshold / effective_threshold / otsu_raw / fallback: thông tin ngưỡng
    """
    n_rows, n_cols = scores.shape
    flat = scores.ravel()
    score_range = float(flat.max() - flat.min())
    fallback = score_range < cfg.fallback_range

    if fallback:
        threshold = float(flat.max()) + 1e-6   # không ô nào vượt ngưỡng
        otsu_raw = None
    else:
        otsu_raw = otsu_threshold(flat)
        threshold = float(min(max(otsu_raw, cfg.otsu_floor), cfg.otsu_cap))

    # Ngưỡng hiệu dụng: không thấp hơn min_mark_score để nét chữ in trong bong bóng trống
    # (ảnh thật, chữ số in đậm) không bị nhận nhầm là ô được tô.
    eff_threshold = max(threshold, cfg.min_mark_score)

    digits = []
    warnings = []
    for j in range(n_cols):
        col = scores[:, j]
        order = np.argsort(-col, kind="stable")
        winner = int(order[0])
        runner = int(order[1]) if n_rows > 1 else winner
        w_score = float(col[winner])
        r_score = float(col[runner])
        above = [int(i) for i in range(n_rows) if col[i] > eff_threshold]

        if len(above) == 0:
            # Cột không tô: chữ số CHƯA XÁC ĐỊNH. row/digit/score đều None; ô đậm nhất chỉ
            # được lưu riêng làm gợi ý (best_guess / best_guess_score), không ghép vào SBD.
            row_sel = None
            digit = None
            determined = False
            warnings.append({
                "code": "empty_column", "col": j + 1,
                "message": (f"Cột {j + 1}: không có ô nào vượt ngưỡng {eff_threshold:.3f} "
                            f"→ chưa xác định được chữ số (ô đậm nhất chỉ đạt {w_score:.3f} "
                            f"tại hàng {winner})"),
                "candidates": [], "chosen": winner, "score": round(w_score, 4),
            })
        elif len(above) >= 2:
            row_sel = max(above, key=lambda i: col[i])
            digit = row_sel
            determined = True
            warnings.append({
                "code": "multi_mark", "col": j + 1,
                "message": (f"Cột {j + 1}: có {len(above)} ô vượt ngưỡng "
                            f"(hàng {', '.join(str(i) for i in above)}); "
                            f"chọn hàng {digit} có điểm cao nhất"),
                "candidates": [{"row": i, "score": round(float(col[i]), 4)}
                               for i in sorted(above, key=lambda i: -col[i])],
                "chosen": digit, "score": round(float(col[digit]), 4),
            })
        else:
            row_sel = above[0]
            digit = row_sel
            determined = True

        if determined and (float(col[row_sel]) - eff_threshold) < cfg.near_threshold:
            warnings.append({
                "code": "near_threshold", "col": j + 1,
                "message": (f"Cột {j + 1}: ô thắng (hàng {row_sel}) chỉ cách ngưỡng "
                            f"{float(col[row_sel]) - eff_threshold:.3f} (< {cfg.near_threshold})"),
                "chosen": row_sel, "score": round(float(col[row_sel]), 4),
                "threshold": round(eff_threshold, 4),
            })
        if determined and (float(col[row_sel]) - r_score) < cfg.low_margin:
            warnings.append({
                "code": "low_margin", "col": j + 1,
                "message": (f"Cột {j + 1}: ô thắng (hàng {row_sel}, {float(col[row_sel]):.3f}) "
                            f"chỉ hơn ô nhì (hàng {runner}, {r_score:.3f}) "
                            f"{float(col[row_sel]) - r_score:.3f} (< {cfg.low_margin})"),
                "chosen": row_sel, "runner_up": runner,
                "score": round(float(col[row_sel]), 4), "runner_score": round(r_score, 4),
            })

        if determined:
            digits.append({
                "col": j + 1, "row": row_sel, "digit": digit, "determined": True,
                "best_guess": winner,
                "score": round(float(col[row_sel]), 4),
                "best_guess_score": round(w_score, 4),
                "runner_up": runner, "runner_score": round(r_score, 4),
                "above_threshold": above,
            })
        else:
            digits.append({
                "col": j + 1, "row": None, "digit": None, "determined": False,
                "best_guess": winner,
                "score": None,
                "best_guess_score": round(w_score, 4),
                "runner_up": None, "runner_score": None,
                "above_threshold": [],
            })

    all_determined = all(d["determined"] for d in digits)
    sbd = "".join(str(d["digit"]) for d in digits) if all_determined else None
    sbd_pattern = "".join(str(d["digit"]) if d["determined"] else "?" for d in digits)
    if not all_determined:
        status = "undetermined"
    elif warnings:
        status = "warning"
    else:
        status = "ok"
    return {"sbd": sbd, "sbd_pattern": sbd_pattern, "status": status,
            "digits": digits, "warnings": warnings,
            "threshold": round(float(threshold), 4),
            "effective_threshold": round(float(eff_threshold), 4),
            "otsu_raw": None if otsu_raw is None else round(float(otsu_raw), 4),
            "fallback": bool(fallback)}


def enforce_strict(result: dict) -> None:
    """Chế độ strict: ném SBDReadError nếu có cột trống hoặc tô nhiều ô."""
    fatal = [w for w in result["warnings"] if w["code"] in ("empty_column", "multi_mark")]
    if fatal:
        msg = "; ".join(w["message"] for w in fatal)
        raise SBDReadError(f"Đọc SBD thất bại ở chế độ strict: {msg}",
                           details={"sbd": result["sbd"], "warnings": result["warnings"]})
