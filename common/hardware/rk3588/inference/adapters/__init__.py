from .base import InferenceAdapter
from .rknn import RKNNYoloAdapter

# AXCL moved to hardware/pcie/ for platform-agnostic import
from openpilot.common.hardware.pcie.axcl import AXCLRuntime as AXModelAdapter

__all__ = [
  "InferenceAdapter",
  "RKNNYoloAdapter",
  "AXModelAdapter",
]
