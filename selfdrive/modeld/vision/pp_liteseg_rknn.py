"""
PP-LiteSeg RKNN wrapper for RK3588 NPU road segmentation.

Model: PP-LiteSeg trained on Cityscapes dataset
Input: [1, 3, 512, 512] RGB image
Output: [1, 19, 512, 512] segmentation logits (19 classes)

Classes:
  0: road, 1: sidewalk, 2: building, 3: wall, 4: fence,
  5: pole, 6: traffic light, 7: traffic sign, 8: vegetation,
  9: terrain, 10: sky, 11: person, 12: rider, 13: car,
  14: truck, 15: bus, 16: train, 17: motorcycle, 18: bicycle
"""

import numpy as np
import cv2
from pathlib import Path
from rknnlite.api import RKNNLite

from openpilot.selfdrive.modeld.vision.rga_wrapper import RGA


def get_road_seg_rknn_path() -> Path:
  # Use local relative path or absolute path if installed
  val = Path("/data/models/pp_liteseg_rk3588.rknn")
  if not val.exists():
    # Fallback to local source tree for development
    val = Path(__file__).parents[2] / "models/pp_liteseg_rk3588.rknn"
  return val


class PPLiteSegRKNN:
  """PP-LiteSeg semantic segmentation using RKNN Lite for RK3588."""

  # Cityscapes class labels
  CLASSES = [
    'road',
    'sidewalk',
    'building',
    'wall',
    'fence',
    'pole',
    'traffic_light',
    'traffic_sign',
    'vegetation',
    'terrain',
    'sky',
    'person',
    'rider',
    'car',
    'truck',
    'bus',
    'train',
    'motorcycle',
    'bicycle',
  ]

  # Class IDs we care about for driving
  ROAD_ID = 0
  SIDEWALK_ID = 1
  PERSON_ID = 11
  CAR_ID = 13

  def __init__(self, model_path: str | None = None, input_size: tuple = (512, 512), core_mask: int = RKNNLite.NPU_CORE_0):
    """
    Initialize PP-LiteSeg RKNN model.

    Args:
        model_path: Path to .rknn model file. If None, uses platform default.
        input_size: (width, height) for model input
        core_mask: NPU core to use (0, 1, 2, or combination)
    """
    resolved_path = Path(model_path) if model_path else get_road_seg_rknn_path()
    self.model_path = resolved_path
    if not self.model_path.exists():
      raise FileNotFoundError(f"RKNN model not found: {self.model_path}")

    self.input_size = input_size  # (W, H)
    self.core_mask = core_mask

    # Initialize RGA
    self.rga = RGA()

    # Initialize RKNN Lite
    self.rknn = RKNNLite(verbose=False)

    print(f"✅ Loading PP-LiteSeg RKNN model: {self.model_path.name}")
    ret = self.rknn.load_rknn(str(self.model_path))
    if ret != 0:
      raise RuntimeError(f"Load RKNN model failed! ret={ret}")

    # Initialize runtime
    ret = self.rknn.init_runtime(core_mask=self.core_mask)
    if ret != 0:
      raise RuntimeError(f"Init RKNN runtime failed! ret={ret}")

    print(f"✅ PP-LiteSeg RKNN initialized on NPU core {bin(core_mask)}")

  def preprocess(self, frame_bgr: np.ndarray) -> np.ndarray:
    """
    Preprocess frame for PP-LiteSeg inference.

    Args:
        frame_bgr: Input frame in BGR format (H, W, 3)

    Returns:
        Preprocessed tensor [1, 3, 512, 512] in RGB format
    """
    # Resize to model input size using RGA
    target_w, target_h = self.input_size
    # Create output buffer
    # RGA fallback to CV2 handles color? No, my wrappers are strict about parity or fallback behavior.
    # rga_wrapper.resize(cv2 fallback) does NOT do color conversion.
    # RGA hardware path: If I implement it right, it can do resize.
    # Let's keep it simple: Resize BGR -> BGR, then convert BGR -> RGB.

    resized = np.zeros((target_h, target_w, 3), dtype=np.uint8)
    self.rga.resize(frame_bgr, frame_bgr.shape[:2], resized, (target_h, target_w))

    # BGR → RGB
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)

    # Normalize to [0, 1] and transpose to NCHW
    normalized = rgb.astype(np.float32) / 255.0
    transposed = np.transpose(normalized, (2, 0, 1))  # HWC → CHW
    batched = np.expand_dims(transposed, axis=0)  # CHW → NCHW

    return batched

  def infer(self, frame_bgr: np.ndarray) -> np.ndarray:
    """
    Run semantic segmentation inference.

    Args:
        frame_bgr: Input frame in BGR format (H, W, 3)

    Returns:
        Segmentation mask (H, W) with class IDs [0-18]
    """
    # Preprocess
    input_tensor = self.preprocess(frame_bgr)

    # Inference
    outputs = self.rknn.inference(inputs=[input_tensor])
    if outputs is None or len(outputs) == 0:
      raise RuntimeError("RKNN inference failed!")

    # Output shape: [1, 19, 512, 512]
    logits = outputs[0]

    # Get class with max logit per pixel
    # logits shape: [1, 19, H, W] → [H, W]
    seg_mask = np.argmax(logits[0], axis=0).astype(np.uint8)

    # Resize to original frame size if needed
    if seg_mask.shape != frame_bgr.shape[:2]:
      seg_mask = cv2.resize(seg_mask, (frame_bgr.shape[1], frame_bgr.shape[0]), interpolation=cv2.INTER_NEAREST)

    return seg_mask

  def get_road_mask(self, seg_mask: np.ndarray, include_sidewalk: bool = False) -> np.ndarray:
    """
    Extract binary road mask from segmentation.

    Args:
        seg_mask: Segmentation mask with class IDs
        include_sidewalk: Whether to include sidewalk as drivable

    Returns:
        Binary road mask (True = road)
    """
    road_mask = seg_mask == self.ROAD_ID

    if include_sidewalk:
      road_mask |= seg_mask == self.SIDEWALK_ID

    return road_mask

  def release(self):
    """Release RKNN resources."""
    if hasattr(self, 'rknn'):
      self.rknn.release()


