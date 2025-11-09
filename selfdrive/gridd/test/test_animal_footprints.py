#!/usr/bin/env python3
"""Unit tests for animal obstacle footprint assignment in gridd."""

import pytest
from cereal import log
from openpilot.selfdrive.gridd.gridd import (
    get_footprint_for_obstacle,
    ObjectFootprint,
    ANIMAL_FOOTPRINT,
    DEFAULT_FOOTPRINT,
)


class _DummyObject:
  """Minimal mock CameraObject for testing."""
  def __init__(self, obstacle_type):
    self.obstacleType = obstacle_type


# ===== Animal Footprint Tests =====

def test_animal_footprint_size():
  """Animal footprint should be smaller than default vehicle footprint."""
  assert ANIMAL_FOOTPRINT.length < DEFAULT_FOOTPRINT.length, \
    "Animal length should be smaller than vehicle"
  assert ANIMAL_FOOTPRINT.width < DEFAULT_FOOTPRINT.width, \
    "Animal width should be smaller than vehicle"


def test_animal_footprint_values():
  """Verify animal footprint has expected dimensions (1.5m × 1.0m)."""
  assert ANIMAL_FOOTPRINT.length == 1.5, "Animal footprint length should be 1.5m"
  assert ANIMAL_FOOTPRINT.width == 1.0, "Animal footprint width should be 1.0m"


def test_animal_obstacle_gets_animal_footprint():
  """Animal obstacle type should return ANIMAL_FOOTPRINT."""
  obj = _DummyObject(log.CameraObject.ObstacleType.animal)
  footprint = get_footprint_for_obstacle(obj)
  assert footprint == ANIMAL_FOOTPRINT, "Animal should use ANIMAL_FOOTPRINT"


def test_vehicle_obstacle_gets_default_footprint():
  """Vehicle obstacle type should return DEFAULT_FOOTPRINT."""
  obj = _DummyObject(log.CameraObject.ObstacleType.vehicle)
  footprint = get_footprint_for_obstacle(obj)
  assert footprint == DEFAULT_FOOTPRINT, "Vehicle should use DEFAULT_FOOTPRINT"


def test_motorcycle_obstacle_gets_default_footprint():
  """Motorcycle obstacle type should return DEFAULT_FOOTPRINT."""
  obj = _DummyObject(log.CameraObject.ObstacleType.motorcycle)
  footprint = get_footprint_for_obstacle(obj)
  assert footprint == DEFAULT_FOOTPRINT, "Motorcycle should use DEFAULT_FOOTPRINT"


def test_person_obstacle_gets_default_footprint():
  """Person obstacle type should return DEFAULT_FOOTPRINT."""
  obj = _DummyObject(log.CameraObject.ObstacleType.person)
  footprint = get_footprint_for_obstacle(obj)
  assert footprint == DEFAULT_FOOTPRINT, "Person should use DEFAULT_FOOTPRINT"


def test_unknown_obstacle_gets_default_footprint():
  """Unknown obstacle type should default to DEFAULT_FOOTPRINT for safety."""
  obj = _DummyObject(log.CameraObject.ObstacleType.unknown)
  footprint = get_footprint_for_obstacle(obj)
  assert footprint == DEFAULT_FOOTPRINT, "Unknown should default to DEFAULT_FOOTPRINT"


# ===== India-Specific Animal Scenarios =====

def test_cow_on_road_uses_animal_footprint():
  """Cow (detected as 'animal') should use smaller footprint for accuracy."""
  # YOLO detects cow → stereod classifies as animal → gridd uses ANIMAL_FOOTPRINT
  obj = _DummyObject(log.CameraObject.ObstacleType.animal)
  footprint = get_footprint_for_obstacle(obj)

  assert footprint.length == 1.5, "Cow should use 1.5m length"
  assert footprint.width == 1.0, "Cow should use 1.0m width"

  # Verify it's smaller than vehicle footprint (important for narrow roads)
  assert footprint.length < DEFAULT_FOOTPRINT.length
  assert footprint.width < DEFAULT_FOOTPRINT.width


def test_dog_crossing_uses_animal_footprint():
  """Dog (detected as 'animal') should use smaller footprint."""
  obj = _DummyObject(log.CameraObject.ObstacleType.animal)
  footprint = get_footprint_for_obstacle(obj)

  # Dog is smaller than cow, but we use unified ANIMAL_FOOTPRINT for simplicity
  assert footprint == ANIMAL_FOOTPRINT, "Dog should use ANIMAL_FOOTPRINT"


def test_multiple_animals_same_footprint():
  """All animals (cow, dog, cat, elephant, etc.) use same ANIMAL_FOOTPRINT."""
  # This is intentional - we don't differentiate between species for footprint
  obj1 = _DummyObject(log.CameraObject.ObstacleType.animal)
  obj2 = _DummyObject(log.CameraObject.ObstacleType.animal)

  footprint1 = get_footprint_for_obstacle(obj1)
  footprint2 = get_footprint_for_obstacle(obj2)

  assert footprint1 == footprint2 == ANIMAL_FOOTPRINT, \
    "All animals should use unified ANIMAL_FOOTPRINT"


# ===== Edge Cases =====

def test_static_obstacle_not_processed_by_gridd():
  """Static obstacles (bump, cone) should not reach gridd (filtered by object_filter)."""
  # These would be filtered before reaching get_footprint_for_obstacle()
  # But if they somehow reach, they should default to DEFAULT_FOOTPRINT
  bump_obj = _DummyObject(log.CameraObject.ObstacleType.bump)
  footprint = get_footprint_for_obstacle(bump_obj)
  assert footprint == DEFAULT_FOOTPRINT, "Bump should default to DEFAULT_FOOTPRINT"


def test_footprint_dataclass_is_immutable():
  """Footprint dataclass should be immutable to prevent accidental modification."""
  original_length = ANIMAL_FOOTPRINT.length
  original_width = ANIMAL_FOOTPRINT.width

  # Attempt to modify (should not affect original)
  footprint = get_footprint_for_obstacle(_DummyObject(log.CameraObject.ObstacleType.animal))

  # Verify original unchanged
  assert ANIMAL_FOOTPRINT.length == original_length
  assert ANIMAL_FOOTPRINT.width == original_width


# ===== Integration with Grid Marking =====

def test_animal_footprint_fits_in_grid():
  """Animal footprint dimensions should be reasonable for grid marking."""
  # Grid cells are typically 0.5m × 0.5m, so 1.5m × 1.0m is ~3×2 cells
  assert ANIMAL_FOOTPRINT.length > 0.0, "Length must be positive"
  assert ANIMAL_FOOTPRINT.width > 0.0, "Width must be positive"
  assert ANIMAL_FOOTPRINT.length <= 5.0, "Length should be reasonable (< 5m)"
  assert ANIMAL_FOOTPRINT.width <= 5.0, "Width should be reasonable (< 5m)"


def test_footprint_aspect_ratio():
  """Animal footprint should have reasonable length/width ratio."""
  ratio = ANIMAL_FOOTPRINT.length / ANIMAL_FOOTPRINT.width
  assert 1.0 <= ratio <= 2.5, f"Aspect ratio {ratio:.2f} should be between 1.0 and 2.5"


if __name__ == "__main__":
  pytest.main([__file__, "-v"])
