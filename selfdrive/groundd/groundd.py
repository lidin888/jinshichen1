#!/usr/bin/env python3
"""
Ground evaluation daemon for static ground-based object detection.

Responsibilities:
  * Detect static ground objects (potholes, speedbumps, road edges)
  * Analyze road surface quality and drivability
  * Integrate with stereod depth for 3D positioning
  * Publish groundObjects for gridd/trackd integration
  * Provide ground condition assessment

Integration:
  * Subscribes to camera feeds and stereo depth maps
  * Subscribes to PP-LiteSeg segmentation (optional)
  * Publishes groundObjects for system integration
"""

from __future__ import annotations

import time
import logging
import numpy as np
from typing import Optional, Dict, Tuple, List

import cereal.messaging as messaging
from cereal import log
from msgq.visionipc import VisionIpcClient, VisionStreamType
from openpilot.common.params import Params
from openpilot.selfdrive.stereod.calibration import StereoVisionCalibrator
from openpilot.common.realtime import Ratekeeper, config_realtime_process, BIG_CORES
from openpilot.common.swaglog import cloudlog

from openpilot.selfdrive.groundd.controller import (
    GroundController,
    GroundObjectPayload,
)
from openpilot.selfdrive.groundd.ground_geometry import (
    extract_road_edges,
    edge_to_xyzdata,
    compute_edge_confidence,
)

# Static obstacle types that groundd should process
# NOTE: Animals are DYNAMIC obstacles handled by gridd (not groundd)
STATIC_OBSTACLE_TYPES = {
    log.CameraObject.ObstacleType.bump,
    log.CameraObject.ObstacleType.speedBump,
    log.CameraObject.ObstacleType.debris,
    log.CameraObject.ObstacleType.cone,
    log.CameraObject.ObstacleType.trafficLight,
    # Explicitly NOT included: animal (gridd handles all animals as dynamic obstacles)
}

EP_GROUND_ENABLED = "EPGroundEnabled"
EP_GROUND_AVAILABLE = "EPGroundAvailable"
EP_POTHOLE_MODEL_PATH = "EPPotholeModelPath"

logger = logging.getLogger(__name__)


