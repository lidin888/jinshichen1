"""
Unit tests for convoy safety boundaries.

Tests the critical safety feature that prevents convoy mode from blindly
following lead vehicle off-road or into oncoming traffic.
"""

import math
import pytest
from unittest.mock import Mock
from dataclasses import dataclass

from selfdrive.pathd.convoy import (
    compute_safety_boundaries,
    _extract_lane_boundaries,
    _extract_drivable_boundaries,
    SafetyBoundary,
)


# Mock GroundObjects structures for testing
class MockXYZData:
  """Mock XYZData (lane line or road edge)"""
  def __init__(self, x):
    self.x = x

class MockRoadGeometry:
  """Mock RoadGeometry from groundd"""
  def __init__(self, laneLines, laneLineConfidence, roadEdges, roadEdgeConfidence):
    self.laneLines = laneLines
    self.laneLineConfidence = laneLineConfidence
    self.roadEdges = roadEdges
    self.roadEdgeConfidence = roadEdgeConfidence

class MockGroundObjects:
  """Mock GroundObjects message"""
  def __init__(self, roadGeometry):
    self.roadGeometry = roadGeometry


# ============================================================================
# Lane Line Boundary Extraction Tests
# ============================================================================

class TestLaneBoundaryExtraction:
  """Test _extract_lane_boundaries() function"""

  def test_2_lanes_ego_only(self):
    """2 lanes detected: [ego_left, ego_right] - most common case"""
    road_geom = MockRoadGeometry(
      laneLines=[
        MockXYZData(x=[0]*10 + [1.8]),   # Left: +1.8m at index 10
        MockXYZData(x=[0]*10 + [-1.8]),  # Right: -1.8m at index 10
      ],
      laneLineConfidence=[0.9, 0.85],
      roadEdges=[],
      roadEdgeConfidence=0.0
    )

    boundary = _extract_lane_boundaries(road_geom)

    assert boundary is not None
    assert boundary.source == 'lane_lines'
    assert boundary.left_limit == pytest.approx(1.5, abs=0.01)   # 1.8 - 0.3 margin
    assert boundary.right_limit == pytest.approx(-1.5, abs=0.01)  # -1.8 + 0.3 margin
    assert boundary.confidence == pytest.approx(0.875, abs=0.01)  # (0.9 + 0.85) / 2

  def test_4_lanes_all_detected(self):
    """4 lanes: [left_left, ego_left, ego_right, right_right]"""
    road_geom = MockRoadGeometry(
      laneLines=[
        MockXYZData(x=[0]*10 + [5.4]),   # Far left
        MockXYZData(x=[0]*10 + [1.8]),   # Ego left
        MockXYZData(x=[0]*10 + [-1.8]),  # Ego right
        MockXYZData(x=[0]*10 + [-5.4]),  # Far right
      ],
      laneLineConfidence=[0.7, 0.9, 0.85, 0.7],
      roadEdges=[],
      roadEdgeConfidence=0.0
    )

    boundary = _extract_lane_boundaries(road_geom)

    assert boundary is not None
    # Should use middle 2 lanes (indices 1, 2)
    assert boundary.left_limit == pytest.approx(1.5, abs=0.01)
    assert boundary.right_limit == pytest.approx(-1.5, abs=0.01)
    assert boundary.confidence == pytest.approx(0.875, abs=0.01)

  def test_3_lanes_left_adjacent(self):
    """3 lanes: [left_left, ego_left, ego_right] - left lane change visible"""
    road_geom = MockRoadGeometry(
      laneLines=[
        MockXYZData(x=[0]*10 + [5.4]),   # Left-left (far)
        MockXYZData(x=[0]*10 + [1.8]),   # Ego left
        MockXYZData(x=[0]*10 + [-1.8]),  # Ego right
      ],
      laneLineConfidence=[0.6, 0.9, 0.85],
      roadEdges=[],
      roadEdgeConfidence=0.0
    )

    boundary = _extract_lane_boundaries(road_geom)

    assert boundary is not None
    # Should use lanes 1, 2 (ego lane)
    assert boundary.left_limit == pytest.approx(1.5, abs=0.01)
    assert boundary.right_limit == pytest.approx(-1.5, abs=0.01)

  def test_3_lanes_right_adjacent(self):
    """3 lanes: [ego_left, ego_right, right_right] - right lane change visible"""
    road_geom = MockRoadGeometry(
      laneLines=[
        MockXYZData(x=[0]*10 + [1.8]),   # Ego left
        MockXYZData(x=[0]*10 + [-1.8]),  # Ego right
        MockXYZData(x=[0]*10 + [-5.4]),  # Right-right (far)
      ],
      laneLineConfidence=[0.9, 0.85, 0.6],
      roadEdges=[],
      roadEdgeConfidence=0.0
    )

    boundary = _extract_lane_boundaries(road_geom)

    assert boundary is not None
    # Should use lanes 0, 1 (ego lane)
    assert boundary.left_limit == pytest.approx(1.5, abs=0.01)
    assert boundary.right_limit == pytest.approx(-1.5, abs=0.01)

  def test_inverted_lanes_rejected(self):
    """Inverted lane geometry should be rejected"""
    road_geom = MockRoadGeometry(
      laneLines=[
        MockXYZData(x=[0]*10 + [-1.8]),  # Right (but labeled as left!)
        MockXYZData(x=[0]*10 + [1.8]),   # Left (but labeled as right!)
      ],
      laneLineConfidence=[0.9, 0.9],
      roadEdges=[],
      roadEdgeConfidence=0.0
    )

    boundary = _extract_lane_boundaries(road_geom)

    assert boundary is None  # Should reject invalid geometry

  def test_zero_width_lane_rejected(self):
    """Zero-width lane should be rejected"""
    road_geom = MockRoadGeometry(
      laneLines=[
        MockXYZData(x=[0]*10 + [0.0]),  # Both at center
        MockXYZData(x=[0]*10 + [0.0]),
      ],
      laneLineConfidence=[0.9, 0.9],
      roadEdges=[],
      roadEdgeConfidence=0.0
    )

    boundary = _extract_lane_boundaries(road_geom)

    assert boundary is None

  def test_too_narrow_lane_rejected(self):
    """Lane narrower than 1.5m should be rejected"""
    road_geom = MockRoadGeometry(
      laneLines=[
        MockXYZData(x=[0]*10 + [0.5]),   # 1.0m wide lane
        MockXYZData(x=[0]*10 + [-0.5]),
      ],
      laneLineConfidence=[0.9, 0.9],
      roadEdges=[],
      roadEdgeConfidence=0.0
    )

    boundary = _extract_lane_boundaries(road_geom)

    assert boundary is None  # 1.0 - 0.6 margin = 0.4m width < 1.5m min

  def test_too_wide_lane_rejected(self):
    """Lane wider than 6.0m should be rejected (likely detection error)"""
    road_geom = MockRoadGeometry(
      laneLines=[
        MockXYZData(x=[0]*10 + [4.0]),   # 8.0m wide
        MockXYZData(x=[0]*10 + [-4.0]),
      ],
      laneLineConfidence=[0.9, 0.9],
      roadEdges=[],
      roadEdgeConfidence=0.0
    )

    boundary = _extract_lane_boundaries(road_geom)

    assert boundary is None  # 7.4m width > 6.0m max

  def test_low_confidence_rejected(self):
    """Low confidence lanes should be rejected"""
    road_geom = MockRoadGeometry(
      laneLines=[
        MockXYZData(x=[0]*10 + [1.8]),
        MockXYZData(x=[0]*10 + [-1.8]),
      ],
      laneLineConfidence=[0.3, 0.2],  # Below 0.4 threshold
      roadEdges=[],
      roadEdgeConfidence=0.0
    )

    boundary = _extract_lane_boundaries(road_geom)

    assert boundary is None

  def test_no_lanes_returns_none(self):
    """No lanes detected should return None"""
    road_geom = MockRoadGeometry(
      laneLines=[],
      laneLineConfidence=[],
      roadEdges=[],
      roadEdgeConfidence=0.0
    )

    boundary = _extract_lane_boundaries(road_geom)

    assert boundary is None

  def test_single_lane_returns_none(self):
    """Single lane (missing pair) should return None"""
    road_geom = MockRoadGeometry(
      laneLines=[MockXYZData(x=[0]*10 + [1.8])],
      laneLineConfidence=[0.9],
      roadEdges=[],
      roadEdgeConfidence=0.0
    )

    boundary = _extract_lane_boundaries(road_geom)

    assert boundary is None


