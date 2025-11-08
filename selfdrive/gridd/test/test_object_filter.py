#!/usr/bin/env python3
"""Comprehensive unit tests for gridd object filtering (static vs dynamic)."""

from cereal import log
from selfdrive.gridd.object_filter import filter_dynamic_camera_objects, is_static_camera_object, STATIC_OBSTACLE_TYPES


class _DummyObject:
  def __init__(self, obstacle_type):
    self.obstacleType = obstacle_type


# ===== Static Object Tests =====

def test_static_bump():
  """Bump should be static (groundd processes)."""
  obj = _DummyObject(log.CameraObject.ObstacleType.bump)
  assert is_static_camera_object(obj) is True


def test_static_speed_bump():
  """Speed bump should be static (groundd processes)."""
  obj = _DummyObject(log.CameraObject.ObstacleType.speedBump)
  assert is_static_camera_object(obj) is True


def test_static_debris():
  """Debris should be static (groundd processes)."""
  obj = _DummyObject(log.CameraObject.ObstacleType.debris)
  assert is_static_camera_object(obj) is True


def test_static_cone():
  """Traffic cone should be static (groundd processes)."""
  obj = _DummyObject(log.CameraObject.ObstacleType.cone)
  assert is_static_camera_object(obj) is True


def test_static_traffic_light():
  """Traffic light should be static (groundd processes)."""
  obj = _DummyObject(log.CameraObject.ObstacleType.trafficLight)
  assert is_static_camera_object(obj) is True


# ===== Dynamic Object Tests =====

def test_dynamic_vehicle():
  """Vehicle should be dynamic (gridd processes)."""
  obj = _DummyObject(log.CameraObject.ObstacleType.vehicle)
  assert is_static_camera_object(obj) is False


def test_dynamic_motorcycle():
  """Motorcycle should be dynamic (gridd processes)."""
  obj = _DummyObject(log.CameraObject.ObstacleType.motorcycle)
  assert is_static_camera_object(obj) is False


def test_dynamic_person():
  """Person should be dynamic (gridd processes)."""
  obj = _DummyObject(log.CameraObject.ObstacleType.person)
  assert is_static_camera_object(obj) is False


def test_dynamic_animal():
  """Animal should be dynamic (gridd processes)."""
  obj = _DummyObject(log.CameraObject.ObstacleType.animal)
  assert is_static_camera_object(obj) is False


def test_dynamic_toll_gate():
  """Toll gate is overhead obstacle (blocks path) so gridd should process it."""
  obj = _DummyObject(log.CameraObject.ObstacleType.tollGate)
  assert is_static_camera_object(obj) is False, "tollGate should be dynamic (overhead path blocker)"


def test_dynamic_unknown():
  """Unknown obstacles default to dynamic for safety."""
  obj = _DummyObject(log.CameraObject.ObstacleType.unknown)
  assert is_static_camera_object(obj) is False, "Unknown should be dynamic by default"


# ===== Filter Pipeline Tests =====

def test_filter_mixed_objects():
  """Test filtering a mix of static and dynamic objects."""
  objs = [
    _DummyObject(log.CameraObject.ObstacleType.vehicle),       # dynamic
    _DummyObject(log.CameraObject.ObstacleType.bump),          # static
    _DummyObject(log.CameraObject.ObstacleType.person),        # dynamic
    _DummyObject(log.CameraObject.ObstacleType.speedBump),     # static
    _DummyObject(log.CameraObject.ObstacleType.motorcycle),    # dynamic
    _DummyObject(log.CameraObject.ObstacleType.trafficLight),  # static
    _DummyObject(log.CameraObject.ObstacleType.tollGate),      # dynamic
  ]

  filtered = filter_dynamic_camera_objects(objs)

  # Should keep: vehicle, person, motorcycle, tollGate (4 dynamic objects)
  assert len(filtered) == 4, f"Expected 4 dynamic objects, got {len(filtered)}"

  types = {obj.obstacleType for obj in filtered}
  assert log.CameraObject.ObstacleType.vehicle in types
  assert log.CameraObject.ObstacleType.person in types
  assert log.CameraObject.ObstacleType.motorcycle in types
  assert log.CameraObject.ObstacleType.tollGate in types

  # Should remove: bump, speedBump, trafficLight
  assert log.CameraObject.ObstacleType.bump not in types
  assert log.CameraObject.ObstacleType.speedBump not in types
  assert log.CameraObject.ObstacleType.trafficLight not in types


def test_filter_all_static():
  """Test filtering when all objects are static."""
  objs = [
    _DummyObject(log.CameraObject.ObstacleType.bump),
    _DummyObject(log.CameraObject.ObstacleType.speedBump),
    _DummyObject(log.CameraObject.ObstacleType.debris),
  ]

  filtered = filter_dynamic_camera_objects(objs)
  assert len(filtered) == 0, "All static objects should be filtered out"


def test_filter_all_dynamic():
  """Test filtering when all objects are dynamic."""
  objs = [
    _DummyObject(log.CameraObject.ObstacleType.vehicle),
    _DummyObject(log.CameraObject.ObstacleType.person),
    _DummyObject(log.CameraObject.ObstacleType.animal),
  ]

  filtered = filter_dynamic_camera_objects(objs)
  assert len(filtered) == 3, "All dynamic objects should pass through"


def test_filter_empty_list():
  """Test filtering an empty list."""
  filtered = filter_dynamic_camera_objects([])
  assert len(filtered) == 0, "Empty list should return empty list"


def test_filter_handles_missing_attribute():
  """Test filtering objects without obstacleType attribute (defaults to dynamic)."""
  class NoType:
    pass

  filtered = filter_dynamic_camera_objects([NoType()])
  assert len(filtered) == 1, "Missing attribute should default to dynamic"


# ===== Static Types Set Tests =====

def test_static_types_count():
  """Verify we have exactly 5 static types defined."""
  assert len(STATIC_OBSTACLE_TYPES) == 5, f"Expected 5 static types, got {len(STATIC_OBSTACLE_TYPES)}"


def test_static_types_content():
  """Verify the static types set contains the correct values."""
  expected = {
    log.CameraObject.ObstacleType.bump,
    log.CameraObject.ObstacleType.speedBump,
    log.CameraObject.ObstacleType.debris,
    log.CameraObject.ObstacleType.cone,
    log.CameraObject.ObstacleType.trafficLight,
  }
  assert STATIC_OBSTACLE_TYPES == expected, "STATIC_OBSTACLE_TYPES mismatch"


def test_toll_gate_not_static():
  """Verify tollGate is NOT in static types (it's a dynamic overhead blocker)."""
  assert log.CameraObject.ObstacleType.tollGate not in STATIC_OBSTACLE_TYPES, \
    "tollGate should be dynamic (gridd processes it as overhead path blocker)"
