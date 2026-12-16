"""Ngoại lệ của module nhận diện số báo danh."""


class SBDReadError(Exception):
    """Lỗi đọc số báo danh.

    Thuộc tính:
        message: mô tả lỗi bằng tiếng Việt.
        details: dict thông tin chi tiết (cột, ứng viên, điểm, cảnh báo...).
    """

    def __init__(self, message: str, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class GridNotFoundError(SBDReadError):
    """Không tìm thấy lưới 6x10 hợp lệ trong ảnh."""
