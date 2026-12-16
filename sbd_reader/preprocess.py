"""Các bước tiền xử lý ảnh: chuyển xám, phóng to, chuẩn hóa ánh sáng, nhị phân hóa, Otsu."""

import cv2
import numpy as np


def to_gray(img: np.ndarray) -> np.ndarray:
    """Chuyển ảnh BGR/BGRA/xám về ảnh xám uint8."""
    if img is None:
        raise ValueError("Ảnh đầu vào là None")
    if img.ndim == 2:
        gray = img
    elif img.ndim == 3:
        if img.shape[2] == 4:
            img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    else:
        raise ValueError(f"Ảnh có số chiều không hợp lệ: {img.ndim}")
    if gray.dtype != np.uint8:
        gray = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    return gray


def upscale(gray: np.ndarray, factor: float) -> np.ndarray:
    """Phóng to ảnh bằng nội suy song lập phương (INTER_CUBIC)."""
    if factor <= 1.0:
        return gray
    h, w = gray.shape[:2]
    new_size = (max(1, int(round(w * factor))), max(1, int(round(h * factor))))
    return cv2.resize(gray, new_size, interpolation=cv2.INTER_CUBIC)


def estimate_background(gray: np.ndarray, kernel_size: int) -> np.ndarray:
    """Ước lượng nền (độ sáng tờ giấy) bằng bộ lọc trung vị cửa sổ lớn.

    Cửa sổ trung vị lớn hơn nhiều so với bong bóng/nét chữ nên giá trị trung vị
    xấp xỉ mức sáng giấy tại từng vùng, kể cả khi ánh sáng phân bố không đều
    (gradient sáng tối). Ảnh lớn được thu nhỏ trước khi lọc cho nhanh.
    """
    h, w = gray.shape[:2]
    k = max(3, int(kernel_size))
    if k % 2 == 0:
        k += 1
    ds = 1
    if k > 45:
        ds = max(2, int(round(k / 31.0)))
    if ds > 1:
        small = cv2.resize(gray, (max(1, w // ds), max(1, h // ds)),
                           interpolation=cv2.INTER_AREA)
        kk = max(5, int(round(k / ds)))
        if kk % 2 == 0:
            kk += 1
        kk = min(kk, 251)
    else:
        small = gray
        kk = min(k, 251)
    med = cv2.medianBlur(small, kk)
    bg = cv2.resize(med, (w, h), interpolation=cv2.INTER_LINEAR) if ds > 1 else med
    bg = cv2.GaussianBlur(bg, (0, 0), sigmaX=max(1.5, k / 8.0))
    return bg.astype(np.float32)


def normalize_illumination(gray: np.ndarray, kernel_size: int) -> tuple[np.ndarray, np.ndarray]:
    """Chuẩn hóa ánh sáng: norm = gray / background.

    Trả về (norm float32 xấp xỉ [0..1.3], background float32).
    Nền giấy ~ 1.0; vùng tối (nét in, ô tô) < 1.0.
    """
    bg = estimate_background(gray, kernel_size)
    norm = gray.astype(np.float32) / np.maximum(bg, 1.0)
    norm = np.clip(norm, 0.0, 1.3)
    return norm, bg


def binarize(norm: np.ndarray, thr: float = 0.80) -> np.ndarray:
    """Nhị phân hóa: pixel tối hơn ngưỡng (norm < thr) -> 255, còn lại -> 0."""
    return ((norm < thr).astype(np.uint8)) * 255


def otsu_threshold(values: np.ndarray) -> float:
    """Tính ngưỡng Otsu (phương pháp biến thiên giữa hai lớp lớn nhất) cho mảng điểm."""
    v = np.sort(np.asarray(values, dtype=np.float64).ravel())
    n = v.size
    if n == 0:
        return 0.0
    if v[-1] - v[0] < 1e-9:
        return float(v[0])
    csum = np.cumsum(v)
    total = csum[-1]
    best_t, best_var = float(v[0]), -1.0
    for i in range(1, n):
        if v[i] == v[i - 1]:
            continue
        w0 = i / n
        w1 = 1.0 - w0
        m0 = csum[i - 1] / i
        m1 = (total - csum[i - 1]) / (n - i)
        var = w0 * w1 * (m0 - m1) ** 2
        if var > best_var:
            best_var = var
            best_t = (v[i - 1] + v[i]) / 2.0
    return float(best_t)
