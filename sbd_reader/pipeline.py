"""Pipeline nhận diện số báo danh: ghép phần (a), (b), (c)."""

import os
import time
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np

from .config import Config
from .digits import classify, enforce_strict, score_cells
from .errors import GridNotFoundError, SBDReadError
from .grid import map_point_to_original, prepare_region
from .locate import locate_sbd_region


def load_image(image) -> np.ndarray:
    """Nạp ảnh từ đường dẫn hoặc nhận trực tiếp np.ndarray (BGR/xám)."""
    if isinstance(image, (str, os.PathLike)):
        path = Path(image)
        if not path.exists():
            raise FileNotFoundError(f"Không tìm thấy tệp ảnh: {path}")
        # dùng np.fromfile để đọc được cả đường dẫn có ký tự Unicode trên Windows
        data = np.fromfile(str(path), dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError(f"Không đọc được ảnh: {path}")
        return img
    if isinstance(image, np.ndarray):
        return image.copy()
    raise TypeError("image phải là đường dẫn tệp hoặc np.ndarray")


def _cell_boxes_original(geom, cls):
    """Tọa độ khung bao từng ô, quy về hệ tọa độ ảnh gốc của vùng.

    - Cột đã xác định (determined=True): trả khung bao ô được xác nhận ở các trường
      x, y, w, h, cx, cy.
    - Cột chưa xác định (cột trống): các trường x, y, w, h, cx, cy đều là None; vị trí ô
      đậm nhất (chỉ là gợi ý) được tách riêng vào trường best_guess_box.
    """
    R = geom.lattice.radius
    xs, ys = geom.lattice.xs, geom.lattice.ys

    def _box(row, col_idx):
        cx, cy = xs[col_idx], ys[row]
        corners = [(cx - R, cy - R), (cx + R, cy - R), (cx + R, cy + R), (cx - R, cy + R)]
        pts = [map_point_to_original(geom, px, py) for px, py in corners]
        ox = [p[0] for p in pts]
        oy = [p[1] for p in pts]
        x0, y0, x1, y1 = min(ox), min(oy), max(ox), max(oy)
        return {"x": int(round(x0)), "y": int(round(y0)),
                "w": int(round(x1 - x0)), "h": int(round(y1 - y0)),
                "cx": round((x0 + x1) / 2.0, 1), "cy": round((y0 + y1) / 2.0, 1)}

    out = []
    for d in cls["digits"]:
        j = d["col"] - 1
        item = dict(d)
        guess = _box(d["best_guess"], j)
        item["best_guess_box"] = {"row": d["best_guess"], **guess}
        if d["determined"]:
            item.update(_box(d["row"], j))
        else:
            item.update({"x": None, "y": None, "w": None, "h": None,
                         "cx": None, "cy": None})
        out.append(item)
    return out


def _grid_bbox_original(geom):
    """Khung bao toàn lưới 6x10 quy về hệ tọa độ ảnh gốc của vùng."""
    lat = geom.lattice
    x0w, x1w = lat.xs[0] - lat.dx / 2.0, lat.xs[-1] + lat.dx / 2.0
    y0w, y1w = lat.ys[0] - lat.dy / 2.0, lat.ys[-1] + lat.dy / 2.0
    corners = [(x0w, y0w), (x1w, y0w), (x1w, y1w), (x0w, y1w)]
    pts = [map_point_to_original(geom, px, py) for px, py in corners]
    ox = [p[0] for p in pts]
    oy = [p[1] for p in pts]
    return [int(round(min(ox))), int(round(min(oy))),
            int(round(max(ox))), int(round(max(oy)))]


def _recognize_region(img_bgr: np.ndarray, cfg: Config, geometry_out: dict | None = None,
                      geom=None, methods=None) -> dict:
    """Nhận diện SBD trên ảnh vùng SBD (phần a + b).

    geom: nếu đã có sẵn RegionGeometry (ví dụ từ locate_sbd_region) thì dùng lại, khỏi
    định vị lưới lần nữa. methods: danh sách phương pháp định vị được phép thử.
    """
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    if geom is None:
        if methods is None:
            methods = ("lines", "ringness", "contours")
        geom = prepare_region(gray, cfg, methods=methods)
    scores, norm = score_cells(geom, cfg)
    cls = classify(scores, cfg)
    if cfg.strict:
        enforce_strict(cls)

    h, w = gray.shape[:2]
    digits = _cell_boxes_original(geom, cls)
    lat = geom.lattice
    result = {
        "sbd": cls["sbd"],
        "sbd_pattern": cls["sbd_pattern"],
        "status": cls["status"],
        "digits": digits,
        "warnings": cls["warnings"],
        "grid": {
            "bbox": _grid_bbox_original(geom),
            "cols": cfg.n_cols, "rows": cfg.n_rows,
            "dx": round(lat.dx, 2), "dy": round(lat.dy, 2),
            "radius": round(lat.radius, 2),
            "support": lat.support, "n_blobs": lat.n_blobs,
            "spacing_cv": round(lat.spacing_cv, 4),
            "angle": round(geom.angle, 3),
            "scale": geom.scale,
            "method": lat.method,
            "line_contrast": round(lat.line_contrast, 4),
        },
        "threshold": cls["threshold"],
        "effective_threshold": cls["effective_threshold"],
        "otsu_raw": cls["otsu_raw"],
        "fallback": cls["fallback"],
        "scores": [[round(float(v), 4) for v in row] for row in scores],
        "image_size": [int(w), int(h)],
        "strict": bool(cfg.strict),
    }
    if geometry_out is not None:
        geometry_out.update({"geom": geom, "norm": norm, "scores": scores})
    return result


def _shift_region_to_page(res: dict, meta: dict) -> dict:
    """Dịch tọa độ kết quả từ ảnh vùng cắt sang hệ tọa độ trang gốc (cộng độ lệch crop).

    Ô chưa xác định có tọa độ nhận diện None nên được giữ nguyên None; khung gợi ý
    best_guess_box (luôn có tọa độ) cũng được dịch theo.
    """
    ox, oy = meta["offset"]
    for d in res["digits"]:
        if d.get("x") is not None:
            d["x"] += ox
            d["y"] += oy
            d["cx"] = round(d["cx"] + ox, 1)
            d["cy"] = round(d["cy"] + oy, 1)
        box = d.get("best_guess_box")
        if box is not None:
            box["x"] += ox
            box["y"] += oy
            box["cx"] = round(box["cx"] + ox, 1)
            box["cy"] = round(box["cy"] + oy, 1)
    gx0, gy0, gx1, gy1 = res["grid"]["bbox"]
    res["grid"]["bbox"] = [gx0 + ox, gy0 + oy, gx1 + ox, gy1 + oy]
    return res


def _recognize_page(img: np.ndarray, cfg: Config, geometry_out: dict | None = None,
                    max_area_ratio: float | None = None) -> dict:
    """Dò vùng SBD trên ảnh toàn trang rồi nhận diện trên vùng đã cắt (phần c + a + b)."""
    crop, meta, geom = locate_sbd_region(img, cfg, max_area_ratio=max_area_ratio)
    result = _recognize_region(crop, cfg, geometry_out, geom=geom)
    result = _shift_region_to_page(result, meta)
    result["mode"] = "page"
    result["region"] = {k: meta[k] for k in
                        ("bbox", "corners_orig", "angle", "support", "spacing_cv",
                         "line_contrast", "n_candidates", "score")}
    return result


def _region_area_ratio(res: dict, img: np.ndarray) -> float:
    """Tỉ lệ diện tích vùng SBD được cắt (chế độ page) so với toàn ảnh."""
    h, w = img.shape[:2]
    rb = res.get("region", {}).get("bbox")
    if not rb:
        return 1.0
    area = max(0, rb[2] - rb[0]) * max(0, rb[3] - rb[1])
    return area / float(w * h) if w and h else 1.0


def recognize(image, cfg: Config | None = None, geometry_out: dict | None = None) -> dict:
    """Nhận diện số báo danh từ ảnh.

    Tham số:
        image: đường dẫn tệp ảnh hoặc np.ndarray (BGR hoặc xám).
        cfg: Config; None -> mặc định (mode='auto', strict=False).
        geometry_out: dict tùy chọn, được điền thông tin hình học trung gian
                      (geom, norm, scores) phục vụ vẽ ảnh debug.

    Trả về dict kết quả (JSON-serializable).
    """
    cfg = cfg or Config()
    t0 = time.perf_counter()
    img = load_image(image)
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    mode = cfg.mode
    if mode not in ("auto", "region", "page"):
        raise ValueError(f"mode không hợp lệ: {mode}")

    if mode == "region":
        result = _recognize_region(img, cfg, geometry_out)
        result["mode"] = "region"
    elif mode == "page":
        result = _recognize_page(img, cfg, geometry_out)
    else:  # auto
        h, w = img.shape[:2]
        page_like = (min(h, w) >= 700 and h >= 1.1 * w)
        if page_like:
            # Ảnh lớn dạng trang giấy dọc: ưu tiên dò toàn trang, thất bại mới thử chế độ vùng
            try:
                result = _recognize_page(img, cfg, geometry_out)
            except GridNotFoundError as e_page:
                try:
                    result = _recognize_region(img, cfg, geometry_out)
                    result["mode"] = "region"
                except GridNotFoundError as e_region:
                    raise GridNotFoundError(
                        f"Không nhận diện được lưới SBD: chế độ toàn trang thất bại ({e_page.message}); "
                        f"chế độ vùng thất bại ({e_region.message})",
                        details={"page_error": e_page.message, "region_error": e_region.message})
        else:
            # 1) Thử nhanh phương pháp đường kẻ ở chế độ vùng (đa số ảnh vùng SBD đi lối này)
            result = None
            err_lines = None
            try:
                result = _recognize_region(img, cfg, geometry_out, methods=("lines",))
                result["mode"] = "region"
            except GridNotFoundError as e:
                err_lines = e

            # 2) Ảnh nhỏ (diện tích <= auto_small_area) hầu như là ảnh vùng SBD cắt sát bảng:
            #    ưu tiên các phương pháp vùng còn lại (bộ lọc vòng, contour) TRƯỚC khi thử dò
            #    toàn trang. Ảnh lớn hơn (có thể là trang A4/trang chụp) thì thử chế độ trang
            #    trước; kết quả trang "chưa xác định" chỉ được nhận sau cùng.
            page_cand = None
            err_page = None
            err_rest = None

            def _try_page():
                nonlocal page_cand, err_page
                try:
                    # Chỉ xét các khung bảng nhỏ hơn 50% diện tích ảnh (ảnh vùng SBD cắt sát
                    # bảng sẽ có khung to gần bằng ảnh -> không tốn thời gian thử chế độ trang)
                    cand = _recognize_page(img, cfg, geometry_out, max_area_ratio=0.5)
                    if _region_area_ratio(cand, img) < 0.5:
                        if cand.get("sbd") is not None:
                            return cand
                        page_cand = cand
                except GridNotFoundError as e:
                    err_page = e
                return None

            def _try_region_rest():
                nonlocal err_rest
                try:
                    return _recognize_region(img, cfg, geometry_out,
                                             methods=("ringness", "contours"))
                except GridNotFoundError as e:
                    err_rest = e
                    return None

            def _try_region_scaled(methods=("lines", "ringness", "contours")):
                """Thử lại vùng SBD ở độ phân giải cao hơn khi ảnh vùng bị thu nhỏ hoặc mờ.

                Chỉ dùng cho auto; các tỷ lệ vừa đủ để tăng chu kỳ ô mà không tạo biến đổi
                lớn về hình học.
                """
                nonlocal err_rest
                for factor in (1.5, 2.0):
                    scaled = cv2.resize(
                        img, None, fx=factor, fy=factor,
                        interpolation=cv2.INTER_CUBIC)
                    try:
                        cand = _recognize_region(
                            scaled, cfg, geometry_out, methods=methods)
                        # Quy tọa độ/grid về hệ ảnh gốc trước khi trả kết quả.
                        gx0, gy0, gx1, gy1 = cand["grid"]["bbox"]
                        cand["grid"]["bbox"] = [
                            int(round(gx0 / factor)), int(round(gy0 / factor)),
                            int(round(gx1 / factor)), int(round(gy1 / factor))]
                        for d in cand["digits"]:
                            box = d.get("best_guess_box")
                            if box is not None:
                                box["x"] = int(round(box["x"] / factor))
                                box["y"] = int(round(box["y"] / factor))
                                box["w"] = int(round(box["w"] / factor))
                                box["h"] = int(round(box["h"] / factor))
                                box["cx"] = round(box["cx"] / factor, 1)
                                box["cy"] = round(box["cy"] / factor, 1)
                            if d.get("x") is not None:
                                d["x"] = int(round(d["x"] / factor))
                                d["y"] = int(round(d["y"] / factor))
                                d["w"] = int(round(d["w"] / factor))
                                d["h"] = int(round(d["h"] / factor))
                                d["cx"] = round(d["cx"] / factor, 1)
                                d["cy"] = round(d["cy"] / factor, 1)
                        return cand
                    except GridNotFoundError as e:
                        err_rest = e
                return None

            def _try_page_scaled():
                """Thử dò trang ở độ phân giải cao hơn và quy mọi tọa độ về ảnh gốc."""
                nonlocal err_page
                for factor in (1.5, 2.0):
                    scaled = cv2.resize(
                        img, None, fx=factor, fy=factor,
                        interpolation=cv2.INTER_CUBIC)
                    try:
                        cand = _recognize_page(
                            scaled, cfg, geometry_out, max_area_ratio=0.5)
                        gx0, gy0, gx1, gy1 = cand["grid"]["bbox"]
                        cand["grid"]["bbox"] = [
                            int(round(gx0 / factor)), int(round(gy0 / factor)),
                            int(round(gx1 / factor)), int(round(gy1 / factor))]
                        rb = cand.get("region", {}).get("bbox")
                        if rb:
                            cand["region"]["bbox"] = [
                                int(round(v / factor)) for v in rb]
                            cand["region"]["corners_orig"] = [
                                [int(round(v[0] / factor)), int(round(v[1] / factor))]
                                for v in cand["region"]["corners_orig"]]
                        for d in cand["digits"]:
                            if d.get("x") is not None:
                                d["x"] = int(round(d["x"] / factor))
                                d["y"] = int(round(d["y"] / factor))
                                d["w"] = int(round(d["w"] / factor))
                                d["h"] = int(round(d["h"] / factor))
                                d["cx"] = round(d["cx"] / factor, 1)
                                d["cy"] = round(d["cy"] / factor, 1)
                            box = d.get("best_guess_box")
                            if box is not None:
                                box["x"] = int(round(box["x"] / factor))
                                box["y"] = int(round(box["y"] / factor))
                                box["w"] = int(round(box["w"] / factor))
                                box["h"] = int(round(box["h"] / factor))
                                box["cx"] = round(box["cx"] / factor, 1)
                                box["cy"] = round(box["cy"] / factor, 1)
                        if _region_area_ratio(cand, img) < 0.5:
                            if cand.get("sbd") is not None:
                                return cand
                    except GridNotFoundError as e:
                        err_page = e
                return None

            if result is None:
                if (w * h) <= cfg.auto_small_area:
                    result = _try_region_rest()
                    if result is not None:
                        result["mode"] = "region"
                    else:
                        result = _try_region_scaled()
                        if result is not None:
                            result["mode"] = "region"
                        else:
                            result = _try_page()
                else:
                    result = _try_page()
                    if result is None:
                        result = _try_region_rest()
                        if result is not None:
                            result["mode"] = "region"
                        else:
                            result = _try_page_scaled()
                            if result is None:
                                result = _try_region_scaled()
                                if result is not None:
                                    result["mode"] = "region"

            if result is None:
                if page_cand is not None:
                    # Không phương pháp vùng nào định vị được: dùng kết quả chế độ trang
                    # (chưa xác định được SBD, kèm cảnh báo cột trống)
                    result = page_cand
                else:
                    msg = (f"Không nhận diện được lưới SBD: phương pháp đường kẻ thất bại "
                           f"({err_lines.message})")
                    details = {"lines_error": err_lines.message}
                    if err_rest is not None:
                        msg += f"; các phương pháp vùng khác thất bại ({err_rest.message})"
                        details["region_error"] = err_rest.message
                    if err_page is not None:
                        msg += f"; chế độ toàn trang thất bại ({err_page.message})"
                        details["page_error"] = err_page.message
                    raise GridNotFoundError(msg, details=details)

    result["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    return result
