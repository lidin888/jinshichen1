from __future__ import annotations

from typing import Any

# Delegate core management to hardware layer
from openpilot.common.hardware.rk3588.cores import get_core_manager


class RK3588PlatformConfig:
  """RK3588 platform defaults. Extend/adjust for new SoCs in sibling configs."""

  name = "rk3588"

  # Core pools - delegate to hardware layer
  def voice_core_pool(self) -> list[int]:
    return get_core_manager().get_pool("VOICE_CORE_POOL", default="little")

  def uploader_core_pool(self) -> list[int]:
    return get_core_manager().get_pool("UPLOADER_CORE_POOL", default="little")

  def loggerd_core_pool(self) -> list[int]:
    return get_core_manager().get_pool("LOGGERD_CORE_POOL", default="0,1,2,3")

  def encoderd_core_pool(self) -> list[int]:
    return get_core_manager().get_pool("ENCODER_CORE_POOL", default="3")

  def camerad_core_pool(self) -> list[int]:
    return get_core_manager().get_pool("CAMERAD_CORE_POOL", default="6")

  # Audio defaults
  class audio:
    # Sink hints for MAX98357/I2S0-style devices
    default_sink_hints = (
      "i2s",
      "i2s0",
      "i2s-hifi",
      "i2s0-8ch",
      "max983",
      "max98357",
      "rk3588",
      "audio-i2s",
      "simple-audio-card",
      "rk809",
    )

    # Mic/capture defaults (webcam mic)
    default_capture_hint = "webcam"

  # Camera defaults (device nodes)
  class cameras:
    road = "/dev/video0"
    driver = "/dev/video4"
    left_adjacent = "/dev/video2"
    right_adjacent = "/dev/video3"

    # Placeholder formats; daemons can still probe/override
    preferred_format = "NV12"

  # Accelerator/model identifiers (used by allocators / capabilities)
  class accel:
    axcl_device = "pcie_axcl"
    hailo_device = "pcie_hailo"
    whisper_model = "whisper_tiny_ax650n.axmodel"
    wake_model = "hello_pilot.ppn"
    adjacent_yolo = "yolov8s_adjacent.axmodel"
    adjacent_depth = "depth_anything_ax650n.axmodel"
    adjacent_seg = "adjacent_seg.axmodel"
    road_seg_rknn = "pp_liteseg_rk3588.rknn"
    road_seg_axcl = "pp_liteseg_ax650n.axmodel"

  # Platform ID
  dongle_prefix = "rk3588"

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
