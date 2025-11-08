from .base import InferenceAdapter
from .rknn import RKNNYoloAdapter
from openpilot.common.hwaccel.axmodel.adapter import AXModelAdapter

__all__ = [
  "InferenceAdapter",
  "RKNNYoloAdapter",
  "AXModelAdapter",
]
