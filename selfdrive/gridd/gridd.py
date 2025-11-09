#!/usr/bin/env python3
"""Occupancy & cost grid fusion daemon (gridd)."""

from __future__ import annotations

import math
import time
import logging
from dataclasses import dataclass
from typing import Sequence, Optional

import numpy as np

import cereal.messaging as messaging
from cereal import log
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper

from .grid.grid_map import GridConfig, GridMap
from .ground import GroundProjector
from .object_filter import filter_dynamic_camera_objects


SOURCE_STEREO = 1 << 0
SOURCE_REAR_LEFT = 1 << 1
SOURCE_REAR_RIGHT = 1 << 2
SOURCE_TRACKED = 1 << 3
SOURCE_ROUTE = 1 << 4
SOURCE_PREDICTED = 1 << 5


@dataclass
class ObjectFootprint:
  length: float = 4.0
  width: float = 2.0


DEFAULT_FOOTPRINT = ObjectFootprint()
STATIONARY_FOOTPRINT = ObjectFootprint(length=2.0, width=1.5)
ANIMAL_FOOTPRINT = ObjectFootprint(length=1.5, width=1.0)  # Smaller footprint for animals (cow, dog, cat)

EP_GRID_ENABLED = "EPGridEnabled"
EP_GRID_AVAILABLE = "EPGridAvailable"

logger = logging.getLogger(__name__)


def get_footprint_for_obstacle(obj: log.CameraObject) -> ObjectFootprint:
  """
  Determine appropriate footprint based on obstacle type.

  Animals (cow, dog, cat, etc.) use smaller footprints for accuracy.
  Vehicles use default footprint.
  Static objects use stationary footprint (handled separately).
  """
  if obj.obstacleType == log.CameraObject.ObstacleType.animal:
    return ANIMAL_FOOTPRINT
  elif obj.obstacleType in {log.CameraObject.ObstacleType.vehicle,
                            log.CameraObject.ObstacleType.motorcycle,
                            log.CameraObject.ObstacleType.person}:
    return DEFAULT_FOOTPRINT
  else:
    # Unknown/other obstacles use default footprint
    return DEFAULT_FOOTPRINT

