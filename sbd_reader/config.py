"""Tham số cấu hình cho toàn bộ pipeline."""

from dataclasses import dataclass, asdict


@dataclass
class Config:
    # --- Cấu trúc lưới ---
    n_cols: int = 6            # số cột (số chữ số của SBD)
    n_rows: int = 10           # số hàng (10 chữ số 0..9, hàng trên cùng là 0)

    # --- Phát hiện bong bóng ---
    min_bubble_diameter: float = 18.0   # px: nếu bong bóng nhỏ hơn thì upscale nội bộ
    max_upscale: int = 4                # hệ số phóng to tối đa
    # Các ngưỡng nhị phân tương đối so với mức sáng giấy: thr = paper - delta
    threshold_deltas: tuple = (0.025, 0.035, 0.045, 0.055, 0.065, 0.08, 0.10)
    nms_factor: float = 0.50            # khử trùng: cùng vị trí nếu cách < factor * max(d1, d2)
    circularity_min: float = 0.55       # độ tròn tối thiểu của contour bong bóng
    aspect_min: float = 0.60            # tỉ lệ rộng/cao tối thiểu
    aspect_max: float = 1.70            # tỉ lệ rộng/cao tối đa
    diameter_ratio_min: float = 0.55    # lọc ứng viên: đường kính >= ratio_min * d_est
    diameter_ratio_max: float = 1.60    # lọc ứng viên: đường kính <= ratio_max * d_est
    cluster_tol_factor: float = 0.45    # dung sai gom cụm = factor * khoảng cách lân cận nhỏ nhất
    support_min_ratio: float = 0.70     # tỉ lệ ô tối thiểu phải khớp bong bóng (chế độ region)
    spacing_cv_max: float = 0.15        # hệ số biến thiên khoảng cách hàng/cột tối đa

    # --- Định vị lưới bằng mạng đường kẻ (phương pháp chính) ---
    comb_T_min: float = 6.0             # chu kỳ lưới nhỏ nhất (px) khi quét lược đồ
    line_contrast_min: float = 0.50     # độ tương phản tối thiểu của đường kẻ so với nền
    lines_aspect_min: float = 0.50      # tỉ lệ dx/dy nhỏ nhất của lưới đường kẻ (loại lưới nửa chu kỳ)
    lines_aspect_max: float = 1.45      # tỉ lệ dx/dy lớn nhất của lưới đường kẻ (loại lưới gấp đôi chu kỳ)
    ring_evidence_min: float = 0.012    # độ tối tối thiểu trên vành khuyên để coi là có vòng bong bóng
    min_cell_spacing: float = 20.0      # nếu khoảng cách ô nhỏ hơn thì phóng to ảnh để chấm điểm
    # --- Định vị lưới bằng bộ lọc vòng bong bóng (dự phòng khi đường kẻ quá mờ/đứt) ---
    ring_fit_min_evidence: float = 0.025 # trung vị phản hồi vòng yếu nhất (theo cột/hàng) tại 60 tâm ô
    ring_fit_min_margin: float = 0.012   # mức vượt tối thiểu của tâm so với điểm giữa hai tâm liền kề
    ring_aspect_min: float = 0.50        # tỉ lệ dx/dy nhỏ nhất của lưới bong bóng (ô cao hơn rộng)
    ring_aspect_max: float = 1.40        # tỉ lệ dx/dy lớn nhất của lưới bong bóng
    ring_refine_topk: int = 8            # số cặp ứng viên (cột x hàng) tốt nhất được tinh chỉnh vị trí
    ring_tophat_factor: float = 0.30     # cửa sổ top-hat 1D = factor * cạnh / số tâm (phải nhỏ hơn bước ô)
    ring_fit_min_span: float = 0.22     # lưới phải chiếm >= tỉ lệ này diện tích ảnh (tránh nhận nhầm cả trang)

    # --- Chấm điểm ô được tô ---
    inner_disc_factor: float = 0.55     # bán kính đĩa chấm điểm = factor * bán kính bong bóng
    otsu_floor: float = 0.18            # ngưỡng Otsu không được thấp hơn
    min_mark_score: float = 0.30        # điểm tối thiểu để một ô được coi là có tô (chống nhận nhầm nét chữ in trong bong bóng trống)
    otsu_cap: float = 0.60              # ngưỡng Otsu không được cao hơn
    fallback_range: float = 0.15        # nếu max-min điểm < ngưỡng này: coi như không có ô tô
    near_threshold: float = 0.08        # cảnh báo khi ô thắng cách ngưỡng < giá trị này
    low_margin: float = 0.10            # cảnh báo khi ô thắng cách ô nhì < giá trị này

    # --- Chế độ ảnh toàn trang (phần c) ---
    auto_small_area: int = 200000        # ảnh có diện tích <= ngưỡng này: ưu tiên phương pháp vùng trước chế độ trang
    page_support_min: int = 45          # (dự phòng) số ô tối thiểu khớp bong bóng
    page_link_factor: float = 2.2       # (dự phòng) bán kính nối cụm blob
    page_top_bias_y: float = 0.55       # cụm nằm ở nửa trên (tâm y < 0.55*H) được cộng điểm
    page_top_bonus: float = 0.15        # điểm cộng cho cụm ở nửa trên
    page_margin_factor: float = 0.35    # lề cắt thêm quanh khung bảng
    page_line_len_factor: float = 0.030 # độ dài tối thiểu của đoạn đường kẻ = factor * min(H, W)
    page_line_len_min: int = 25         # độ dài tối thiểu tuyệt đối (px) của đoạn đường kẻ
    page_min_width_ratio: float = 0.08  # khung bảng phải rộng >= tỉ lệ này của trang
    page_min_height_ratio: float = 0.15 # khung bảng phải cao >= tỉ lệ này của trang

    # --- Hành vi ---
    strict: bool = False                # True: ném lỗi khi cột trống / tô nhiều ô
    mode: str = "auto"                  # auto | region | page
    debug: bool = False                 # lưu ảnh trung gian

    def to_dict(self) -> dict:
        return asdict(self)