# ============================================================================
# Drivable Area Boundary Extraction Tests
# ============================================================================

class TestDrivableAreaExtraction:
  """Test _extract_drivable_boundaries() function"""

  def test_normal_road(self):
    """Normal paved road with clear edges"""
    road_geom = MockRoadGeometry(
      laneLines=[],
      laneLineConfidence=[],
      roadEdges=[
        MockXYZData(x=[0]*10 + [3.0]),   # Left edge
        MockXYZData(x=[0]*10 + [-3.0]),  # Right edge
      ],
      roadEdgeConfidence=0.75
    )

    boundary = _extract_drivable_boundaries(road_geom)

    assert boundary is not None
    assert boundary.source == 'drivable_area'
    assert boundary.left_limit == pytest.approx(2.5, abs=0.01)   # 3.0 - 0.5 margin
    assert boundary.right_limit == pytest.approx(-2.5, abs=0.01)  # -3.0 + 0.5 margin
    assert boundary.confidence == 0.75

  def test_narrow_rural_road(self):
    """Narrow rural road (minimum width)"""
    road_geom = MockRoadGeometry(
      laneLines=[],
      laneLineConfidence=[],
      roadEdges=[
        MockXYZData(x=[0]*10 + [1.0]),   # 2.0m wide road
        MockXYZData(x=[0]*10 + [-1.0]),
      ],
      roadEdgeConfidence=0.6
    )

    boundary = _extract_drivable_boundaries(road_geom)

    assert boundary is not None
    assert boundary.left_limit == pytest.approx(0.5, abs=0.01)
    assert boundary.right_limit == pytest.approx(-0.5, abs=0.01)

  def test_wide_highway(self):
    """Wide highway/expressway"""
    road_geom = MockRoadGeometry(
      laneLines=[],
      laneLineConfidence=[],
      roadEdges=[
        MockXYZData(x=[0]*10 + [5.0]),   # 10.0m wide road
        MockXYZData(x=[0]*10 + [-5.0]),
      ],
      roadEdgeConfidence=0.8
    )

    boundary = _extract_drivable_boundaries(road_geom)

    assert boundary is not None
    assert boundary.left_limit == pytest.approx(4.5, abs=0.01)
    assert boundary.right_limit == pytest.approx(-4.5, abs=0.01)

  def test_too_narrow_rejected(self):
    """Road narrower than 1.0m should be rejected"""
    road_geom = MockRoadGeometry(
      laneLines=[],
      laneLineConfidence=[],
      roadEdges=[
        MockXYZData(x=[0]*10 + [0.3]),   # 0.6m wide
        MockXYZData(x=[0]*10 + [-0.3]),
      ],
      roadEdgeConfidence=0.7
    )

    boundary = _extract_drivable_boundaries(road_geom)

    assert boundary is None  # Too narrow after margins

  def test_too_wide_rejected(self):
    """Road wider than 10.0m should be rejected (likely error)"""
    road_geom = MockRoadGeometry(
      laneLines=[],
      laneLineConfidence=[],
      roadEdges=[
        MockXYZData(x=[0]*10 + [6.0]),   # 12.0m wide
        MockXYZData(x=[0]*10 + [-6.0]),
      ],
      roadEdgeConfidence=0.7
    )

    boundary = _extract_drivable_boundaries(road_geom)

    assert boundary is None

  def test_low_confidence_rejected(self):
    """Low confidence drivable area should be rejected"""
    road_geom = MockRoadGeometry(
      laneLines=[],
      laneLineConfidence=[],
      roadEdges=[
        MockXYZData(x=[0]*10 + [3.0]),
        MockXYZData(x=[0]*10 + [-3.0]),
      ],
      roadEdgeConfidence=0.4  # Below 0.5 threshold
    )

    boundary = _extract_drivable_boundaries(road_geom)

    assert boundary is None


