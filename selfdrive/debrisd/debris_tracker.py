"""
SORT-based tracker for debris clusters.

Implements Simple Online and Realtime Tracking (SORT) for temporal consistency
of debris-detected unknown obstacles. Assigns stable trackIds and estimates velocities.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple
import numpy as np


@dataclass
class DebrisDetection:
  """Single-frame debris cluster detection."""

  centroid: np.ndarray  # (x, y, z) in camera frame (meters)
  extent: np.ndarray  # (width_x, height_y, length_z) in meters
  pixel_bounds: Tuple[int, int, int, int]  # (x_min, y_min, x_max, y_max)
  num_points: int
  prob: float = 0.45


@dataclass
class DebrisTrack:
  """Temporal track for a debris cluster."""

  track_id: int
  centroid: np.ndarray  # (x, y, z) current position
  extent: np.ndarray  # (width_x, height_y, length_z)
  velocity: np.ndarray  # (vx, vy, vz) m/s
  pixel_bounds: Tuple[int, int, int, int]
  prob: float
  age: int  # Frames since first detection
  hits: int  # Total successful matches
  time_since_update: float  # Seconds since last update
  num_points: int


def iou_3d(det_a: DebrisDetection, det_b: DebrisDetection) -> float:
  """
  Compute 3D Intersection over Union for debris clusters.
  Uses axis-aligned bounding boxes in camera frame.
  """
  # Extract bounds
  a_min = det_a.centroid - det_a.extent / 2.0
  a_max = det_a.centroid + det_a.extent / 2.0
  b_min = det_b.centroid - det_b.extent / 2.0
  b_max = det_b.centroid + det_b.extent / 2.0

  # Compute intersection
  inter_min = np.maximum(a_min, b_min)
  inter_max = np.minimum(a_max, b_max)
  inter_extent = np.maximum(0.0, inter_max - inter_min)
  inter_volume = np.prod(inter_extent)

  # Compute union
  vol_a = np.prod(det_a.extent)
  vol_b = np.prod(det_b.extent)
  union_volume = vol_a + vol_b - inter_volume

  if union_volume < 1e-6:
    return 0.0

  return float(inter_volume / union_volume)


def centroid_distance(det: DebrisDetection, track: DebrisTrack) -> float:
  """Compute Euclidean distance between detection and track centroids."""
  return float(np.linalg.norm(det.centroid - track.centroid))


def associate_detections_to_tracks(
  detections: List[DebrisDetection],
  tracks: List[DebrisTrack],
  iou_threshold: float = 0.1,
  max_distance: float = 5.0,
) -> Tuple[List[Tuple[int, int]], List[int], List[int]]:
  """
  Match detections to tracks using 3D IOU + centroid distance.

  Returns:
    matches: List of (detection_idx, track_idx) pairs
    unmatched_detections: Indices of detections with no match
    unmatched_tracks: Indices of tracks with no match
  """
  if len(tracks) == 0:
    return [], list(range(len(detections))), []

  if len(detections) == 0:
    return [], [], list(range(len(tracks)))

  # Compute cost matrix (negative IOU + distance penalty)
  cost_matrix = np.zeros((len(detections), len(tracks)), dtype=np.float32)

  for d, det in enumerate(detections):
    for t, track in enumerate(tracks):
      # Use both IOU and centroid distance
      iou = iou_3d(
        det,
        DebrisDetection(
          centroid=track.centroid,
          extent=track.extent,
          pixel_bounds=track.pixel_bounds,
          num_points=track.num_points,
          prob=track.prob,
        ),
      )
      distance = centroid_distance(det, track)

      # Cost: prioritize IOU, penalize large distances
      if iou < iou_threshold or distance > max_distance:
        cost_matrix[d, t] = 1e6  # Invalid match
      else:
        cost_matrix[d, t] = -iou + 0.1 * distance  # Lower is better

  # Hungarian algorithm (greedy approximation for real-time performance)
  matches = []
  unmatched_detections = list(range(len(detections)))
  unmatched_tracks = list(range(len(tracks)))

  # Greedy matching: pick lowest cost pairs
  while True:
    min_cost = 1e6
    min_d, min_t = -1, -1

    for d in unmatched_detections:
      for t in unmatched_tracks:
        if cost_matrix[d, t] < min_cost:
          min_cost = cost_matrix[d, t]
          min_d, min_t = d, t

    if min_cost >= 1e6:  # No valid matches left
      break

    matches.append((min_d, min_t))
    unmatched_detections.remove(min_d)
    unmatched_tracks.remove(min_t)

  return matches, unmatched_detections, unmatched_tracks


class DebrisTracker:
  """
  SORT-based tracker for debris clusters.

  Maintains temporal consistency across frames with stable track IDs.
  """

  def __init__(
    self,
    max_age: int = 5,
    min_hits: int = 3,
    iou_threshold: float = 0.1,
    max_distance: float = 5.0,
  ):
    """
    Args:
      max_age: Maximum frames to keep track without update
      min_hits: Minimum detections before publishing track
      iou_threshold: Minimum 3D IOU for matching
      max_distance: Maximum centroid distance for matching (meters)
    """
    self.max_age = max_age
    self.min_hits = min_hits
    self.iou_threshold = iou_threshold
    self.max_distance = max_distance

    self.tracks: List[DebrisTrack] = []
    self.next_track_id = 1
    self.frame_count = 0

  def update(self, detections: List[DebrisDetection], dt: float) -> List[DebrisTrack]:
    """
    Update tracker with new detections.

    Args:
      detections: Voxel clusters from current frame
      dt: Time since last update (seconds)

    Returns:
      List of confirmed tracks (age >= min_hits)
    """
    self.frame_count += 1

    # Predict track positions (constant velocity model)
    for track in self.tracks:
      track.centroid += track.velocity * dt
      track.time_since_update += dt

    # Match detections to tracks
    matches, unmatched_dets, unmatched_tracks = associate_detections_to_tracks(detections, self.tracks, self.iou_threshold, self.max_distance)

    # Update matched tracks
    for det_idx, track_idx in matches:
      det = detections[det_idx]
      track = self.tracks[track_idx]

      # Update velocity (simple finite difference)
      if dt > 1e-3:
        track.velocity = (det.centroid - track.centroid) / dt
      else:
        track.velocity = np.zeros(3, dtype=np.float32)

      # Update state
      track.centroid = det.centroid
      track.extent = det.extent
      track.pixel_bounds = det.pixel_bounds
      track.prob = det.prob
      track.num_points = det.num_points
      track.hits += 1
      track.time_since_update = 0.0

    # Create new tracks for unmatched detections
    for det_idx in unmatched_dets:
      det = detections[det_idx]
      self.tracks.append(
        DebrisTrack(
          track_id=self.next_track_id,
          centroid=det.centroid.copy(),
          extent=det.extent.copy(),
          velocity=np.zeros(3, dtype=np.float32),
          pixel_bounds=det.pixel_bounds,
          prob=det.prob,
          age=1,
          hits=1,
          time_since_update=0.0,
          num_points=det.num_points,
        )
      )
      self.next_track_id += 1

    # Increment age for all tracks
    for track in self.tracks:
      track.age += 1

    # Remove dead tracks (too old without update)
    self.tracks = [track for track in self.tracks if track.time_since_update < self.max_age * dt or track.age < self.max_age]

    # Return only confirmed tracks (enough hits to be reliable)
    confirmed = [track for track in self.tracks if track.hits >= self.min_hits]
    return confirmed
