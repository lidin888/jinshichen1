#!/usr/bin/env python3
"""
Voxel daemon for unknown obstacle detection and tracking.

Responsibilities:
  * Subscribe to stereo depth maps (XYZ point clouds)
  * Subscribe to YOLO detections (to suppress known objects)
  * Perform voxel clustering (spatial detection)
  * Track clusters temporally (SORT-based tracking)
  * Classify by geometry (unknown, tollGate, bump, debris)
  * Publish voxelObjects for gridd/groundd integration

Architecture:
  Spatial detection → YOLO fusion → Temporal tracking → Classification → Publish
"""

from __future__ import annotations

import os
import time
import logging
from typing import Sequence
from collections import defaultdict, deque
from dataclasses import dataclass

import numpy as np
import cereal.messaging as messaging
from cereal import log
from msgq.visionipc import VisionIpcClient, VisionStreamType
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper

from .debris_tracker import DebrisDetection, DebrisTrack, DebrisTracker


# Environment configuration
EOP_DEBRIS_ENABLED = "EOPDebrisEnabled"
EOP_DEBRIS_AVAILABLE = "EOPDebrisAvailable"
DEBRIS_SIZE = tuple(float(x) for x in os.getenv("DEBRIS_SIZE", "0.4,0.4,0.4").replace("x", ",").split(","))
DEBRIS_MAX_DISTANCE = float(os.getenv("DEBRIS_MAX_DISTANCE", "30.0"))
DEBRIS_MIN_POINTS = int(os.getenv("DEBRIS_MIN_POINTS", "80"))
DEBRIS_GROUND_Y_MAX = float(os.getenv("DEBRIS_GROUND_Y_MAX", "2.0"))
DEBRIS_SKY_Y_MIN = float(os.getenv("DEBRIS_SKY_Y_MIN", "-0.2"))
DEBRIS_LATERAL_LIMIT = float(os.getenv("DEBRIS_LATERAL_LIMIT", "12.0"))
DEBRIS_IOU_SUPPRESS = float(os.getenv("DEBRIS_IOU_SUPPRESS", "0.2"))
DEBRIS_PROB = float(os.getenv("DEBRIS_PROB", "0.45"))
DEBRIS_TRACKER_MAX_AGE = int(os.getenv("DEBRIS_TRACKER_MAX_AGE", "5"))
DEBRIS_TRACKER_MIN_HITS = int(os.getenv("DEBRIS_TRACKER_MIN_HITS", "3"))
DEBRIS_TRACKER_IOU_THRESHOLD = float(os.getenv("DEBRIS_TRACKER_IOU_THRESHOLD", "0.1"))
DEBRIS_TRACKER_MAX_DISTANCE = float(os.getenv("DEBRIS_TRACKER_MAX_DISTANCE", "5.0"))

logger = logging.getLogger(__name__)


def box_iou_2d(box_a: tuple[float, float, float, float], box_b: tuple[float, float, float, float]) -> float:
  """Compute 2D IOU between two pixel bounding boxes."""
  ax1, ay1, ax2, ay2 = box_a
  bx1, by1, bx2, by2 = box_b

  inter_x1 = max(ax1, bx1)
  inter_y1 = max(ay1, by1)
  inter_x2 = min(ax2, bx2)
  inter_y2 = min(ay2, by2)

  if inter_x2 <= inter_x1 or inter_y2 <= inter_y1:
    return 0.0

  inter_area = (inter_x2 - inter_x1) * (inter_y2 - inter_y1)
  area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
  area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
  denom = area_a + area_b - inter_area

  return inter_area / denom if denom > 1e-6 else 0.0


def classify_voxel_cluster(centroid: np.ndarray, extent: np.ndarray) -> log.CameraObject.ObstacleType:
  """
  Classify voxel cluster by 3D geometry.

  Args:
    centroid: (x, y, z) in camera frame (meters)
    extent: (width_x, height_y, length_z) in meters

  Returns:
    ObstacleType enum value
  """
  x, y, z = centroid
  width, height, length = extent

  # Overhead obstacle (toll gate, low bridge)
  if y > 1.5 and width > 2.0:
    return log.CameraObject.ObstacleType.tollGate

  # Ground-based obstacles (static)
  if y < 0.3:  # On or near ground
    # Speed bump: wide, short, low
    if width > 2.0 and 0.3 < length < 1.5 and 0.05 < height < 0.25:
      return log.CameraObject.ObstacleType.speedBump
    # Bump: small irregularity
    elif height < 0.2:
      return log.CameraObject.ObstacleType.bump
    # Debris: taller object on ground
    elif height > 0.4:
      return log.CameraObject.ObstacleType.debris

  # Default: unknown
  return log.CameraObject.ObstacleType.unknown


