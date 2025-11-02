from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

from cereal import log


DEFAULT_DISTANCES = [0.0, 5.0, 10.0, 15.0, 20.0, 25.0, 30.0]


@dataclass
class GroundProjector:
  distances: Sequence[float] = field(default_factory=lambda: DEFAULT_DISTANCES)
  drivable_cap: float = 0.2

  def apply(self, grid, ground: log.StereoGround) -> None:
    left = list(ground.leftBoundary)
    right = list(ground.rightBoundary)
    if not left or not right:
      return
    distances = self.distances[:len(left)]
    grid.apply_ground_boundaries(left, right, distances)

    if ground.hasSegmentation and ground.confidenceMap and len(ground.confidenceMapShape) == 2:
      try:
        height, width = ground.confidenceMapShape
        if height <= 0 or width <= 0:
          return
        mask = np.frombuffer(ground.confidenceMap, dtype=np.uint8, count=height * width)
        mask = mask.reshape((height, width))
        drivable = (mask > 127).astype(np.float32)
        row_idx = np.linspace(0, height - 1, grid.config.height).astype(int)
        col_idx = np.linspace(0, width - 1, grid.config.width).astype(int)
        sampled = drivable[row_idx][:, col_idx]
        grid.occupancy = np.where(sampled > 0.5, np.minimum(grid.occupancy, self.drivable_cap), grid.occupancy)
      except Exception:
        pass

