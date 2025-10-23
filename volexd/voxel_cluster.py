from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from typing import List, Sequence, Tuple

import numpy as np


@dataclass
class VoxelBoundingBox:
  """Container describing a clustered obstacle in camera space."""

  centroid: np.ndarray  # (x, y, z) camera coordinates in metres
  extent: np.ndarray  # axis-aligned size along x/y/z in metres
  pixel_bounds: Tuple[int, int, int, int]  # x_min, y_min, x_max, y_max in pixels
  num_points: int


_NEIGHBOUR_OFFSETS = (
  (1, 0, 0), (-1, 0, 0),
  (0, 1, 0), (0, -1, 0),
  (0, 0, 1), (0, 0, -1),
)


def voxel_obstacles(
  xyz_map: np.ndarray,
  voxel_size: Sequence[float] = (0.4, 0.4, 0.4),
  max_distance: float = 30.0,
  min_points: int = 80,
  ground_y_max: float = 0.4,
  sky_y_min: float = -1.5,
  lateral_limit: float = 12.0,
) -> List[VoxelBoundingBox]:
  """Cluster depth points into coarse voxel obstacles.

  Args:
    xyz_map: HxW float array of XYZ coordinates (metres) in camera frame.
    voxel_size: Size of each voxel along x/y/z (metres).
    max_distance: Ignore points further than this forward distance (z).
    min_points: Minimum number of points inside a cluster to keep it.
    ground_y_max: Maximum y height (in metres) to consider part of the ground plane.
    sky_y_min: Minimum y height to ignore sky / roof points.
    lateral_limit: Absolute x limit (metres) for candidate obstacles.

  Returns:
    A list of clustered bounding boxes sorted by increasing depth.
  """

  if xyz_map.ndim != 3 or xyz_map.shape[2] != 3:
    raise ValueError("xyz_map must have shape (H, W, 3)")

  H, W, _ = xyz_map.shape
  points_flat = xyz_map.reshape(-1, 3)

  valid_mask = np.isfinite(points_flat).all(axis=1)
  valid_mask &= points_flat[:, 2] > 0.5  # in front of the camera
  valid_mask &= points_flat[:, 2] <= max_distance
  valid_mask &= np.abs(points_flat[:, 0]) <= lateral_limit
  valid_mask &= points_flat[:, 1] <= ground_y_max
  valid_mask &= points_flat[:, 1] >= sky_y_min

  if not valid_mask.any():
    return []

  points = points_flat[valid_mask]
  if points.shape[0] < min_points:
    return []

  voxel_size_arr = np.asarray(voxel_size, dtype=np.float32)
  if np.any(voxel_size_arr <= 0):
    raise ValueError("voxel_size entries must be positive")

  xs_full = np.tile(np.arange(W, dtype=np.int32), H)
  ys_full = np.repeat(np.arange(H, dtype=np.int32), W)
  xs = xs_full[valid_mask]
  ys = ys_full[valid_mask]

  # Quantise points into voxel bins
  voxel_coords = np.floor(points / voxel_size_arr).astype(np.int32)
  occupied = defaultdict(list)
  for idx, key in enumerate(map(tuple, voxel_coords)):
    occupied[key].append(idx)

  clusters: List[VoxelBoundingBox] = []
  visited = set()
  for key in occupied.keys():
    if key in visited:
      continue
    queue = deque([key])
    visited.add(key)
    cluster_indices: List[int] = []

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

    # Ensure non-zero box size for downstream consumers
    if x_max <= x_min:
      x_max = min(W - 1, x_min + 1)
    if y_max <= y_min:
      y_max = min(H - 1, y_min + 1)

    clusters.append(VoxelBoundingBox(
      centroid=centroid,
      extent=extent,
      pixel_bounds=(x_min, y_min, x_max, y_max),
      num_points=len(cluster_indices),
    ))

  clusters.sort(key=lambda c: c.centroid[2])
  return clusters
