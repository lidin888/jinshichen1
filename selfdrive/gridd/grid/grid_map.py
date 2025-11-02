from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

import numpy as np

import cereal.messaging as messaging
from cereal import log


@dataclass
class GridConfig:
  resolution: float = 1.0
  forward_range: tuple[float, float] = (0.0, 60.0)
  lateral_range: tuple[float, float] = (-12.0, 12.0)
  decay_time: float = 2.0
  base_cost: float = 1.0
  obstacle_cost: float = 100.0
  offroad_cost: float = 200.0
  occupancy_floor: float = 0.0

  def __post_init__(self) -> None:
    lat_span = self.lateral_range[1] - self.lateral_range[0]
    fwd_span = self.forward_range[1] - self.forward_range[0]
    if lat_span <= 0 or fwd_span <= 0:
      raise ValueError("Grid ranges must have positive span")
    self.width = max(1, int(round(lat_span / self.resolution)))
    self.height = max(1, int(round(fwd_span / self.resolution)))


class GridMap:
  def __init__(self, config: GridConfig) -> None:
    self.config = config
    self.occupancy = np.zeros((config.height, config.width), dtype=np.float32)
    self.cost = np.full((config.height, config.width), config.base_cost, dtype=np.float32)

  def start_frame(self) -> None:
    self.cost.fill(self.config.base_cost)

  def decay(self, dt: float) -> None:
    if dt <= 0.0 or self.config.decay_time <= 0.0:
      return
    factor = math.exp(-dt / self.config.decay_time)
    np.multiply(self.occupancy, factor, out=self.occupancy)
    if self.config.occupancy_floor > 0.0:
      np.clip(self.occupancy, self.config.occupancy_floor, 1.0, out=self.occupancy)

  def mark_box(self, forward_m: float, lateral_m: float, length_m: float, width_m: float,
               *, prob: float, cost: float | None = None) -> None:
    half_len = max(self.config.resolution * 0.5, abs(length_m) * 0.5)
    half_wid = max(self.config.resolution * 0.5, abs(width_m) * 0.5)
    rows = self._row_bounds(forward_m - half_len, forward_m + half_len)
    cols = self._col_bounds(lateral_m - half_wid, lateral_m + half_wid)
    if rows is None or cols is None:
      return
    r0, r1 = rows
    c0, c1 = cols
    block = self.occupancy[r0:r1 + 1, c0:c1 + 1]
    np.maximum(block, prob, out=block)
    if cost is None:
      cost = self.config.obstacle_cost
    cost_block = self.cost[r0:r1 + 1, c0:c1 + 1]
    np.maximum(cost_block, float(cost), out=cost_block)

  def raise_path_cost(self, points: Iterable[tuple[float, float]], *, max_cost: float,
                      decay: float = 0.3) -> None:
    current = max(self.config.base_cost, max_cost)
    decay = float(np.clip(decay, 0.0, 1.0))
    for forward_m, lateral_m in points:
      idx = self._cell_index(forward_m, lateral_m)
      if idx is not None:
        row, col = idx
        self.cost[row, col] = max(self.cost[row, col], current)
      current = max(self.config.base_cost, current * (1.0 - decay))

  def apply_ground_boundaries(self, left_boundary, right_boundary, distances) -> None:
    if len(left_boundary) != len(right_boundary) or len(left_boundary) != len(distances):
      return
    for dist, left, right in zip(distances, left_boundary, right_boundary):
      if not math.isfinite(left) or not math.isfinite(right) or right >= left:
        continue
      rows = self._row_bounds(dist - self.config.resolution * 0.5,
                              dist + self.config.resolution * 0.5)
      if rows is None:
        continue
      r0, r1 = rows
      inside = self._col_bounds(right, left)
      if inside is None:
        continue
      ic0, ic1 = inside
      self.occupancy[r0:r1 + 1, ic0:ic1 + 1] = np.minimum(
        self.occupancy[r0:r1 + 1, ic0:ic1 + 1], 0.2
      )
      self.cost[r0:r1 + 1, :ic0] = self.config.offroad_cost
      self.cost[r0:r1 + 1, ic1 + 1:] = self.config.offroad_cost

  def to_message(self, timestamp_ns: int, frame_id: int, source_flags: int) -> log.Event.CarOccupancyGrid:
    msg = messaging.new_message("occupancyGrid")
    grid = msg.occupancyGrid
    grid.timestamp = timestamp_ns
    grid.frameId = frame_id
    grid.resolution = self.config.resolution
    grid.width = self.config.width
    grid.height = self.config.height
    grid.originX = self.config.lateral_range[0]
    grid.originY = self.config.forward_range[0]
    grid.yaw = 0.0
    grid.decayTime = self.config.decay_time
    grid.sourceFlags = source_flags

    occ = np.clip(self.occupancy, 0.0, 1.0)
    occ_layer = grid.layers.add()
    occ_layer.name = "occupancy"
    occ_layer.encoding = log.OccupancyGridEncoding.probability
    occ_layer.scale = 1.0 / 255.0
    occ_layer.offset = 0.0
    occ_layer.data = np.asarray(occ * 255.0, dtype=np.uint8).tobytes()

    cost = np.clip(self.cost, 0.0, 65535.0)
    cost_layer = grid.layers.add()
    cost_layer.name = "cost"
    cost_layer.encoding = log.OccupancyGridEncoding.cost
    cost_layer.scale = 1.0
    cost_layer.offset = 0.0
    cost_layer.data = np.asarray(cost, dtype=np.uint16).tobytes()

    return msg

  def _cell_index(self, forward_m: float, lateral_m: float) -> tuple[int, int] | None:
    rows = self._row_bounds(forward_m - self.config.resolution * 0.5,
                            forward_m + self.config.resolution * 0.5)
    cols = self._col_bounds(lateral_m - self.config.resolution * 0.5,
                            lateral_m + self.config.resolution * 0.5)
    if rows is None or cols is None:
      return None
    row = max(rows[0], min(rows[1], rows[0]))
    col = max(cols[0], min(cols[1], cols[0]))
    return row, col

  def _row_bounds(self, min_forward: float, max_forward: float) -> tuple[int, int] | None:
    f0, f1 = self.config.forward_range
    start = int(math.floor((min_forward - f0) / self.config.resolution))
    end = int(math.floor((max_forward - f0) / self.config.resolution))
    if end < 0 or start >= self.config.height:
      return None
    start = max(0, start)
    end = min(self.config.height - 1, end)
    if start > end:
      return None
    return start, end

  def _col_bounds(self, min_lateral: float, max_lateral: float) -> tuple[int, int] | None:
    l0, l1 = self.config.lateral_range
    start = int(math.floor((min_lateral - l0) / self.config.resolution))
    end = int(math.floor((max_lateral - l0) / self.config.resolution))
    if end < 0 or start >= self.config.width:
      return None
    start = max(0, start)
    end = min(self.config.width - 1, end)
    if start > end:
      return None
    return start, end