# Example usage
if __name__ == '__main__':
  import sys

  if len(sys.argv) < 2:
    print("Usage: python pp_liteseg_rknn.py <image_path>")
    print("  Will use default model: /data/models/pp_liteseg_rk3588.rknn")
    sys.exit(1)

  image_path = sys.argv[1]
  model_path = "/data/models/pp_liteseg_rk3588.rknn"

  # Load model
  seg = PPLiteSegRKNN(model_path)

  # Load image
  frame = cv2.imread(image_path)
  if frame is None:
    print(f"Failed to load image: {image_path}")
    sys.exit(1)

  print(f"Input image shape: {frame.shape}")

  # Run inference
  import time

  start = time.time()
  seg_mask = seg.infer(frame)
  elapsed = (time.time() - start) * 1000
  print(f"Inference time: {elapsed:.1f}ms")
  print(f"Segmentation mask shape: {seg_mask.shape}")
  print(f"Unique classes: {np.unique(seg_mask)}")

  # Get road mask
  road_mask = seg.get_road_mask(seg_mask)
  road_pixels = np.sum(road_mask)
  total_pixels = road_mask.size
  road_percentage = (road_pixels / total_pixels) * 100
  print(f"Road coverage: {road_percentage:.1f}% ({road_pixels}/{total_pixels} pixels)")

  # Visualize (colorize segmentation)
  colors = np.array(
    [
      [128, 64, 128],  # 0: road (purple)
      [244, 35, 232],  # 1: sidewalk (pink)
      [70, 70, 70],  # 2: building (gray)
      [102, 102, 156],  # 3: wall
      [190, 153, 153],  # 4: fence
      [153, 153, 153],  # 5: pole
      [250, 170, 30],  # 6: traffic light
      [220, 220, 0],  # 7: traffic sign
      [107, 142, 35],  # 8: vegetation (green)
      [152, 251, 152],  # 9: terrain
      [70, 130, 180],  # 10: sky (blue)
      [220, 20, 60],  # 11: person (red)
      [255, 0, 0],  # 12: rider
      [0, 0, 142],  # 13: car (dark blue)
      [0, 0, 70],  # 14: truck
      [0, 60, 100],  # 15: bus
      [0, 80, 100],  # 16: train
      [0, 0, 230],  # 17: motorcycle
      [119, 11, 32],  # 18: bicycle
    ],
    dtype=np.uint8,
  )

  seg_colored = colors[seg_mask]
  seg_colored_bgr = cv2.cvtColor(seg_colored, cv2.COLOR_RGB2BGR)

  # Blend with original
  blended = cv2.addWeighted(frame, 0.6, seg_colored_bgr, 0.4, 0)

  # Save results
  output_path = "pp_liteseg_result.jpg"
  cv2.imwrite(output_path, blended)
  print(f"✅ Result saved to: {output_path}")

  # Cleanup
  seg.release()
