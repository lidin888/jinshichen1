from __future__ import annotations

from typing import Any, Dict, List

from common.platform.core_pools import select_platform_core_pool


class RK3688PlatformConfig:
  """Stub config for RK3688 (to be filled when hardware is available)."""

  name = "rk3688"

  # Core pools (placeholder defaults mirror RK3588 until tuned)
  def voice_core_pool(self) -> List[int]:
    return select_platform_core_pool(None, default="little")

  def uploader_core_pool(self) -> List[int]:
    return select_platform_core_pool(None, default="little")

  def loggerd_core_pool(self) -> List[int]:
    return select_platform_core_pool(None, default="0,1,2,3")

  def encoderd_core_pool(self) -> List[int]:
    return select_platform_core_pool(None, default="3")

  def camerad_core_pool(self) -> List[int]:
    return select_platform_core_pool(None, default="6")

  class audio:
    default_sink_hints = ("i2s", "audio",)
    default_capture_hint = "webcam"

  class cameras:
    road = "/dev/video0"
    driver = "/dev/video4"
    left_adjacent = "/dev/video2"
    right_adjacent = "/dev/video3"
    preferred_format = "NV12"

  class accel:
    axcl_device = "pcie_axcl"
    hailo_device = "pcie_hailo"
    whisper_model = "whisper_tiny_ax650n.axmodel"
    wake_model = "hello_pilot.ppn"
    adjacent_yolo = "yolov8s_adjacent.axmodel"
    adjacent_depth = "depth_anything_ax650n.axmodel"
    adjacent_seg = "adjacent_seg.axmodel"

  dongle_prefix = "rk3688"

  def as_dict(self) -> Dict[str, Any]:
    return {
      "name": self.name,
      "audio": {
        "sink_hints": list(self.audio.default_sink_hints),
        "capture_hint": self.audio.default_capture_hint,
      },
      "cameras": {
        "road": self.cameras.road,
        "driver": self.cameras.driver,
        "left_adjacent": self.cameras.left_adjacent,
        "right_adjacent": self.cameras.right_adjacent,
        "preferred_format": self.cameras.preferred_format,
      },
      "accel": {
        "axcl_device": self.accel.axcl_device,
        "hailo_device": self.accel.hailo_device,
        "whisper_model": self.accel.whisper_model,
        "wake_model": self.accel.wake_model,
        "adjacent_yolo": self.accel.adjacent_yolo,
        "adjacent_depth": self.accel.adjacent_depth,
        "adjacent_seg": self.accel.adjacent_seg,
      },
      "cores": {
        "voice": self.voice_core_pool(),
        "uploader": self.uploader_core_pool(),
        "loggerd": self.loggerd_core_pool(),
        "encoderd": self.encoderd_core_pool(),
        "camerad": self.camerad_core_pool(),
      },
      "dongle_prefix": self.dongle_prefix,
    }
