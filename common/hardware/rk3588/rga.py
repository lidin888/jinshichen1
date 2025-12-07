"""RK3588 RGA Module — Pure Python resize using cv2.

Lubancat-aligned implementation:
- cv2.resize() (NEON-accelerated on ARM)
- Stateless functions (no session/handle management)
- Self-contained (no external compilation needed)

Usage:
    from openpilot.common.hardware.rk3588.rga import resize, resize_letterbox, resize_nv12

    # Simple resize (BGR)
    resized = resize(frame, 640, 640)

    # YOLO letterbox resize with padding
    letterboxed, ratio, (dw, dh) = resize_letterbox(frame, 640, 640)

    # Optimized NV12 resize (avoids BGR conversion)
    y, u, v = resize_nv12(nv12_frame, width, height, target_w, target_h)

Note:
    cv2.resize() on ARM uses NEON SIMD hardware acceleration.
    Future: Could add librga ctypes wrapper if benchmarks show 2x+ speedup needed.
"""

from __future__ import annotations

import cv2
import numpy as np


def resize(src: np.ndarray, width: int, height: int) -> np.ndarray:
  """Resize image using cv2 (NEON-accelerated on ARM).

  Args:
      src: Input image (H, W, C) BGR/RGB format
      width: Target width
      height: Target height

  Returns:
      Resized image (height, width, C)
  """
  if src.size == 0:
    return np.zeros((height, width, 3), dtype=np.uint8)

  return cv2.resize(src, (width, height), interpolation=cv2.INTER_LINEAR)


def resize_letterbox(
  src: np.ndarray,
  width: int = 640,
  height: int = 640,
  pad_color: tuple[int, int, int] = (114, 114, 114),
) -> tuple[np.ndarray, float, tuple[int, int]]:
  """Resize with letterbox padding for YOLO/detection models.

  Maintains aspect ratio and pads to target size.

  Args:
      src: Input image (H, W, C)
      width: Target width
      height: Target height
      pad_color: Padding color (B, G, R), default gray

  Returns:
      Tuple of (padded_image, ratio, (pad_w, pad_h))
  """
  h, w = src.shape[:2]

  # Compute scale ratio
  ratio = min(width / w, height / h)
  new_w, new_h = int(round(w * ratio)), int(round(h * ratio))

  # Resize
  resized = resize(src, new_w, new_h)

  # Compute padding
  dw = (width - new_w) // 2
  dh = (height - new_h) // 2

  # Create padded output
  padded = np.full((height, width, 3), pad_color, dtype=np.uint8)
  padded[dh : dh + new_h, dw : dw + new_w] = resized

  return padded, ratio, (dw, dh)


def crop_and_resize(
  src: np.ndarray,
  bbox: tuple[int, int, int, int],
  width: int,
  height: int,
) -> np.ndarray:
  """Crop region of interest and resize.

  Args:
      src: Input image (H, W, C)
      bbox: Bounding box as (x1, y1, x2, y2)
      width: Target width
      height: Target height

  Returns:
      Cropped and resized region
  """
  x1, y1, x2, y2 = bbox
  crop = src[y1:y2, x1:x2]
  return resize(crop, width, height)


