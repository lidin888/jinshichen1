"""
Tests for Traffic Light Speed Controller (TLSC)

Verifies that TLSC correctly:
- Detects traffic lights from groundObjects
- Reduces speed for red/yellow lights
- Does not intervene for green lights
- Skips intervention when lead vehicle present (safety)
- Detects stop lines using Hough line transform
"""

import numpy as np
import pytest
from cereal import log
from openpilot.selfdrive.controls.lib.eop_tlsc_controller import EopTlscController, TrafficLightAction


class TestTLSCController:
  """Test suite for TLSC controller"""

  def test_controller_initialization(self):
    """Test that controller initializes correctly"""
    tlsc = EopTlscController()
    assert hasattr(tlsc, 'enabled')
    assert hasattr(tlsc, 'use_stop_line_detection')
    assert tlsc.current_action == TrafficLightAction.NONE

  def test_disabled_controller_returns_none(self):
    """Test that disabled controller does not intervene"""
    tlsc = EopTlscController()
    tlsc.enabled = False

    # Should return None regardless of inputs
    result = tlsc.update(
      v_ego=10.0,
      a_ego=0.0,
      v_cruise=15.0,
      has_lead=False,
      ground_objects=None,
      t_since_boot=0.0
    )

    assert result is None

  def test_no_intervention_with_lead_vehicle(self):
    """Test that TLSC skips intervention when following lead vehicle"""
    tlsc = EopTlscController()
    tlsc.enabled = True

    # Even with red light, should not intervene if has_lead=True (safety)
    result = tlsc.update(
      v_ego=10.0,
      a_ego=0.0,
      v_cruise=15.0,
      has_lead=True,  # Lead vehicle present
      ground_objects=None,
      t_since_boot=0.0
    )

    assert result is None
    assert tlsc.current_action == TrafficLightAction.NONE

  def test_no_intervention_for_green_light(self):
    """Test that green light does not trigger intervention"""
    tlsc = EopTlscController()
    tlsc.enabled = True

    # Create ground objects with green traffic light
    ground_objects = self._create_ground_objects_with_traffic_light(
      state=log.GroundObjects.GroundObject.TrafficLightState.green,
      distance=30.0,
      confidence=0.9
    )

    result = tlsc.update(
      v_ego=10.0,
      a_ego=0.0,
      v_cruise=15.0,
      has_lead=False,
      ground_objects=ground_objects,
      t_since_boot=0.0
    )

    assert result is None  # No speed limit for green light
    assert tlsc.current_action == TrafficLightAction.NONE

  def test_intervention_for_red_light(self):
    """Test that red light triggers stopping behavior"""
    tlsc = EopTlscController()
    tlsc.enabled = True

    # Create ground objects with red traffic light at 50m
    ground_objects = self._create_ground_objects_with_traffic_light(
      state=log.GroundObjects.GroundObject.TrafficLightState.red,
      distance=50.0,
      confidence=0.9
    )

    result = tlsc.update(
      v_ego=15.0,  # 15 m/s = 54 km/h
      a_ego=0.0,
      v_cruise=20.0,
      has_lead=False,
      ground_objects=ground_objects,
      t_since_boot=0.0
    )

    assert result is not None  # Should return speed limit
    assert result < 15.0  # Should be less than current speed
    assert tlsc.current_action == TrafficLightAction.STOP

  def test_intervention_for_yellow_light_far(self):
    """Test that yellow light far away triggers prepare-to-stop"""
    tlsc = EopTlscController()
    tlsc.enabled = True

    # Create ground objects with yellow traffic light at 60m (far)
    ground_objects = self._create_ground_objects_with_traffic_light(
      state=log.GroundObjects.GroundObject.TrafficLightState.yellow,
      distance=60.0,
      confidence=0.8
    )

    result = tlsc.update(
      v_ego=12.0,  # 12 m/s = 43 km/h
      a_ego=0.0,
      v_cruise=15.0,
      has_lead=False,
      ground_objects=ground_objects,
      t_since_boot=0.0
    )

    # Should prepare to stop (can stop safely)
    assert result is not None
    assert result < 12.0
    assert tlsc.current_action == TrafficLightAction.PREPARE_STOP

  def test_no_intervention_for_yellow_light_too_close(self):
    """Test that yellow light too close does not trigger (would require hard braking)"""
    tlsc = EopTlscController()
    tlsc.enabled = True

    # Create ground objects with yellow traffic light very close
    ground_objects = self._create_ground_objects_with_traffic_light(
      state=log.GroundObjects.GroundObject.TrafficLightState.yellow,
      distance=10.0,  # Very close
      confidence=0.8
    )

    result = tlsc.update(
      v_ego=15.0,  # Fast approach
      a_ego=0.0,
      v_cruise=20.0,
      has_lead=False,
      ground_objects=ground_objects,
      t_since_boot=0.0
    )

    # Should NOT intervene - too close to stop safely
    # (would require emergency braking or running red)
    assert result is None
    assert tlsc.current_action == TrafficLightAction.NONE

  def test_no_intervention_for_low_confidence(self):
    """Test that low-confidence detections are ignored"""
    tlsc = EopTlscController()
    tlsc.enabled = True

    # Create ground objects with red light but low confidence
    ground_objects = self._create_ground_objects_with_traffic_light(
      state=log.GroundObjects.GroundObject.TrafficLightState.red,
      distance=40.0,
      confidence=0.2  # Low confidence (< MIN_CONFIDENCE)
    )

    result = tlsc.update(
      v_ego=10.0,
      a_ego=0.0,
      v_cruise=15.0,
      has_lead=False,
      ground_objects=ground_objects,
      t_since_boot=0.0
    )

    assert result is None  # Should ignore low-confidence detection
    assert tlsc.current_action == TrafficLightAction.NONE

  def test_stop_line_detection_with_horizontal_line(self):
    """Test Hough line detection for stop line"""
    tlsc = EopTlscController()

    # Create synthetic image with horizontal white line (stop line)
    frame = np.zeros((480, 640, 3), dtype=np.uint8)

    # Draw horizontal white line in lower part of frame (stop line)
    y_line = 400  # Near bottom of frame
    cv2.line(frame, (100, y_line), (540, y_line), (255, 255, 255), 10)

    # Detect stop line
    distance = tlsc._detect_stop_line(frame, traffic_light_y_rel=0.0)

    # Should detect a stop line
    assert distance is not None
    assert distance > 0.0  # Should return positive distance

  def test_stop_line_detection_no_line(self):
    """Test that no stop line is detected in blank frame"""
    tlsc = EopTlscController()

    # Create blank frame (no lines)
    frame = np.zeros((480, 640, 3), dtype=np.uint8)

    # Should not detect any stop line
    distance = tlsc._detect_stop_line(frame, traffic_light_y_rel=0.0)

    assert distance is None

  def test_stopping_distance_calculation(self):
    """Test stopping distance physics calculation"""
    tlsc = EopTlscController()

    # At 15 m/s with comfortable deceleration (-2.0 m/s²)
    # d = v²/(2|a|) + v*reaction_time
    # d = 15²/(2*2.0) + 15*1.0 = 56.25 + 15 = 71.25m
    v_ego = 15.0
    distance = tlsc._calculate_stopping_distance(v_ego, tlsc.COMFORTABLE_DECEL)

    assert distance > 70.0
    assert distance < 75.0  # Should be around 71.25m

  def test_no_intervention_when_stopped(self):
    """Test that controller does not intervene when vehicle is stopped"""
    tlsc = EopTlscController()
    tlsc.enabled = True

    ground_objects = self._create_ground_objects_with_traffic_light(
      state=log.GroundObjects.GroundObject.TrafficLightState.red,
      distance=10.0,
      confidence=0.9
    )

    result = tlsc.update(
      v_ego=0.5,  # Nearly stopped
      a_ego=0.0,
      v_cruise=15.0,
      has_lead=False,
      ground_objects=ground_objects,
      t_since_boot=0.0
    )

    # Should not intervene when nearly stopped
    assert result is None

  # Helper methods

  def _create_ground_objects_with_traffic_light(self, state, distance, confidence):
    """Create mock GroundObjects message with traffic light"""
    msg = log.GroundObjects.new_message()

    # Create single traffic light object
    objects = msg.init('objects', 1)
    obj = objects[0]

    obj.trackId = 1
    obj.prob = 0.9
    obj.dRel = distance
    obj.yRel = 0.0  # Centered in lane
    obj.vRel = 0.0  # Stationary
    obj.groundType = log.GroundObjects.GroundType.unknown  # Traffic lights use unknown
    obj.trafficLightState = state
    obj.trafficLightConfidence = confidence
    obj.measured = True
    obj.stationary = True

    return msg


if __name__ == "__main__":
  pytest.main([__file__, "-v"])