@dataclass
class DebrisBoundingBox:
  """Container describing a clustered obstacle in camera space."""

  centroid: np.ndarray  # (x, y, z) camera coordinates in metres
  extent: np.ndarray  # axis-aligned size along x/y/z in metres
  pixel_bounds: tuple[int, int, int, int]  # x_min, y_min, x_max, y_max in pixels
  num_points: int


_NEIGHBOUR_OFFSETS = (
  (1, 0, 0),
  (-1, 0, 0),
  (0, 1, 0),
  (0, -1, 0),
  (0, 0, 1),
  (0, 0, -1),
)


def debris_obstacles(
  points: np.ndarray,
  pixel_coords: np.ndarray,
  W: int,
  H: int,
  voxel_size: Sequence[float] = (0.4, 0.4, 0.4),
  min_points: int = 80,
) -> list[DebrisBoundingBox]:
  """Cluster sparse 3D points into coarse debris obstacles.

  Args:
    points: Nx3 float array of XYZ coordinates (metres).
    pixel_coords: Nx2 int array of (x, y) coordinates.
    W, H: Width and height of the (possibly downsampled) frame.
    voxel_size: Size of each voxel along x/y/z (metres).
    min_points: Minimum number of points inside a cluster to keep it.

  Returns:
    A list of clustered bounding boxes sorted by increasing depth.
  """

  if points.shape[0] < min_points:
    return []

  voxel_size_arr = np.asarray(voxel_size, dtype=np.float32)
  xs = pixel_coords[:, 0]
  ys = pixel_coords[:, 1]

  voxel_coords = np.floor(points / voxel_size_arr).astype(np.int32)
  occupied = defaultdict(list)
  for idx, key in enumerate(map(tuple, voxel_coords)):
    occupied[key].append(idx)

  clusters: list[DebrisBoundingBox] = []
  visited = set()
  for key in occupied.keys():
    if key in visited:
      continue
    queue = deque([key])
    visited.add(key)
    cluster_indices: list[int] = []

    while queue:
      vk = queue.popleft()
      cluster_indices.extend(occupied[vk])
      for dx, dy, dz in _NEIGHBOUR_OFFSETS:
        neighbour = (vk[0] + dx, vk[1] + dy, vk[2] + dz)
        if neighbour in occupied and neighbour not in visited:
          visited.add(neighbour)
          queue.append(neighbour)

    if len(cluster_indices) < min_points:
      continue

    cluster_points = points[cluster_indices]
    if not np.isfinite(cluster_points).all():
      cluster_points = cluster_points[np.isfinite(cluster_points).all(axis=1)]
    if cluster_points.size == 0:
      continue

    centroid = np.mean(cluster_points, axis=0)
    min_corner = np.min(cluster_points, axis=0)
    max_corner = np.max(cluster_points, axis=0)
    extent = np.maximum(max_corner - min_corner, 1e-2)

    cluster_pixels_x = xs[cluster_indices]
    cluster_pixels_y = ys[cluster_indices]
    x_min = int(np.clip(cluster_pixels_x.min(), 0, W - 1))
    x_max = int(np.clip(cluster_pixels_x.max(), 0, W - 1))
    y_min = int(np.clip(cluster_pixels_y.min(), 0, H - 1))
    y_max = int(np.clip(cluster_pixels_y.max(), 0, H - 1))

    if x_max <= x_min:
      x_max = min(W - 1, x_min + 1)
    if y_max <= y_min:
      y_max = min(H - 1, y_min + 1)

    clusters.append(
      DebrisBoundingBox(
        centroid=centroid,
        extent=extent,
        pixel_bounds=(x_min, y_min, x_max, y_max),
        num_points=len(cluster_indices),
      )
    )

  clusters.sort(key=lambda c: c.centroid[2])
  return clusters


