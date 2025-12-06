from __future__ import annotations

from pathlib import Path
from typing import Mapping

try:
  from PIL import Image, ImageDraw, ImageFont
except ImportError:  # Pillow optional
  Image = None  # type: ignore
  ImageDraw = None  # type: ignore
  ImageFont = None  # type: ignore

DEFAULT_SIZE = (640, 160)
BACKGROUND = (10, 10, 10)
TEXT_COLOR = (255, 255, 255)
FONT_SIZE = 28
LINE_HEIGHT = 32
PADDING = 12


def generate_overlay_image(metadata: Mapping[str, object], output_path: Path) -> None:
  """Render a simple telemetry strip (speed, peak g, overrides) onto a PNG."""
  if Image is None or ImageDraw is None:
    return

  img = Image.new('RGB', DEFAULT_SIZE, BACKGROUND)
  draw = ImageDraw.Draw(img)
  try:
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", FONT_SIZE)
  except Exception:
    font = ImageFont.load_default()

  lines = [
    f"Speed: {metadata.get('v_ego_mps', 0.0) * 3.6:.1f} km/h",
    f"Peak G: {metadata.get('peak_g', metadata.get('g', 0.0)):.2f}  |  Peak Jerk: {metadata.get('peak_jerk', 0.0):.2f}",
    f"OP Enabled: {metadata.get('openpilot_enabled', False)}  Active: {metadata.get('openpilot_active', False)}",
    f"Driver Overrides – Steering: {metadata.get('driver_steering_override', False)}  Gas: {metadata.get('driver_gas_override', False)}  Brake: {metadata.get('driver_brake_override', False)}",
    f"Pedals – Gas: {metadata.get('gas_fraction', 0.0):.2f}  Brake: {metadata.get('brake_fraction', 0.0):.2f}  Torque: {metadata.get('steering_torque_nm', 0.0):.1f} Nm",
  ]

  y = PADDING
  for line in lines:
    draw.text((PADDING, y), line, fill=TEXT_COLOR, font=font)
    y += LINE_HEIGHT

  output_path.parent.mkdir(parents=True, exist_ok=True)
  img.save(output_path)
