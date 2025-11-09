#!/usr/bin/env python3
"""
Line Detection Daemon (lined)

Runs in stereod pipeline to detect ALL lines (stop lines + lane lines) ONCE,
then publishes lineObjects for downstream consumers (TLSC, lane keeping, etc.).

Architecture Pattern (follows groundd/voxeld):
- Subscribes to: stereoObjects (camera stream trigger)
- Publishes to: lineObjects (detected lines with trackIds)
- Runs at: 20 Hz (same as groundd)
- Core allocation: Big cores for real-time performance

Line Types Detected:
- Stop lines (horizontal 0-10°) → TLSC uses for precise stopping
- Lane lines (vertical/diagonal 45-90°) → Lane keeping uses for boundaries
- Road edges (if applicable)

Integration:
  stereod → detects objects (YOLO)
     ↓
  lined → detects lines (Hough) → publishes lineObjects
     ↓
  TLSC → uses stop lines
  Lane keeping → uses lane lines
"""

import cv2
import time
from typing import Optional, List, Tuple
import numpy as np

from cereal import messaging
from openpilot.common.params import Params
from openpilot.common.realtime import config_realtime_process, Ratekeeper
from openpilot.system.hardware import BIG_CORES
from openpilot.common.swaglog import cloudlog

from openpilot.selfdrive.lined.controller import LinedController

logger = cloudlog.getLogger(__name__)