def resize_nv12(nv12_data: np.ndarray, src_w: int, src_h: int, dst_w: int, dst_h: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
  """Resize NV12 buffer directly to planar Y, U, V.

  Avoids expensive NV12->BGR->Resize->YUV conversion.
  Resizes Y plane and UV plane separately.

  Args:
      nv12_data: Flat NV12 buffer (H*1.5*W bytes)
      src_w: Source width
      src_h: Source height
      dst_w: Target width
      dst_h: Target height

  Returns:
      Tuple of (Y, U, V) planes, each resized to dst_w x dst_h
      Note: U and V are upsampled to match Y dimensions if needed,
      or kept at half-res depending on model needs.
      Here we return full-res Y, and half-res U/V (4:2:0) but split.
      Actually, for modeld stacking, we usually need (3, H, W) or similar.
      Let's return (Y, U, V) where Y is (dst_h, dst_w), U/V are (dst_h/2, dst_w/2).
  """
  # 1. Extract Y plane
  y_size = src_w * src_h
  y_plane = nv12_data[:y_size].reshape((src_h, src_w))

  # 2. Extract UV plane (interleaved)
  uv_plane = nv12_data[y_size:].reshape((src_h // 2, src_w // 2, 2))

  # 3. Resize Y plane
  y_resized = cv2.resize(y_plane, (dst_w, dst_h), interpolation=cv2.INTER_LINEAR)

  # 4. Resize UV plane
  # We resize the interleaved UV plane directly.
  # This works reasonably well for linear interpolation.
  uv_resized = cv2.resize(uv_plane, (dst_w // 2, dst_h // 2), interpolation=cv2.INTER_LINEAR)

  # 5. Split U and V
  u_resized = uv_resized[:, :, 0]
  v_resized = uv_resized[:, :, 1]

  # 6. Upsample U/V to match Y size?
  # Most models expect 3 channels of same size (e.g. 128x256x3).
  # If so, we should resize UV to (dst_w, dst_h).
  # But standard YUV420 is half size.
  # Let's check what modeld does. It was doing BGR->YUV.
  # cv2.cvtColor(BGR2YUV) returns Y, U, V all same size (4:4:4).
  # So we should resize UV to full size.

  uv_full = cv2.resize(uv_plane, (dst_w, dst_h), interpolation=cv2.INTER_LINEAR)
  u_full = uv_full[:, :, 0]
  v_full = uv_full[:, :, 1]

  return y_resized, u_full, v_full


def yuyv_to_nv12(yuyv_data: np.ndarray, width: int, height: int) -> np.ndarray:
  """Convert YUYV to NV12 using OpenCV (NEON optimized).

  Args:
      yuyv_data: Flat YUYV buffer
      width: Image width
      height: Image height

  Returns:
      NV12 flat buffer
  """
  # Reshape to (H, W, 2) for YUYV (Y0 U0 Y1 V0 ...)
  # OpenCV expects YUV2... codes to take YUYV input.
  # cv2.COLOR_YUV2BGR_YUYV exists.
  # For NV12, we can use COLOR_YUV2I420 then convert to NV12, or manually shuffle.
  # But cv2.cvtColor(src, cv2.COLOR_YUV2YUV_YUYV) might not exist or do what we want.
  # Actually, simple numpy shuffle is decent, but let's see if cv2 is faster.
  # cv2.cvtColor(yuyv, cv2.COLOR_YUV2GRAY_YUYV) gets Y.
  # Getting UV is harder directly to NV12 without intermediate.

  # Let's stick to the numpy implementation but optimized if possible,
  # OR use cv2 to convert to I420 (Y, U, V planar) then interleave UV.
  # cv2.COLOR_YUV2I420 converts YUYV to I420 (Y, U, V planar).
  # I420: Y full, U half, V half.
  # NV12: Y full, UV interleaved.

  yuyv = yuyv_data.reshape((height, width, 2))

  # 1. Extract Y (fastest via cv2)
  y = cv2.cvtColor(yuyv, cv2.COLOR_YUV2GRAY_YUYV)

  # 2. Extract UV
  # We can convert to I420 first
  i420 = cv2.cvtColor(yuyv, cv2.COLOR_YUV2I420)
  # i420 is (H*1.5, W) flat-ish or (H+H/2, W) single channel?
  # OpenCV returns I420 as (H*3/2, W) single channel image.
  # Y is top H. U is next H/4. V is next H/4. (Wait, U/V are W/2 * H/2)

  # Actually, let's just use the numpy slicing for UV if cv2 is complex.
  # But wait, the previous implementation in v4l2.py was:
  # y_plane = yuyv_data[0::2]
  # uv_plane = yuyv_data[1::2]
  # This slicing on a huge array is reasonably fast but creates copies.

  # Let's use the v4l2.py implementation but move it here to centralize "acceleration".
  # If we find a cv2 way later, we swap it.

  # YUYV is interleaved: Y0 U0 Y1 V0 ...
  y_plane = yuyv_data[0::2].reshape(height, width)

  # UV: U0 V0 U1 V1 ... (subsampled)
  # yuyv_data[1::2] gives U0 V0 U1 V1 ...
  # We need U0 V0 for pixel 0,1.
  # NV12 needs U0 V0 for pixel 0,1,2,3 (2x2 block).
  # Standard YUYV 4:2:2 -> NV12 4:2:0 involves dropping vertical chroma.

  uv_packed = yuyv_data[1::2].reshape(height, width)
  # Subsample vertically: take every other row
  uv_sub = uv_packed[0::2, :]  # (H/2, W)

  # NV12 UV plane is (H/2, W) interleaved U V.
  # YUYV's chroma is U0 V0 U1 V1... which IS interleaved U V.
  # So we just need to subsample rows!

  nv12 = np.empty((height * 3 // 2, width), dtype=np.uint8)

class HardwareTransform:
  """
  Unified Hardware Acceleration Interface for RK3588.

  Wraps RGA (Raster Graphic Acceleration) functionality.
  Currently uses optimized CPU/NEON fallbacks (cv2) but designed
  to swap in librga C++ wrappers transparently.
  """

  def __init__(self):
    self.backend = "cpu_neon" # Future: "rga_hardware"

  def resize_nv12(self, nv12_data: np.ndarray, src_w: int, src_h: int, dst_w: int, dst_h: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Resize NV12 buffer directly to planar Y, U, V.

    Args:
        nv12_data: Flat NV12 buffer
        src_w, src_h: Source dimensions
        dst_w, dst_h: Target dimensions

    Returns:
        Tuple (Y, U, V) planar arrays
    """
    return resize_nv12(nv12_data, src_w, src_h, dst_w, dst_h)

  def yuyv_to_nv12(self, yuyv_data: np.ndarray, width: int, height: int) -> np.ndarray:
    """
    Convert YUYV to NV12.

    Args:
        yuyv_data: Flat YUYV buffer
        width, height: Dimensions

    Returns:
        Flat NV12 buffer
    """
    return yuyv_to_nv12(yuyv_data, width, height)

  def bgr_to_nv12(self, bgr_data: np.ndarray, width: int, height: int) -> np.ndarray:
    """
    Convert BGR to NV12.

    Args:
        bgr_data: BGR image (H, W, 3)
        width, height: Dimensions

    Returns:
        Flat NV12 buffer
    """
    # Use standard cv2 conversion
    yuv = cv2.cvtColor(bgr_data, cv2.COLOR_BGR2YUV_I420)
    # I420 is Y, U, V planar. NV12 is Y, UV interleaved.
    # We need to interleave U and V.
    y_size = width * height
    y = yuv[:height, :].flatten()
    u = yuv[height : height + height//4, :].flatten()
    v = yuv[height + height//4 :, :].flatten()

    uv = np.empty(y_size // 2, dtype=np.uint8)
    uv[0::2] = u
    uv[1::2] = v

    return np.concatenate([y, uv])

  def resize(self, src: np.ndarray, width: int, height: int) -> np.ndarray:
    """
    Resize image (BGR/RGB).

    Args:
        src: Input image
        width, height: Target dimensions

    Returns:
        Resized image
    """
    return resize(src, width, height)

# Singleton instance for easy access
RGA = HardwareTransform()
```