class DebrisD:
  """Debris daemon for unknown obstacle detection and tracking."""

  def __init__(self) -> None:
    self.params = Params()

    # Check if enabled
    if not self._param_enabled():
      logger.info("DebrisD: disabled via EPVoxelEnabled parameter")
      self._set_available(False)
      raise SystemExit(0)

    # Setup messaging
    self.pm = messaging.PubMaster(["voxelObjects"])
    self.sm = messaging.SubMaster(
      [
        "stereoObjects",  # YOLO detections for suppression
      ]
    )

    # Setup VisionIPC for stereo depth map
    self.depth_client: VisionIpcClient | None = None
    self._setup_vision_client()

    # Camera constants for lazy projection (RK3588 Stereo specs)
    self.focal_px = float(os.getenv("STEREO_FOCAL_PX", "1400.0"))  # Fallback
    self.baseline_m = float(os.getenv("STEREO_BASELINE_M", "0.08"))
    self.cx = 960.0
    self.cy = 600.0
    self._load_camera_params()

    # Initialize tracker
    self.tracker = DebrisTracker(
      max_age=DEBRIS_TRACKER_MAX_AGE,
      min_hits=DEBRIS_TRACKER_MIN_HITS,
      iou_threshold=DEBRIS_TRACKER_IOU_THRESHOLD,
      max_distance=DEBRIS_TRACKER_MAX_DISTANCE,
    )

    self.frame_count = 0
    self.last_update = time.monotonic()
    self.log_counter = 0

    self._set_available(True)
    logger.info("DebrisD initialized: debris_size=%s max_dist=%.1fm tracker_max_age=%d", DEBRIS_SIZE, DEBRIS_MAX_DISTANCE, DEBRIS_TRACKER_MAX_AGE)

  def _param_enabled(self) -> bool:
    """Check if debrisd is enabled via params."""
    try:
      return self.params.get_bool(EOP_DEBRIS_ENABLED)
    except Exception:
      return True  # Default enabled

  def _set_available(self, available: bool) -> None:
    """Set availability status in params."""
    try:
      self.params.put_bool(EOP_DEBRIS_AVAILABLE, available)
    except Exception:
      pass

  def _setup_vision_client(self) -> None:
    """Initialize VisionIPC client for stereo depth map."""
    try:
      client = VisionIpcClient("stereod", VisionStreamType.VISION_STREAM_STEREO_DEPTH, True, None)
      if client.connect(False):
        self.depth_client = client
        logger.info("Connected to stereo depth stream")
      else:
        logger.warning("Failed to connect to stereo depth stream")
    except Exception as e:
      logger.warning("VisionIPC setup failed: %s", e)

  def _load_camera_params(self) -> None:
    """Load stereo camera parameters from Params."""
    try:
      calib_bytes = self.params.get("StereoCalibrationParams")
      if calib_bytes:
        import json

        data = json.loads(calib_bytes)
        # M1 = [[fx, 0, cx], [0, fy, cy], [0, 0, 1]]
        self.focal_px = data['M1'][0][0]
        self.cx = data['M1'][0][2]
        self.cy = data['M1'][1][2]
        self.baseline_m = np.linalg.norm(data['T'])
        logger.info("Loaded camera params from Params: f=%.1f px, B=%.3f m", self.focal_px, self.baseline_m)
    except Exception as e:
      logger.warning("Failed to load camera params: %s", e)

  def _read_depth_map(self) -> np.ndarray | None:
    """Read Depth map from VisionIPC client.

    In stereod, depth map is published as NV12 where Y-channel is depth.
    Returns:
      (H, W) float32 array with Z (forward distance) in meters, or None if unavailable
    """
    if self.depth_client is None:
      return None

    buf = self.depth_client.recv()
    if buf is None:
      return None

    try:
      # Depth is stored in Y-plane of NV12 frame
      # depth_val = (1.0 - z/MAX_DEPTH) * 255
      MAX_DEPTH = 60.0
      frame_data = np.frombuffer(buf.data, dtype=np.uint8, count=buf.width * buf.height)
      depth_map_y = frame_data.reshape((buf.height, buf.width)).astype(np.float32)

      # Back-calculate Z in meters
      # z = MAX_DEPTH * (1.0 - depth_val / 255.0)
      z_map = MAX_DEPTH * (1.0 - depth_map_y / 255.0)
      # Mask values where depth_val was 0 (min depth or invalid)
      z_map[depth_map_y >= 254] = np.nan
      return z_map
    except Exception as e:
      logger.warning("Failed to read depth map: %s", e)
      return None

  def _project_sparse_depth(self, z_values: np.ndarray, u_coords: np.ndarray, v_coords: np.ndarray) -> np.ndarray:
    """Project only selected pixels to XYZ."""
    x_values = (u_coords - self.cx) * z_values / self.focal_px
    y_values = (v_coords - self.cy) * z_values / self.focal_px
    return np.stack([x_values, y_values, z_values], axis=-1).astype(np.float32)

  def _get_yolo_boxes(self) -> list[tuple[float, float, float, float]]:
    """Extract YOLO bounding boxes for suppression."""
    if not self.sm.updated["stereoObjects"]:
      return []

    stereo_objs = self.sm["stereoObjects"].objects
    if not stereo_objs:
      return []

    boxes = []
    for obj in stereo_objs:
      if len(obj.x) >= 2 and len(obj.y) >= 2:
        boxes.append((float(obj.x[0]), float(obj.y[0]), float(obj.x[1]), float(obj.y[1])))

    return boxes

  def _suppress_by_yolo(
    self,
    clusters: list[DebrisBoundingBox],
    yolo_boxes: list[tuple[float, float, float, float]],
  ) -> tuple[list[DebrisBoundingBox], int]:
    """
    Suppress voxel clusters that overlap with YOLO detections.

    Args:
      clusters: Raw voxel clusters
      yolo_boxes: YOLO bounding boxes [(x1, y1, x2, y2), ...]

    Returns:
      Filtered clusters and count of suppressed clusters
    """
    if not yolo_boxes:
      return clusters, 0

    filtered = []
    suppressed_count = 0

    for cluster in clusters:
      x_min, y_min, x_max, y_max = cluster.pixel_bounds
      voxel_box = (float(x_min), float(y_min), float(x_max), float(y_max))

      # Check overlap with any YOLO box
      overlaps = any(box_iou_2d(voxel_box, yolo_box) > DEBRIS_IOU_SUPPRESS for yolo_box in yolo_boxes)

      if overlaps:
        suppressed_count += 1
      else:
        filtered.append(cluster)

    return filtered, suppressed_count

  def _clusters_to_detections(self, clusters: list[DebrisBoundingBox]) -> list[DebrisDetection]:
    """Convert debris clusters to detection objects."""
    detections = []

    for cluster in clusters:
      detections.append(
        DebrisDetection(
          centroid=cluster.centroid.copy(),
          extent=cluster.extent.copy(),
          pixel_bounds=cluster.pixel_bounds,
          num_points=cluster.num_points,
          prob=DEBRIS_PROB,
        )
      )

    return detections

  def _tracks_to_message(
    self,
    tracks: list[DebrisTrack],
    total_clusters: int,
    yolo_suppressed: int,
  ) -> messaging.messaging_pyx.Message:
    """Convert tracks to voxelObjects cereal message."""
    msg = messaging.new_message("voxelObjects")
    msg.voxelObjects.timestamp = int(time.monotonic() * 1e9)
    msg.voxelObjects.totalClusters = total_clusters
    msg.voxelObjects.yoloSuppressed = yolo_suppressed
    msg.voxelObjects.tracked = len(tracks)

    voxel_objs = []
    for track in tracks:
      obj = log.VoxelObject.new_message()
      obj.trackId = track.track_id
      obj.dRel = float(track.centroid[2])  # Z = longitudinal distance
      obj.yRel = float(-track.centroid[0])  # -X = lateral distance (left positive)
      obj.vRel = float(track.velocity[2])  # Z velocity (approaching is negative)
      obj.prob = track.prob

      obj.extent = [float(track.extent[0]), float(track.extent[1]), float(track.extent[2])]

      x_min, y_min, x_max, y_max = track.pixel_bounds
      obj.x = [float(x_min), float(x_max)]
      obj.y = [float(y_min), float(y_max)]

      obj.age = track.age
      obj.hits = track.hits
      obj.timeSinceUpdate = track.time_since_update

      # Uncertainty based on cluster size
      obj.xStd = max(track.extent[2] * 0.3, 0.5)
      obj.yStd = max(np.hypot(track.extent[0], track.extent[1]) * 0.3, 0.5)
      obj.vStd = 1.0

      # Classify by geometry
      obj.obstacleType = classify_voxel_cluster(track.centroid, track.extent)

      obj.suppressedByYolo = False  # Only tracked objects are published

      voxel_objs.append(obj)

    msg.voxelObjects.objects = voxel_objs
    return msg

  def process_frame_sparse(self, points: np.ndarray, pixel_coords: np.ndarray, W: int, H: int) -> None:
    """
    Process single frame using sparse point cloud: cluster → suppress → track → publish.
    """
    # Update messaging
    self.sm.update(0)

    # Spatial clustering on sparse points
    clusters = debris_obstacles(
      points,
      pixel_coords,
      W,
      H,
      voxel_size=DEBRIS_SIZE,
      min_points=DEBRIS_MIN_POINTS,
    )

    total_clusters = len(clusters)

    # YOLO fusion (suppress known objects)
    yolo_boxes = self._get_yolo_boxes()
    filtered_clusters, yolo_suppressed = self._suppress_by_yolo(clusters, yolo_boxes)

    # Convert to detections
    detections = self._clusters_to_detections(filtered_clusters)

    # Temporal tracking
    current_time = time.monotonic()
    dt = max(0.001, current_time - self.last_update)
    self.last_update = current_time

    tracks = self.tracker.update(detections, dt)

    # Publish
    msg = self._tracks_to_message(tracks, total_clusters, yolo_suppressed)
    self.pm.send("voxelObjects", msg)

    # Logging
    if self.log_counter % 60 == 0:
      logger.info(
        "DebrisD: clusters=%d yolo_suppressed=%d tracked=%d (total_tracks=%d)", total_clusters, yolo_suppressed, len(tracks), len(self.tracker.tracks)
      )
    self.log_counter += 1
    self.frame_count += 1

  def run(self) -> None:
    """Main loop."""
    rk = Ratekeeper(15, warning=False)  # 15 Hz
    logger.info("DebrisD main loop starting...")

    try:
      while True:
        # Check if still enabled
        if not self._param_enabled():
          logger.info("DebrisD disabled, exiting")
          break

        # Read depth map from stereod (VISION_STREAM_STEREO_DEPTH)
        z_map = self._read_depth_map()

        if z_map is not None:
          # Lazy projection: Downsample Z map
          DOWNSCALE = 4
          z_map_ds = z_map[::DOWNSCALE, ::DOWNSCALE]
          H_ds, W_ds = z_map_ds.shape

          # TRULY LAZY: Filter pixels based on depth and lateral estimate BEFORE full 3D math
          # Estimate lateral limit in pixel space: x_px = X * f / Z + cx
          # If np.abs(X) < 12m and 2m < Z < dynamic_max_dist
          v_ds, u_ds = np.indices((H_ds, W_ds))

          # Subscribe to speed for dynamic horizon
          self.sm.update(0)
          speed_m_s = self.sm['carState'].vEgo if self.sm.updated['carState'] else 0.0
          dynamic_max_dist = np.clip(speed_m_s * 2.5, 20.0, 40.0)

          # Flatten for sparse processing
          z_flat = z_map_ds.ravel()
          u_flat = u_ds.ravel()
          v_flat = v_ds.ravel()

          # Pre-filter mask
          mask = np.isfinite(z_flat)
          mask &= (z_flat > 1.5) & (z_flat <= dynamic_max_dist)

          # Fast lateral pre-filter using estimated focal
          # abs(X) = abs(u - cx) * Z / f < lateral_limit
          f_ds = self.focal_px / DOWNSCALE
          cx_ds = self.cx / DOWNSCALE
          mask &= (np.abs(u_flat - cx_ds) * z_flat / f_ds) <= DEBRIS_LATERAL_LIMIT

          if mask.any():
            z_valid = z_flat[mask]
            u_valid = u_flat[mask]
            v_valid = v_flat[mask]

            # Reconstruct full-res parameters for the downsampled grid
            orig_focal = self.focal_px
            orig_cx, orig_cy = self.cx, self.cy

            self.focal_px /= DOWNSCALE
            self.cx /= DOWNSCALE
            self.cy /= DOWNSCALE

            # PROJECT ONLY VALID POINTS (Extreme Efficiency)
            points_sparse = self._project_sparse_depth(z_valid, u_valid, v_valid)

            # Post-filter for ground/sky (since we now have Y)
            # mask_y: points_sparse[:, 1] <= DEBRIS_GROUND_Y_MAX and >= DEBRIS_SKY_Y_MIN
            mask_y = (points_sparse[:, 1] <= DEBRIS_GROUND_Y_MAX) & (points_sparse[:, 1] >= DEBRIS_SKY_Y_MIN)

            if mask_y.any():
              points_final = points_sparse[mask_y]
              pixel_coords_final = np.stack([u_valid[mask_y], v_valid[mask_y]], axis=-1)

              # Restore focal/cx for next frame calculation
              self.focal_px = orig_focal
              self.cx, self.cy = orig_cx, orig_cy

              # process_frame now takes sparse data
              self.process_frame_sparse(points_final, pixel_coords_final, W_ds, H_ds)
            else:
              self.focal_px = orig_focal
              self.cx, self.cy = orig_cx, orig_cy
        else:
          # No depth data available yet
          time.sleep(0.01)

        rk.keep_time()

    except KeyboardInterrupt:
      logger.info("DebrisD interrupted by user")
    finally:
      self._set_available(False)


def main() -> None:
  # ASIL-B unknown obstacle tracking - needs big cores for SORT tracking
  from openpilot.common.realtime import config_realtime_process, BIG_CORES, Priority

  config_realtime_process([BIG_CORES[0]], Priority.CTRL_LOW)  # Core 4 (shared with safety)

  DebrisD().run()


if __name__ == "__main__":
  main()