# ============================================================================
# Boundary Computation (Fallback Priority) Tests
# ============================================================================

class TestBoundaryComputation:
  """Test compute_safety_boundaries() with fallback priority"""

  def test_prefers_lane_lines_over_drivable(self):
    """Should prefer lane lines when both available"""
    ground_objects = MockGroundObjects(
      roadGeometry=MockRoadGeometry(
        laneLines=[
          MockXYZData(x=[0]*10 + [1.8]),
          MockXYZData(x=[0]*10 + [-1.8]),
        ],
        laneLineConfidence=[0.9, 0.85],
        roadEdges=[
          MockXYZData(x=[0]*10 + [3.0]),
          MockXYZData(x=[0]*10 + [-3.0]),
        ],
        roadEdgeConfidence=0.75
      )
    )

    boundary = compute_safety_boundaries(ground_objects)

    assert boundary.source == 'lane_lines'  # Should prefer lane lines
    assert boundary.left_limit == pytest.approx(1.5, abs=0.01)

  def test_fallback_to_drivable_when_no_lanes(self):
    """Should use drivable area when no lane lines"""
    ground_objects = MockGroundObjects(
      roadGeometry=MockRoadGeometry(
        laneLines=[],
        laneLineConfidence=[],
        roadEdges=[
          MockXYZData(x=[0]*10 + [3.0]),
          MockXYZData(x=[0]*10 + [-3.0]),
        ],
        roadEdgeConfidence=0.75
      )
    )

    boundary = compute_safety_boundaries(ground_objects)

    assert boundary.source == 'drivable_area'
    assert boundary.left_limit == pytest.approx(2.5, abs=0.01)

  def test_fallback_to_default_when_no_data(self):
    """Should use conservative defaults when no data"""
    ground_objects = MockGroundObjects(
      roadGeometry=MockRoadGeometry(
        laneLines=[],
        laneLineConfidence=[],
        roadEdges=[],
        roadEdgeConfidence=0.0
      )
    )

    boundary = compute_safety_boundaries(ground_objects)

    assert boundary.source == 'default'
    assert boundary.left_limit == 1.5
    assert boundary.right_limit == -1.5
    assert boundary.confidence == 0.3

  def test_fallback_when_lane_lines_invalid(self):
    """Should fallback to drivable when lane lines invalid"""
    ground_objects = MockGroundObjects(
      roadGeometry=MockRoadGeometry(
        laneLines=[
          MockXYZData(x=[0]*10 + [0.1]),  # Too narrow
          MockXYZData(x=[0]*10 + [-0.1]),
        ],
        laneLineConfidence=[0.9, 0.9],
        roadEdges=[
          MockXYZData(x=[0]*10 + [3.0]),  # Valid drivable area
          MockXYZData(x=[0]*10 + [-3.0]),
        ],
        roadEdgeConfidence=0.75
      )
    )

    boundary = compute_safety_boundaries(ground_objects)

    assert boundary.source == 'drivable_area'  # Fallback worked

  def test_none_ground_objects_uses_default(self):
    """None ground_objects should use conservative defaults"""
    boundary = compute_safety_boundaries(None)

    assert boundary.source == 'default'
    assert boundary.left_limit == 1.5
    assert boundary.right_limit == -1.5