class GroundDaemon:
    """Daemon for ground evaluation and static object detection."""
    
    def __init__(self) -> None:
        self.params = Params()

        # Check if enabled - exit early if disabled to save resources
        if not self.params.get_bool(EP_GROUND_ENABLED):
            logger.info("GroundD: disabled via EPGroundEnabled parameter")
            self.params.put_bool(EP_GROUND_AVAILABLE, False)
            raise SystemExit(0)

        self.controller = GroundController()
        self.rk = Ratekeeper(self.controller.processing_fps, print_delay_threshold=0.05)

        # Setup messaging
        self.pm = messaging.PubMaster(["groundObjects"])
        self.sm = messaging.SubMaster([
            "deviceState", "selfdriveState", "carState",
            "liveCalibration",
            "modelV2",         # Vision model for calibration ground truth
            "stereoObjects",   # YOLO detections from stereod (filter for static objects)
            "stereoGround",    # Road surface metadata from stereod
            "voxelObjects",    # Voxel-based unknown obstacles from voxeld (filter for static ground obstacles)
        ])

        # VisionIPC clients
        self.camera_clients: Dict[str, VisionIpcClient] = {}
        self.depth_client: Optional[VisionIpcClient] = None

        # Stereo vision calibration (sample collection only, stereod applies calibration)
        self.vision_calibrator = StereoVisionCalibrator()
        self.vision_calibrator.load_from_params(self.params)  # Load existing calibration
        self._last_calib_time = 0.0
        self._calib_interval = 10.0  # Calibrate every 10 seconds
        logger.info("Stereo calibration: groundd will collect lane samples")

        self._setup_vision_clients()
        self._check_availability()
        
    def _setup_vision_clients(self) -> None:
        """Initialize VisionIPC clients for cameras and depth."""
        try:
            # Main road camera for ground analysis
            road_client = VisionIpcClient("camerad", VisionStreamType.VISION_STREAM_ROAD, True, None)
            if road_client.connect(False):
                self.camera_clients["road"] = road_client
                logger.info("Connected to road camera stream")
            
            # Wide road camera as fallback
            wide_client = VisionIpcClient("camerad", VisionStreamType.VISION_STREAM_WIDE_ROAD, True, None)
            if wide_client.connect(False):
                self.camera_clients["wide_road"] = wide_client
                logger.info("Connected to wide road camera stream")
            
            # Stereo depth map for 3D positioning
            depth_client = VisionIpcClient("stereod", VisionStreamType.VISION_STREAM_STEREO_DEPTH, True, None)
            if depth_client.connect(False):
                self.depth_client = depth_client
                logger.info("Connected to stereo depth stream")
            
        except Exception as e:
            logger.warning(f"VisionIPC setup failed: {e}")
    
    def _check_availability(self) -> None:
        """Check if ground evaluation functionality is available."""
        available = (
            self.controller.is_available() and
            len(self.camera_clients) > 0
        )
        self.params.put_bool(EP_GROUND_AVAILABLE, available)
        logger.info(f"Ground daemon availability: {available}")

    def _extract_static_objects(self) -> List[log.CameraObject]:
        """Extract static ground objects from stereoObjects feed."""
        if not self.sm.updated["stereoObjects"]:
            return []

        stereo_objs = self.sm["stereoObjects"].objects
        if not stereo_objs:
            return []

        # Filter for static obstacle types
        static_objs = [
            obj for obj in stereo_objs
            if hasattr(obj, "obstacleType") and obj.obstacleType in STATIC_OBSTACLE_TYPES
        ]

        return static_objs

    def _extract_voxel_ground_objects(self) -> List[log.VoxelObject]:
        """Extract static ground obstacles from voxelObjects feed."""
        if not self.sm.updated.get("voxelObjects", False):
            return []

        voxel_objs = self.sm["voxelObjects"].objects
        if not voxel_objs:
            return []

        # Static ground voxel types (groundd processes)
        STATIC_VOXEL_TYPES = {
            log.CameraObject.ObstacleType.bump,
            log.CameraObject.ObstacleType.speedBump,
            log.CameraObject.ObstacleType.debris,
        }

        # Filter for static ground obstacle types
        static_voxels = [
            obj for obj in voxel_objs
            if hasattr(obj, "obstacleType") and obj.obstacleType in STATIC_VOXEL_TYPES
        ]

        return static_voxels
    
    def _read_frame(self, client: VisionIpcClient) -> Optional[Tuple[np.ndarray, int]]:
        """Read frame from VisionIPC client."""
        buf = client.recv()
        if buf is None:
            return None
        try:
            frame = np.frombuffer(buf.data, dtype=np.uint8).reshape((buf.height, buf.width, 3))
            return frame, buf.timestamp_sof
        except Exception:
            return None
    
    def _read_depth_map(self, client: VisionIpcClient) -> Optional[Tuple[np.ndarray, int]]:
        """Read depth map from VisionIPC client."""
        buf = client.recv()
        if buf is None:
            return None
        try:
            # Assuming depth is stored as float32
            depth_map = np.frombuffer(buf.data, dtype=np.float32).reshape((buf.height, buf.width))
            return depth_map, buf.timestamp_sof
        except Exception:
            return None
    
    def _should_process(self) -> bool:
        """Check if ground processing should run."""
        if not self.params.get_bool(EP_GROUND_ENABLED):
            return False
        
        self.sm.update(0)
        
        # Check if we're in a valid driving state
        if not self.sm.seen["selfdriveState"]:
            return False
        
        # Check car state
        if self.sm.seen["carState"]:
            car_state = self.sm["carState"]
            # Don't process when parked or at very low speeds
            if car_state.vEgo < 0.1:  # 0.1 m/s minimum
                return False
        
        return True
    
    def _get_best_camera_client(self) -> Optional[VisionIpcClient]:
        """Get the best available camera client for ground analysis."""
        # Prefer road camera, fallback to wide road
        return self.camera_clients.get("road") or self.camera_clients.get("wide_road")
    
    def _obstacle_type_to_ground_type(self, obstacle_type: log.CameraObject.ObstacleType) -> log.GroundObjects.GroundType:
        """Map CameraObject.ObstacleType to GroundObjects.GroundType."""
        mapping = {
            log.CameraObject.ObstacleType.bump: log.GroundObjects.GroundType.bump,
            log.CameraObject.ObstacleType.speedBump: log.GroundObjects.GroundType.bump,
            log.CameraObject.ObstacleType.debris: log.GroundObjects.GroundType.debris,
            log.CameraObject.ObstacleType.cone: log.GroundObjects.GroundType.debris,  # Treat as debris
            log.CameraObject.ObstacleType.trafficLight: log.GroundObjects.GroundType.unknown,  # Marker only
        }
        return mapping.get(obstacle_type, log.GroundObjects.GroundType.unknown)

    def _get_depth_map(self) -> Optional[np.ndarray]:
        """
        Get depth map from depth client (VisionIPC).

        Returns:
            Depth map (H×W float32) in meters, or None if unavailable
        """
        if self.depth_client is None:
            return None

        try:
            result = self._read_depth_map(self.depth_client)
            if result is None:
                return None

            depth_map, _ = result
            return depth_map
        except Exception as e:
            cloudlog.error(f"Failed to read depth map: {e}")
            return None

    def _parse_segmentation_mask(self, stereo_ground) -> Optional[np.ndarray]:
        """
        Parse segmentation mask from stereoGround message.

        Phase 1 Road Segmentation Integration - receives PP-LiteSeg mask from stereod.

        Args:
            stereo_ground: stereoGround message from stereod

        Returns:
            Segmentation mask (H×W uint8) with Cityscapes class IDs, or None if unavailable
        """
        if not stereo_ground.hasSegmentation:
            return None

        if not stereo_ground.segmentationMask or len(stereo_ground.segmentationMaskShape) != 2:
            return None

        try:
            h, w = stereo_ground.segmentationMaskShape
            mask = np.frombuffer(stereo_ground.segmentationMask, dtype=np.uint8)

            if mask.size != h * w:
                cloudlog.error(f"Segmentation mask size mismatch: {mask.size} != {h}×{w}")
                return None

            return mask.reshape(h, w)
        except Exception as e:
            cloudlog.error(f"Failed to parse segmentation mask: {e}")
            return None

    def _get_left_rectified_frame(self) -> Optional[np.ndarray]:
        """
        Get left rectified camera frame from VisionIPC.

        Returns:
            BGR frame (H×W×3 uint8), or None if unavailable
        """
        if self.camera_client is None:
            return None

        try:
            result = self._read_frame(self.camera_client)
            if result is None:
                return None

            frame, _ = result
            return frame
        except Exception as e:
            cloudlog.error(f"Failed to read left frame: {e}")
            return None

    def _lane_to_xyzdata(self, lane_line) -> log.XYZTData:
        """
        Convert LaneLineData to XYZTData for cereal message.

        Args:
            lane_line: LaneLineData with x, y, z arrays (33 points)

        Returns:
            XYZTData cereal struct
        """
        xyzt = messaging.new_message('testJoystick').testJoystick  # Dummy to get builder
        # TODO: Use proper builder initialization
        # For now, return data structure that can be assigned
        class XYZTDataStruct:
            def __init__(self, lane):
                self.x = lane.x.tolist()
                self.y = lane.y.tolist()
                self.z = lane.z.tolist()
                self.t = [0.0] * 33  # Time not used for static geometry

        return XYZTDataStruct(lane_line)

    def _publish_ground_objects(self, static_objs: List[log.CameraObject]) -> None:
        """Publish ground objects message from static camera objects."""
        msg = messaging.new_message("groundObjects")
        ground_msg = msg.groundObjects

        # Set metadata
        ground_msg.mdMonoTime = int(time.monotonic() * 1e9)
        if self.sm.seen["carState"]:
            ground_msg.carStateMonoTime = self.sm["carState"].logMonoTime

        # Set road surface info from stereoGround if available
        if self.sm.updated["stereoGround"]:
            stereo_ground = self.sm["stereoGround"]
            ground_msg.roadSurface.drivableProb = 0.9  # Assume drivable (stereod validates depth)
            ground_msg.roadSurface.condition = log.GroundObjects.GroundType.smooth  # Default
            ground_msg.roadSurface.roughness = 0.3  # Placeholder (refine later)

            # NEW: Parse segmentation mask (Phase 1 Road Segmentation Integration)
            seg_mask = self._parse_segmentation_mask(stereo_ground)
            if seg_mask is not None:
                logger.debug(f"Received segmentation mask: {seg_mask.shape}, unique classes: {np.unique(seg_mask)}")

                # Extract road mask (class 0 = road in Cityscapes)
                road_mask = (seg_mask == 0) if seg_mask is not None else None

                # Phase 3: Extract road geometry from segmentation + depth
                depth_map = self._get_depth_map()
                if depth_map is not None:
                    try:
                        left_edge, right_edge = extract_road_edges(seg_mask, depth_map)
                        confidence = compute_edge_confidence(left_edge, right_edge)

                        # Populate roadGeometry field
                        ground_msg.roadGeometry.roadEdges = [
                            edge_to_xyzdata(left_edge),
                            edge_to_xyzdata(right_edge)
                        ]
                        ground_msg.roadGeometry.roadEdgeConfidence = confidence
                        ground_msg.roadGeometry.detectionSource = log.GroundObjects.RoadGeometry.DetectionSource.hybrid
                        ground_msg.roadGeometry.validRange = float(max(left_edge[:, 0]))  # Max reliable distance

                        # NEW: Detect lane lines and stop lines (integrated with groundd, constrained to road area)
                        left_frame = self._get_left_rectified_frame()
                        if left_frame is not None and self.controller.line_controller is not None:
                            try:
                                # Detect lines (stop + ALL lanes, constrained to road segmentation)
                                stop_lines, all_lanes = self.controller.detect_lines(
                                    left_frame, depth_map, road_mask=road_mask
                                )

                                # Populate stop lines
                                if stop_lines:
                                    stop_list = ground_msg.roadGeometry.init('stopLines', len(stop_lines))
                                    for idx, line in enumerate(stop_lines):
                                        sl = stop_list[idx]
                                        sl.x1 = int(line.x1)
                                        sl.y1 = int(line.y1)
                                        sl.x2 = int(line.x2)
                                        sl.y2 = int(line.y2)
                                        sl.length = float(line.length)
                                        sl.prob = 1.0
                                        sl.distance = float(getattr(line, 'distance', 0.0))
                                        sl.lateralOffset = float(getattr(line, 'lateral_offset', 0.0))
                                        sl.trackId = 0

                                # Populate ALL lane lines (sorted left-to-right, like modelV2)
                                if all_lanes:
                                    ground_msg.roadGeometry.laneLines = [self._lane_to_xyzdata(ll) for ll in all_lanes]
                                    ground_msg.roadGeometry.laneLineConfidence = [ll.prob for ll in all_lanes]
                                    logger.debug(f"Line detection: {len(stop_lines)} stop lines, {len(all_lanes)} lane lines (sorted L→R)")

                                    # Collect calibration samples by matching with modelV2
                                    if self.sm.updated["modelV2"] and self.sm["modelV2"].laneLines:
                                        self._collect_lane_calibration_samples(all_lanes, self.sm["modelV2"])
                                else:
                                    ground_msg.roadGeometry.laneLines = []
                                    ground_msg.roadGeometry.laneLineConfidence = []

                            except Exception as e:
                                cloudlog.error(f"Line detection failed: {e}")
                                ground_msg.roadGeometry.laneLines = []
                                ground_msg.roadGeometry.laneLineConfidence = []
                        else:
                            ground_msg.roadGeometry.laneLines = []
                            ground_msg.roadGeometry.laneLineConfidence = []

                        ground_msg.roadGeometry.visionAgreement = 0.0  # Phase 4

                        logger.debug(f"Road geometry extracted: confidence={confidence:.2f}, range={ground_msg.roadGeometry.validRange:.1f}m")
                    except Exception as e:
                        cloudlog.error(f"Road geometry extraction failed: {e}")
                        # Leave roadGeometry empty on error
        else:
            ground_msg.roadSurface.drivableProb = 0.0
            ground_msg.roadSurface.condition = log.GroundObjects.GroundType.unknown
            ground_msg.roadSurface.roughness = 0.0

        # Convert static camera objects to ground objects
        objects_list = ground_msg.init("objects", len(static_objs))
        for idx, cam_obj in enumerate(static_objs):
            obj_msg = objects_list[idx]
            obj_msg.trackId = cam_obj.trackId
            obj_msg.prob = cam_obj.prob
            obj_msg.dRel = cam_obj.dRel
            obj_msg.yRel = cam_obj.yRel
            obj_msg.vRel = 0.0  # Static objects don't move

            # Copy trajectory (single point for static)
            obj_msg.x = list(cam_obj.x) if cam_obj.x else [cam_obj.dRel]
            obj_msg.y = list(cam_obj.y) if cam_obj.y else [cam_obj.yRel]
            obj_msg.xStd = cam_obj.xStd
            obj_msg.yStd = cam_obj.yStd

            # Ground-specific properties
            obj_msg.groundType = self._obstacle_type_to_ground_type(cam_obj.obstacleType)
            obj_msg.depth = cam_obj.dRel  # Use depth as 3D distance
            obj_msg.width = 1.0  # Placeholder (refine from bbox)
            obj_msg.length = 1.0  # Placeholder

            # Source metadata
            obj_msg.cameraSources = ["stereo"]  # From stereod
            obj_msg.measured = True  # Direct stereo measurement
            obj_msg.stationary = True  # All ground objects are static

            # Traffic light classification results (if available)
            if hasattr(cam_obj, 'trafficLightState') and cam_obj.trafficLightState:
                # Map string state to cereal enum
                state_map = {
                    "unknown": log.GroundObjects.GroundObject.TrafficLightState.unknown,
                    "red": log.GroundObjects.GroundObject.TrafficLightState.red,
                    "yellow": log.GroundObjects.GroundObject.TrafficLightState.yellow,
                    "green": log.GroundObjects.GroundObject.TrafficLightState.green,
                }
                obj_msg.trafficLightState = state_map.get(
                    cam_obj.trafficLightState,
                    log.GroundObjects.GroundObject.TrafficLightState.unknown
                )
                obj_msg.trafficLightConfidence = float(cam_obj.trafficLightConfidence)

        self.pm.send("groundObjects", msg)
    
    def _collect_lane_calibration_samples(self, stereo_lanes: List, model_v2) -> None:
        """
        Collect calibration samples by matching stereo lanes with modelV2 lanes.

        Args:
            stereo_lanes: Detected lanes from groundd (sorted left-to-right)
            model_v2: modelV2 message with ground truth lane lines
        """
        import time

        # Extract modelV2 lanes (also sorted left-to-right)
        model_lanes = model_v2.laneLines
        model_probs = model_v2.laneLineProbs

        if not model_lanes or not stereo_lanes:
            return

        # Simple matching: assume both are sorted left-to-right, match by index
        # More robust matching could use lateral position proximity
        for idx, (stereo_lane, model_lane, model_prob) in enumerate(zip(stereo_lanes, model_lanes, model_probs)):
            # Sample at 10m distance (index ~10 in the 33-point arrays)
            sample_idx = 10  # ~10m ahead

            if len(model_lane.x) > sample_idx and len(stereo_lane.x) > sample_idx:
                model_x = model_lane.x[sample_idx]  # Lateral position from modelV2
                stereo_x = stereo_lane.x[sample_idx]  # Lateral position from stereo

                # Only collect if both have valid data
                if abs(model_x) < 10.0 and abs(stereo_x) < 10.0:  # Sanity check
                    self.vision_calibrator.add_lane_sample(model_x, stereo_x, model_prob)

        # Periodically run calibration and save results
        current_time = time.monotonic()
        if current_time - self._last_calib_time > self._calib_interval:
            if self.vision_calibrator.calibrate():
                logger.info("Stereo calibration: %s", self.vision_calibrator.get_calibration_status())
                self.vision_calibrator.save_to_params(self.params)  # Save for stereod to load
            self._last_calib_time = current_time

    def run(self) -> None:
        """Main daemon loop."""
        logger.info("Starting ground evaluation daemon")

        while True:
            self.rk.keep_time()

            # Update message subscribers
            self.sm.update(0)

            # Extract static objects from stereoObjects
            static_objs = self._extract_static_objects()

            # Classify traffic lights if we have camera access
            if static_objs:
                camera_client = self._get_best_camera_client()
                if camera_client is not None:
                    try:
                        frame_data = self._read_frame(camera_client)
                        if frame_data is not None:
                            frame, timestamp = frame_data
                            # Classify traffic light states in-place
                            self.controller.classify_traffic_lights(frame, static_objs)
                    except Exception as e:
                        logger.debug(f"Traffic light classification failed: {e}")

            # Publish ground objects (even if empty, for downstream consumers)
            try:
                self._publish_ground_objects(static_objs)
            except Exception as e:
                logger.error(f"Ground object publishing failed: {e}")
                cloudlog.exception("Ground publishing error")


def main():
    """Main entry point."""
    # HSV traffic light classification is lightweight (~3.9ms) - use LITTLE cores
    # This frees BIG cores for safety-critical daemons (tc275, stereod, voxeld)
    from openpilot.common.realtime import LITTLE_CORES
    config_realtime_process(LITTLE_CORES, 5)  # Cores 0-3 (was incorrectly BIG_CORES)
    
    daemon = GroundDaemon()
    daemon.run()


if __name__ == "__main__":
    main()
