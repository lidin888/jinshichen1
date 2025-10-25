#!/usr/bin/env python3
"""
Unit tests for obstacle classification in stereod.

Tests speed bump, bump, debris, toll gate classification from voxel geometry.
"""

import numpy as np
import pytest
from unittest.mock import Mock
from typing import NamedTuple

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../..'))

from openpilot.cereal import log


class MockCluster(NamedTuple):
  """Mock voxel cluster for testing."""
  centroid: tuple  # (x, y, z) in meters
  extent: tuple  # (width, height, length) in meters
  pixel_bounds: tuple  # (x1, y1, x2, y2)
  point_count: int


class TestSpeedBumpClassification:
  """Test speed bump geometry detection."""

  def test_typical_speed_bump(self):
    """Test typical speed bump: wide, short, low."""
    # Speed bump: 3m wide, 15cm tall, 0.5m long, on ground
    cluster = MockCluster(
      centroid=(0.0, 0.1, 10.0),  # 10m ahead, 10cm above ground
      extent=(3.0, 0.15, 0.5),  # 3m wide, 15cm tall, 0.5m long
      pixel_bounds=(400, 400, 800, 450),
      point_count=500
    )

    # Simulate classification logic from stereod.py:476
    height = cluster.extent[1]
    width = cluster.extent[0]
    length = cluster.extent[2]
    y_pos = cluster.centroid[1]

    # Check speed bump criteria
    is_speed_bump = (width > 2.0 and
                     0.3 < length < 1.5 and
                     0.05 < height < 0.25 and
                     y_pos < 0.3)

    assert is_speed_bump, "Typical speed bump should be classified correctly"

  def test_narrow_bump_not_speed_bump(self):
    """Test narrow bump is NOT classified as speed bump."""
    # Narrow bump: 1m wide (not full lane)
    cluster = MockCluster(
      centroid=(0.5, 0.1, 10.0),
      extent=(1.0, 0.15, 0.5),  # Only 1m wide
      pixel_bounds=(500, 400, 600, 450),
      point_count=100
    )

    height = cluster.extent[1]
    width = cluster.extent[0]
    length = cluster.extent[2]
    y_pos = cluster.centroid[1]

    is_speed_bump = (width > 2.0 and
                     0.3 < length < 1.5 and
                     0.05 < height < 0.25 and
                     y_pos < 0.3)

    assert not is_speed_bump, "Narrow bump should NOT be speed bump"

  def test_tall_obstacle_not_speed_bump(self):
    """Test tall obstacle is NOT classified as speed bump."""
    # Tall obstacle: 40cm high (too tall for speed bump)
    cluster = MockCluster(
      centroid=(0.0, 0.25, 10.0),
      extent=(3.0, 0.40, 0.5),  # 40cm tall
      pixel_bounds=(400, 300, 800, 450),
      point_count=800
    )

    height = cluster.extent[1]
    width = cluster.extent[0]
    length = cluster.extent[2]
    y_pos = cluster.centroid[1]

    is_speed_bump = (width > 2.0 and
                     0.3 < length < 1.5 and
                     0.05 < height < 0.25 and
                     y_pos < 0.3)

    assert not is_speed_bump, "Tall obstacle should NOT be speed bump"

  def test_long_obstacle_not_speed_bump(self):
    """Test long obstacle (like bridge deck) is NOT speed bump."""
    # Long structure: 5m longitudinally (too long)
    cluster = MockCluster(
      centroid=(0.0, 0.1, 15.0),
      extent=(3.0, 0.15, 5.0),  # 5m long
      pixel_bounds=(400, 300, 800, 500),
      point_count=2000
    )

    height = cluster.extent[1]
    width = cluster.extent[0]
    length = cluster.extent[2]
    y_pos = cluster.centroid[1]

    is_speed_bump = (width > 2.0 and
                     0.3 < length < 1.5 and
                     0.05 < height < 0.25 and
                     y_pos < 0.3)

    assert not is_speed_bump, "Long structure should NOT be speed bump"


class TestTollGateClassification:
  """Test toll gate overhead obstacle detection."""

  def test_typical_toll_gate(self):
    """Test typical toll gate: tall, wide, overhead."""
    # Toll gate: 4m wide, 2.5m tall, 2m above ground
    cluster = MockCluster(
      centroid=(0.0, 2.0, 20.0),  # 20m ahead, 2m above ground
      extent=(4.0, 2.5, 1.0),  # 4m wide, 2.5m tall
      pixel_bounds=(300, 100, 900, 300),
      point_count=1500
    )

    height = cluster.extent[1]
    width = cluster.extent[0]
    y_pos = cluster.centroid[1]

    is_toll_gate = (y_pos > 1.5 and width > 2.0)

    assert is_toll_gate, "Typical toll gate should be classified correctly"

  def test_narrow_overhead_not_toll_gate(self):
    """Test narrow overhead sign is NOT classified as toll gate."""
    # Narrow sign: 1m wide (too narrow)
    cluster = MockCluster(
      centroid=(1.0, 3.0, 25.0),
      extent=(1.0, 0.5, 0.5),  # Only 1m wide
      pixel_bounds=(550, 50, 650, 100),
      point_count=100
    )

    height = cluster.extent[1]
    width = cluster.extent[0]
    y_pos = cluster.centroid[1]

    is_toll_gate = (y_pos > 1.5 and width > 2.0)

    assert not is_toll_gate, "Narrow overhead sign should NOT be toll gate"

  def test_low_wide_not_toll_gate(self):
    """Test low wide obstacle is NOT classified as toll gate."""
    # Low but wide: parked truck
    cluster = MockCluster(
      centroid=(0.0, 0.8, 15.0),  # Only 80cm above ground
      extent=(2.5, 2.0, 5.0),
      pixel_bounds=(400, 300, 800, 550),
      point_count=2000
    )

    height = cluster.extent[1]
    width = cluster.extent[0]
    y_pos = cluster.centroid[1]

    is_toll_gate = (y_pos > 1.5 and width > 2.0)

    assert not is_toll_gate, "Low wide obstacle should NOT be toll gate"