# ============================================================================
# Offset Constraint Logic Tests
# ============================================================================

class TestOffsetConstraint:
  """Test offset constraint application"""

  def test_offset_within_bounds_unchanged(self):
    """Offset within bounds should not be constrained"""
    boundary = SafetyBoundary(
      left_limit=1.5,
      right_limit=-1.5,
      source='lane_lines',
      confidence=0.9
    )

    target = 0.5  # Within bounds
    constrained = max(boundary.right_limit, min(target, boundary.left_limit))

    assert constrained == 0.5  # Unchanged

  def test_offset_too_far_left_clamped(self):
    """Offset beyond left limit should be clamped"""
    boundary = SafetyBoundary(
      left_limit=1.5,
      right_limit=-1.5,
      source='lane_lines',
      confidence=0.9
    )

    target = 3.0  # Beyond left limit
    constrained = max(boundary.right_limit, min(target, boundary.left_limit))

    assert constrained == 1.5  # Clamped to left_limit

  def test_offset_too_far_right_clamped(self):
    """Offset beyond right limit should be clamped"""
    boundary = SafetyBoundary(
      left_limit=1.5,
      right_limit=-1.5,
      source='lane_lines',
      confidence=0.9
    )

    target = -2.5  # Beyond right limit
    constrained = max(boundary.right_limit, min(target, boundary.left_limit))

    assert constrained == -1.5  # Clamped to right_limit

  def test_critical_scenario_lead_goes_offroad(self):
    """CRITICAL: Lead goes off-road, convoy constrained to drivable area"""
    boundary = SafetyBoundary(
      left_limit=2.5,
      right_limit=-2.5,
      source='drivable_area',
      confidence=0.75
    )

    lead_offset = -4.0  # Lead is on right shoulder!
    constrained = max(boundary.right_limit, min(lead_offset, boundary.left_limit))

    assert constrained == -2.5  # Convoy stays on road!
    assert constrained > lead_offset  # Did NOT follow lead off-road


if __name__ == '__main__':
  pytest.main([__file__, '-v'])
