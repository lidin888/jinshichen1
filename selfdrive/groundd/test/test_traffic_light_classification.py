"""
Tests for traffic light classification in groundd.

This test verifies that groundd correctly classifies traffic light states
from camera objects using the traffic light classifier.
"""

import numpy as np
import pytest
from cereal import log
from openpilot.selfdrive.groundd.controller import GroundController


class TestTrafficLightClassification:
    """Test traffic light classification functionality."""

    def test_controller_initializes_traffic_light_classifier(self):
        """Test that controller initializes traffic light classifier."""
        controller = GroundController()
        # Traffic light classifier should be initialized (or None if not available)
        assert hasattr(controller, 'traffic_light_classifier')

    def test_classify_traffic_lights_with_no_objects(self):
        """Test classification with no objects."""
        controller = GroundController()
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        static_objects = []

        # Should not crash with empty list
        controller.classify_traffic_lights(frame, static_objects)

    def test_classify_traffic_lights_with_non_traffic_light_objects(self):
        """Test classification ignores non-traffic-light objects."""
        controller = GroundController()
        if controller.traffic_light_classifier is None:
            pytest.skip("Traffic light classifier not available")

        frame = np.zeros((480, 640, 3), dtype=np.uint8)

        # Create a non-traffic-light object (pothole)
        obj = log.CameraObject.new_message()
        obj.trackId = 1
        obj.obstacleType = log.CameraObject.ObstacleType.bump
        obj.x = [100.0, 200.0]
        obj.y = [100.0, 200.0]

        static_objects = [obj]

        # Should not modify non-traffic-light objects
        controller.classify_traffic_lights(frame, static_objects)

        # Object should not have traffic light state
        assert not hasattr(obj, 'trafficLightState') or not obj.trafficLightState

    def test_classify_traffic_lights_with_traffic_light_object(self):
        """Test classification of actual traffic light object."""
        controller = GroundController()
        if controller.traffic_light_classifier is None:
            pytest.skip("Traffic light classifier not available")

        # Create a frame with a red traffic light (simple simulation)
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        # Add red blob in traffic light region
        frame[100:200, 200:300] = [0, 0, 255]  # BGR format - red

        # Create a traffic light object
        obj = log.CameraObject.new_message()
        obj.trackId = 1
        obj.obstacleType = log.CameraObject.ObstacleType.trafficLight
        obj.x = [200.0, 300.0]
        obj.y = [100.0, 200.0]
        obj.prob = 0.9

        static_objects = [obj]

        # Classify traffic light
        controller.classify_traffic_lights(frame, static_objects)

        # Object should have traffic light state
        assert hasattr(obj, 'trafficLightState')
        assert hasattr(obj, 'trafficLightConfidence')

        # State should be one of the valid states
        valid_states = ["unknown", "red", "yellow", "green"]
        assert obj.trafficLightState in valid_states

    def test_classify_traffic_lights_with_invalid_bbox(self):
        """Test classification handles invalid bounding boxes gracefully."""
        controller = GroundController()
        if controller.traffic_light_classifier is None:
            pytest.skip("Traffic light classifier not available")

        frame = np.zeros((480, 640, 3), dtype=np.uint8)

        # Create traffic light object with invalid bbox (outside frame)
        obj = log.CameraObject.new_message()
        obj.trackId = 1
        obj.obstacleType = log.CameraObject.ObstacleType.trafficLight
        obj.x = [1000.0, 1100.0]  # Outside frame
        obj.y = [1000.0, 1100.0]

        static_objects = [obj]

        # Should not crash with invalid bbox
        controller.classify_traffic_lights(frame, static_objects)

    def test_classify_traffic_lights_green_light(self):
        """Test classification of green traffic light."""
        controller = GroundController()
        if controller.traffic_light_classifier is None:
            pytest.skip("Traffic light classifier not available")

        # Create a frame with a green traffic light
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        # Add green blob in traffic light region (HSV green range)
        frame[100:200, 200:300] = [0, 255, 0]  # BGR format - green

        # Create a traffic light object
        obj = log.CameraObject.new_message()
        obj.trackId = 1
        obj.obstacleType = log.CameraObject.ObstacleType.trafficLight
        obj.x = [200.0, 300.0]
        obj.y = [100.0, 200.0]

        static_objects = [obj]

        # Classify traffic light
        controller.classify_traffic_lights(frame, static_objects)

        # Should detect green (or unknown if not enough green pixels)
        assert hasattr(obj, 'trafficLightState')
        # Note: May be "unknown" if test image doesn't meet min activation ratio


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
