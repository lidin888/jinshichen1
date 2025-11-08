from __future__ import annotations

from typing import Iterable, List

from cereal import log

# Static obstacles (groundd processes)
# These are ground-anchored, do not move, and should not be tracked by gridd
STATIC_OBSTACLE_TYPES = {
  log.CameraObject.ObstacleType.bump,         # Small ground bump
  log.CameraObject.ObstacleType.speedBump,    # Speed bump (wide ground feature)
  log.CameraObject.ObstacleType.debris,       # Road debris (static until removed)
  log.CameraObject.ObstacleType.cone,         # Traffic cone (stationary marker)
  log.CameraObject.ObstacleType.trafficLight, # Traffic signal (static infrastructure)
  # NOTE: tollGate is DYNAMIC (overhead path blocker) - gridd processes it
}


def is_static_camera_object(obj: log.CameraObject) -> bool:
  """Returns True when a camera object represents a static obstacle anchored to the environment."""
  obstacle_type = getattr(obj, "obstacleType", log.CameraObject.ObstacleType.unknown)
  return obstacle_type in STATIC_OBSTACLE_TYPES


def filter_dynamic_camera_objects(objects: Iterable[log.CameraObject]) -> List[log.CameraObject]:
  """Filter out static objects so gridd only fuses dynamic actors."""
  return [obj for obj in objects if not is_static_camera_object(obj)]


__all__ = [
  "filter_dynamic_camera_objects",
  "is_static_camera_object",
  "STATIC_OBSTACLE_TYPES",
]
