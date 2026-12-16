"""Module nhận diện số báo danh trên phiếu trả lời trắc nghiệm."""

from .config import Config
from .errors import GridNotFoundError, SBDReadError
from .pipeline import load_image, recognize
from .visualize import annotate, save_debug

__version__ = "1.0.0"
__all__ = ["Config", "recognize", "load_image", "annotate", "save_debug",
           "SBDReadError", "GridNotFoundError", "__version__"]