class LinedDaemon:
  """
  Line detection daemon - processes camera frames to detect stop/lane lines.

  Follows groundd/voxeld pattern:
  - Real-time processing on big cores
  - Publishes lineObjects message
  - 20 Hz update rate
  """

  def __init__(self):
    self.params = Params()

    # Message queue setup - subscribe to stereod output
    self.sm = messaging.SubMaster([
      'stereoObjects',      # Trigger: stereo frame processed
      'carState'            # Vehicle state for conditional processing
    ])
    self.pm = messaging.PubMaster(['lineObjects'])

    # Rate keeper (20 Hz like groundd)
    self.rk = Ratekeeper(20, print_delay_threshold=None)

    # VisionIPC clients for stereod data
    from msgq.visionipc import VisionIpcClient, VisionStreamType
    self.vipc_client_left = VisionIpcClient("camerad", VisionStreamType.VISION_STREAM_STEREO_LEFT, True)
    self.vipc_client_depth = VisionIpcClient("camerad", VisionStreamType.VISION_STREAM_STEREO_DEPTH, True)

    # Line detection controller
    self.controller = LinedController()

    # State
    self.frame_count = 0
    self.enabled = True

    logger.info("✅ lined daemon initialized (using stereod pipeline)")

  def _should_process(self) -> bool:
    """Check if we should process this frame"""
    if not self.enabled:
      return False

    # Wait for stereo processing to complete
    if not self.sm.updated['stereoObjects']:
      return False

    # Optional: Skip if vehicle stopped (save CPU)
    if self.sm.seen['carState']:
      if self.sm['carState'].vEgo < 0.5:  # < 0.5 m/s
        return False

    return True

  def _get_stereo_data(self) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
    """
    Get rectified left frame + depth map from stereod pipeline via VisionIPC.

    Returns:
      Tuple of (left_frame_bgr, depth_map) or (None, None)
    """
    try:
      # Get left rectified frame
      left_buf = self.vipc_client_left.recv()
      if left_buf is None:
        return None, None

      # Get depth map
      depth_buf = self.vipc_client_depth.recv()
      if depth_buf is None:
        return None, None

      # Convert to numpy arrays
      # Left frame: YUV → BGR
      left_yuv = left_buf.data.reshape((left_buf.height, left_buf.width, -1))
      left_bgr = cv2.cvtColor(left_yuv, cv2.COLOR_YUV2BGR_I420)

      # Depth map: Already float32 distance values
      depth_map = depth_buf.data.reshape((depth_buf.height, depth_buf.width))

      return left_bgr, depth_map

    except Exception as e:
      logger.error(f"Failed to get stereo data from VisionIPC: {e}")
      return None, None

  def _publish_line_objects(self, detected_lines: List, processing_time_ms: float) -> None:
    """
    Publish lineObjects message with both stop lines and polynomial lane lines.

    Compatible with modelV2.laneLines format (XYZTData with 33 points).

    Args:
      detected_lines: List of DetectedLine objects from controller
      processing_time_ms: Processing time in milliseconds
    """
    msg = messaging.new_message('lineObjects')
    line_msg = msg.lineObjects

    # Set metadata
    line_msg.mdMonoTime = int(time.monotonic() * 1e9)
    line_msg.frameCount = self.frame_count
    line_msg.processingTimeMs = processing_time_ms

    if self.sm.seen['carState']:
      line_msg.carStateMonoTime = self.sm['carState'].logMonoTime

    # Populate stop lines (Hough straight lines for TLSC)
    stop_lines = [line for line in detected_lines if line.line_type.name == 'HORIZONTAL']
    stop_list = line_msg.init('stopLines', len(stop_lines))
    for idx, line in enumerate(stop_lines):
      obj = stop_list[idx]

      # Line geometry
      obj.x1 = int(line.x1)
      obj.y1 = int(line.y1)
      obj.x2 = int(line.x2)
      obj.y2 = int(line.y2)
      obj.length = float(line.length)
      obj.prob = 1.0  # Confidence (from Hough threshold)

      # 3D projection (if available)
      if hasattr(line, 'distance'):
        obj.distance = float(line.distance)  # type: ignore
        obj.lateralOffset = float(line.lateral_offset)  # type: ignore
      else:
        obj.distance = 0.0
        obj.lateralOffset = 0.0

      # Tracking (future: add trackId for persistent line tracking)
      obj.trackId = 0  # TODO: Implement line tracking

    # Populate polynomial lane lines (compatible with modelV2.laneLines)
    # Format: [left, right] (2 lanes)
    lane_lines = []
    lane_probs = []

    if self.controller.left_lane is not None:
      lane_lines.append(self.controller.left_lane)
      lane_probs.append(self.controller.left_lane.prob)

    if self.controller.right_lane is not None:
      lane_lines.append(self.controller.right_lane)
      lane_probs.append(self.controller.right_lane.prob)

    if lane_lines:
      lane_list = line_msg.init('laneLines', len(lane_lines))
      for idx, lane in enumerate(lane_lines):
        # XYZTData format (33 points)
        lane_obj = lane_list[idx]
        lane_obj.x = lane.x.tolist()  # Lateral position (meters)
        lane_obj.y = lane.y.tolist()  # Longitudinal position (meters, forward)
        lane_obj.z = lane.z.tolist()  # Vertical position (meters, up)
        lane_obj.t = [0.0] * 33  # Time (not used for static geometry)

      # Lane line probabilities
      line_msg.laneLinesProb = lane_probs

    self.pm.send('lineObjects', msg)

  def _map_line_type(self, line_type) -> int:
    """Map LineType enum to cereal enum"""
    # TODO: Add LineType enum to cereal/log.capnp
    type_map = {
      'HORIZONTAL': 0,  # Stop line
      'VERTICAL': 1,    # Lane line (straight)
      'DIAGONAL': 2,    # Lane line (angled)
      'UNKNOWN': 3,
    }
    return type_map.get(line_type.name, 3)

  def run(self) -> None:
    """Main daemon loop (20 Hz)"""
    logger.info("Starting line detection daemon (20 Hz)")

    while True:
      self.rk.keep_time()

      # Update subscribers
      self.sm.update(0)

      # Check if should process
      if not self._should_process():
        # Publish empty message
        self._publish_line_objects([], 0.0)
        continue

      # Get stereo data (left rectified + depth map)
      left_frame, depth_map = self._get_stereo_data()

      if left_frame is None or depth_map is None:
        self._publish_line_objects([], 0.0)
        continue

      # Run line detection with depth projection
      try:
        start_time = time.time()
        result = self.controller.detect_lines(left_frame, depth_map)
        processing_time = (time.time() - start_time) * 1000  # ms

        # Publish results
        self._publish_line_objects(result.all_lines, processing_time)

        self.frame_count += 1

        # Log stats periodically
        if self.frame_count % 100 == 0:
          logger.info(f"lined: Frame {self.frame_count}, "
                     f"{len(result.horizontal_lines)} stop lines, "
                     f"{len(result.vertical_lines) + len(result.diagonal_lines)} lane lines, "
                     f"{processing_time:.1f}ms")

      except Exception as e:
        logger.error(f"Line detection failed: {e}")
        self._publish_line_objects([], 0.0)


def main():
  """Main entry point"""
  # Configure for real-time processing on big cores
  config_realtime_process(BIG_CORES, 54)  # Priority 54 (after groundd at 53)

  daemon = LinedDaemon()
  daemon.run()


if __name__ == "__main__":
  main()
