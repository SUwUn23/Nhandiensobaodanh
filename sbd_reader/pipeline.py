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
    """Tọa độ khung bao từng bong bóng được chọn, quy về hệ tọa độ ảnh gốc của vùng."""
    R = geom.lattice.radius
    xs, ys = geom.lattice.xs, geom.lattice.ys
    out = []
    for d in cls["digits"]:
        j = d["col"] - 1
        i = d["row"]
        cx, cy = xs[j], ys[i]
        corners = [(cx - R, cy - R), (cx + R, cy - R), (cx + R, cy + R), (cx - R, cy + R)]
        pts = [map_point_to_original(geom, px, py) for px, py in corners]
        ox = [p[0] for p in pts]
        oy = [p[1] for p in pts]
        x0, y0, x1, y1 = min(ox), min(oy), max(ox), max(oy)
        item = dict(d)
        item.update({
            "x": int(round(x0)), "y": int(round(y0)),
            "w": int(round(x1 - x0)), "h": int(round(y1 - y0)),
            "cx": round((x0 + x1) / 2.0, 1), "cy": round((y0 + y1) / 2.0, 1),
        })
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


def _recognize_region(img_bgr: np.ndarray, cfg: Config, geometry_out: dict | None = None) -> dict:
    """Nhận diện SBD trên ảnh vùng SBD (phần a + b)."""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    geom = prepare_region(gray, cfg)
    scores, norm = score_cells(geom, cfg)
    cls = classify(scores, cfg)
    if cfg.strict:
        enforce_strict(cls)

    h, w = gray.shape[:2]
    digits = _cell_boxes_original(geom, cls)
    lat = geom.lattice
    result = {
        "sbd": cls["sbd"],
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
    """Dịch tọa độ kết quả từ ảnh vùng cắt sang hệ tọa độ trang gốc (cộng độ lệch crop)."""
    ox, oy = meta["offset"]
    for d in res["digits"]:
        d["x"] += ox
        d["y"] += oy
        d["cx"] = round(d["cx"] + ox, 1)
        d["cy"] = round(d["cy"] + oy, 1)
    gx0, gy0, gx1, gy1 = res["grid"]["bbox"]
    res["grid"]["bbox"] = [gx0 + ox, gy0 + oy, gx1 + ox, gy1 + oy]
    return res


def _recognize_page(img: np.ndarray, cfg: Config, geometry_out: dict | None = None) -> dict:
    """Dò vùng SBD trên ảnh toàn trang rồi nhận diện trên vùng đã cắt (phần c + a + b)."""
    crop, meta = locate_sbd_region(img, cfg)
    result = _recognize_region(crop, cfg, geometry_out)
    result = _shift_region_to_page(result, meta)
    result["mode"] = "page"
    result["region"] = {k: meta[k] for k in
                        ("bbox", "corners_orig", "angle", "support", "spacing_cv",
                         "line_contrast", "n_candidates", "score")}
    return result


def _looks_like_page(res: dict, img: np.ndarray) -> bool:
    """Ảnh toàn trang nếu lưới phát hiện được chỉ chiếm phần nhỏ diện tích ảnh."""
    h, w = img.shape[:2]
    gx0, gy0, gx1, gy1 = res["grid"]["bbox"]
    area = max(0, gx1 - gx0) * max(0, gy1 - gy0)
    return area < 0.45 * float(w * h)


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
            region_err = None
            # Thăm dò chế độ vùng ở chế độ không strict để quyết định ảnh vùng hay ảnh toàn trang
            cfg_probe = replace(cfg, strict=False)
            try:
                res_region = _recognize_region(img, cfg_probe, geometry_out)
            except GridNotFoundError as e:
                region_err = e
                res_region = None
            if res_region is not None and not _looks_like_page(res_region, img):
                if cfg.strict:
                    enforce_strict({"sbd": res_region["sbd"], "warnings": res_region["warnings"]})
                result = res_region
                result["mode"] = "region"
            else:
                try:
                    result = _recognize_page(img, cfg, geometry_out)
                except GridNotFoundError as e_page:
                    if region_err is None:
                        raise GridNotFoundError(
                            f"Không nhận diện được lưới SBD: chế độ toàn trang thất bại ({e_page.message})",
                            details={"page_error": e_page.message})
                    raise GridNotFoundError(
                        f"Không nhận diện được lưới SBD: chế độ vùng thất bại ({region_err.message}); "
                        f"chế độ toàn trang thất bại ({e_page.message})",
                        details={"region_error": region_err.message, "page_error": e_page.message})

    result["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    return result