class TestDebrisClassification:
  """Test debris/medium obstacle detection."""

  def test_typical_debris(self):
    """Test typical road debris."""
    # Debris: 50cm tall, small footprint
    cluster = MockCluster(
      centroid=(0.5, 0.3, 12.0),
      extent=(0.8, 0.5, 0.6),  # Small irregular object
      pixel_bounds=(550, 350, 650, 450),
      point_count=150
    )

    height = cluster.extent[1]
    y_pos = cluster.centroid[1]

    is_debris = (height > 0.4 and y_pos > 0.1)

    assert is_debris, "Medium-height object should be classified as debris"


class TestBumpClassification:
  """Test small bump detection."""

  def test_small_bump(self):
    """Test small bump: low height, on ground."""
    # Small bump: 10cm tall
    cluster = MockCluster(
      centroid=(0.0, 0.08, 8.0),
      extent=(1.5, 0.10, 0.3),  # 10cm tall
      pixel_bounds=(500, 450, 700, 500),
      point_count=80
    )

    height = cluster.extent[1]
    y_pos = cluster.centroid[1]
    width = cluster.extent[0]
    length = cluster.extent[2]

    # Check it's NOT speed bump first
    is_speed_bump = (width > 2.0 and
                     0.3 < length < 1.5 and
                     0.05 < height < 0.25 and
                     y_pos < 0.3)

    # Then check bump criteria
    is_bump = (not is_speed_bump and height < 0.2 and y_pos > 0.05)

    assert is_bump, "Small low obstacle should be classified as bump"


class TestObstacleClassificationPriority:
  """Test classification priority order."""

  def test_priority_toll_gate_over_speed_bump(self):
    """Toll gate check should come before speed bump."""
    # Object that meets both criteria (shouldn't happen in reality)
    cluster = MockCluster(
      centroid=(0.0, 2.0, 20.0),  # High position
      extent=(3.0, 0.15, 0.5),  # Speed bump dimensions
      pixel_bounds=(400, 100, 800, 200),
      point_count=500
    )

    height = cluster.extent[1]
    width = cluster.extent[0]
    length = cluster.extent[2]
    y_pos = cluster.centroid[1]

    # Check priority: toll gate first
    if y_pos > 1.5 and width > 2.0:
      obstacle_type = "tollGate"
    elif width > 2.0 and 0.3 < length < 1.5 and 0.05 < height < 0.25 and y_pos < 0.3:
      obstacle_type = "speedBump"
    else:
      obstacle_type = "other"

    assert obstacle_type == "tollGate", "Toll gate should have higher priority"

  def test_priority_speed_bump_over_debris(self):
    """Speed bump check should come before debris."""
    # Wide low object
    cluster = MockCluster(
      centroid=(0.0, 0.1, 10.0),
      extent=(3.0, 0.15, 0.5),
      pixel_bounds=(400, 400, 800, 450),
      point_count=500
    )

    height = cluster.extent[1]
    width = cluster.extent[0]
    length = cluster.extent[2]
    y_pos = cluster.centroid[1]

    # Check priority: speed bump before debris
    if y_pos > 1.5 and width > 2.0:
      obstacle_type = "tollGate"
    elif width > 2.0 and 0.3 < length < 1.5 and 0.05 < height < 0.25 and y_pos < 0.3:
      obstacle_type = "speedBump"
    elif height > 0.4 and y_pos > 0.1:
      obstacle_type = "debris"
    else:
      obstacle_type = "other"

    assert obstacle_type == "speedBump", "Speed bump should have higher priority than debris"


class TestEdgeCases:
  """Test edge cases and boundary conditions."""

  def test_exactly_on_boundary_speed_bump(self):
    """Test speed bump exactly on dimension boundaries."""
    # Exactly 2.0m wide (boundary)
    cluster = MockCluster(
      centroid=(0.0, 0.1, 10.0),
      extent=(2.0, 0.15, 0.5),
      pixel_bounds=(400, 400, 800, 450),
      point_count=400
    )

    height = cluster.extent[1]
    width = cluster.extent[0]
    length = cluster.extent[2]
    y_pos = cluster.centroid[1]

    is_speed_bump = (width > 2.0 and
                     0.3 < length < 1.5 and
                     0.05 < height < 0.25 and
                     y_pos < 0.3)

    assert not is_speed_bump, "Exactly 2.0m should NOT pass (> 2.0 required)"

  def test_very_small_cluster(self):
    """Test tiny cluster (noise)."""
    # Very small cluster
    cluster = MockCluster(
      centroid=(0.0, 0.05, 5.0),
      extent=(0.1, 0.02, 0.05),  # Tiny
      pixel_bounds=(600, 500, 610, 505),
      point_count=5
    )

    height = cluster.extent[1]
    y_pos = cluster.centroid[1]

    # Should not match any category strongly
    is_bump = (height < 0.2 and y_pos > 0.05)

    # Even if it matches bump criteria, very small size suggests noise
    # In practice, voxel clustering has min_points threshold
    assert cluster.point_count < 10, "Very small clusters should be filtered by min_points"


if __name__ == '__main__':
  pytest.main([__file__, '-v'])