class GridFusion:
  def __init__(self) -> None:
    self.params = Params()
    if not self._param_enabled():
      logger.info("GridFusion: disabled via parameter")
      self._set_available(False)
      raise SystemExit(0)
    self.config = GridConfig()
    self.grid = GridMap(self.config)
    self.ground = GroundProjector()
    self.pm = messaging.PubMaster(["occupancyGrid"])
    self.sm = messaging.SubMaster([
      "stereoObjects",
      "rearLeftObjects",
      "rearRightObjects",
      "trackedObjects",
      "predictedObjects",
      "stereoGround",
      "navigationData",
      "voxelObjects",  # Unknown obstacles from voxeld
    ])
    self.frame_id = 0
    self.last_update = time.monotonic()
    self._set_available(False)

  def _param_enabled(self) -> bool:
    try:
      return self.params.get_bool(EP_GRID_ENABLED)
    except Exception:
      return True

  def _set_available(self, available: bool) -> None:
    try:
      self.params.put_bool(EP_GRID_AVAILABLE, available)
    except Exception:
      pass

  def _fuse_camera_objects(
    self,
    objects: Sequence[log.CameraObject],
    footprint: ObjectFootprint,
    source_flag: int,
  ) -> int:
    dynamic_objects = filter_dynamic_camera_objects(objects)
    if not dynamic_objects:
      return 0
    for obj in dynamic_objects:
      prob = float(obj.prob)
      # Use obstacle-type-specific footprint (animals get smaller footprint)
      obj_footprint = get_footprint_for_obstacle(obj)
      self.grid.mark_box(
        float(obj.dRel),
        float(obj.yRel),
        obj_footprint.length,
        obj_footprint.width,
        prob=np.clip(prob, 0.0, 1.0),
        cost=self.config.obstacle_cost,
      )
    return source_flag

  def _fuse_tracked(self, tracked: Sequence[log.TrackedObjects.TrackedObject]) -> int:
    if not tracked:
      return 0
    for obj in tracked:
      footprint = STATIONARY_FOOTPRINT if obj.stationary else DEFAULT_FOOTPRINT
      self.grid.mark_box(
        float(obj.dRel),
        float(obj.yRel),
        footprint.length,
        footprint.width,
        prob=float(np.clip(obj.prob, 0.0, 1.0)),
        cost=self.config.obstacle_cost,
      )
    return SOURCE_TRACKED

  def _fuse_predicted(self, predicted: Sequence[log.PredictedObjects.PredictedObject]) -> int:
    if not predicted:
      return 0
    for obj in predicted:
      if obj.prob < 0.2:
        continue
      points = [
        (float(x), float(y))
        for x, y in zip(obj.x, obj.y)
        if math.isfinite(x) and math.isfinite(y)
      ]
      if not points:
        continue
      max_cost = self.config.obstacle_cost * float(np.clip(obj.prob, 0.0, 1.0))
      self.grid.raise_path_cost(points, max_cost=max_cost, decay=0.2)
    return SOURCE_PREDICTED

  def _fuse_voxel(self, voxel_objs: Sequence[log.VoxelObject]) -> int:
    """Fuse voxel-based unknown obstacles (dynamic only)."""
    if not voxel_objs:
      return 0

    # Dynamic voxel types (gridd processes)
    DYNAMIC_VOXEL_TYPES = {
      log.CameraObject.ObstacleType.unknown,
      log.CameraObject.ObstacleType.tollGate,
    }

    count = 0
    for obj in voxel_objs:
      # Skip static ground obstacles (groundd processes those)
      if obj.obstacleType not in DYNAMIC_VOXEL_TYPES:
        continue

      # Use extent for footprint (voxel clusters have 3D size)
      if len(obj.extent) >= 3:
        length = float(obj.extent[2])  # Z = longitudinal
        width = float(obj.extent[0])   # X = lateral
      else:
        length = 2.0
        width = 1.5

      self.grid.mark_box(
        float(obj.dRel),
        float(obj.yRel),
        length,
        width,
        prob=np.clip(obj.prob, 0.0, 1.0),
        cost=self.config.obstacle_cost,
      )
      count += 1

    return SOURCE_STEREO if count > 0 else 0  # Reuse stereo flag for now

  def run(self) -> None:
    rk = Ratekeeper(20, warning=False)
    self._set_available(True)
    try:
      while True:
        start_time = time.monotonic()
        dt = max(0.0, start_time - self.last_update)
        self.last_update = start_time

        self.grid.decay(dt)
        self.grid.start_frame()

        self.sm.update(0)
        source_flags = 0

        if self.sm.updated["stereoObjects"]:
          source_flags |= self._fuse_camera_objects(self.sm["stereoObjects"].objects, DEFAULT_FOOTPRINT, SOURCE_STEREO)
        if self.sm.updated["rearLeftObjects"]:
          source_flags |= self._fuse_camera_objects(self.sm["rearLeftObjects"].objects, DEFAULT_FOOTPRINT, SOURCE_REAR_LEFT)
        if self.sm.updated["rearRightObjects"]:
          source_flags |= self._fuse_camera_objects(self.sm["rearRightObjects"].objects, DEFAULT_FOOTPRINT, SOURCE_REAR_RIGHT)
        if self.sm.updated["trackedObjects"]:
          source_flags |= self._fuse_tracked(self.sm["trackedObjects"].objects)
        if self.sm.updated.get("predictedObjects", False):
          source_flags |= self._fuse_predicted(self.sm["predictedObjects"].objects)
        if self.sm.updated.get("voxelObjects", False):
          source_flags |= self._fuse_voxel(self.sm["voxelObjects"].objects)
        if self.sm.updated["stereoGround"]:
          self.ground.apply(self.grid, self.sm["stereoGround"])
        if self.sm.updated.get("navigationData", False):
          source_flags |= SOURCE_ROUTE

        msg = self.grid.to_message(int(time.time() * 1e9), self.frame_id, source_flags)
        self.pm.send("occupancyGrid", msg)
        self.frame_id += 1

        rk.keep_time()
    except KeyboardInterrupt:
      logger.info("GridFusion: interrupted by user")
    finally:
      self._set_available(False)


def main() -> None:
  # Grid fusion is lightweight (QM level) - use LITTLE cores to save BIG cores for safety
  from openpilot.common.realtime import config_realtime_process, LITTLE_CORES
  config_realtime_process(LITTLE_CORES, 5)  # Cores 0-3

  GridFusion().run()


if __name__ == "__main__":
  main()
