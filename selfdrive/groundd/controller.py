"""
Ground evaluation controller for static ground-based object detection.

This module integrates:
- PP-LiteSeg for road surface segmentation
- Ground object axmodel for pothole/bump detection
- Stereo depth information for 3D positioning
- Ground surface quality assessment
"""

from __future__ import annotations

import time
import logging
import numpy as np
from dataclasses import dataclass
from typing import List, Optional, Dict, Tuple
from pathlib import Path

import cv2
from cereal import log
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
# Default model path for road segmentation
from pathlib import Path as _Path
def get_road_seg_rknn_path() -> _Path:
    return _Path("/data/models/pp_liteseg_rk3588.rknn")

# Optional imports for RKNN models
try:
    from openpilot.selfdrive.modeld.vision.pp_liteseg_rknn import PPLiteSegRKNN
except ImportError:
    PPLiteSegRKNN = None

try:
    from openpilot.selfdrive.modeld.runners.rknn_runner import RKNNRunner
except ImportError:
    RKNNRunner = None

try:
    from openpilot.selfdrive.groundd.traffic_light_classifier import TrafficLightClassifier, TrafficLightClassifierConfig
except ImportError:
    TrafficLightClassifier = None
    TrafficLightClassifierConfig = None

try:
    from openpilot.selfdrive.groundd.line_detector import UnifiedLineDetector
    from openpilot.selfdrive.groundd.line_controller import LineController, LaneLineData
except ImportError:
    UnifiedLineDetector = None
    LineController = None
    LaneLineData = None

logger = logging.getLogger(__name__)

# Model paths - following the pattern from plated and modeld
POTHOLE_RKNN_PATH = Path(__file__).parent / "models" / "pothole_detection.rknn"
POTHOLE_METADATA_PATH = Path(__file__).parent / "models" / "pothole_metadata.pkl"
PP_LITESEG_RKNN_PATH = get_road_seg_rknn_path()

# Processing parameters
DEFAULT_PROCESSING_FPS = 20.0
MIN_DETECTION_CONFIDENCE = 0.3
MIN_POTHOLE_DEPTH = 0.05  # 5cm minimum depth for pothole
MAX_POTHOLE_WIDTH = 2.0   # 2 meters maximum width
MIN_SURFACE_AREA = 0.1    # 0.1 m² minimum surface area


GroundType = log.GroundObjects.GroundType


@dataclass
class GroundObjectDetection:
    """Represents a detected pothole or ground anomaly."""
    x: float  # X coordinate in meters (forward distance)
    y: float  # Y coordinate in meters (lateral distance)
    depth: float  # Estimated depth in meters
    width: float  # Estimated width in meters
    length: float  # Estimated length in meters
    confidence: float  # Detection confidence (0.0-1.0)
    ground_type: GroundType
    
    @property
    def d_rel(self) -> float:
        """Relative distance along road (forward)."""
        return self.x
    
    @property
    def y_rel(self) -> float:
        """Relative distance across road (lateral)."""
        return self.y
    
    @property
    def v_rel(self) -> float:
        """Relative velocity (0 for stationary objects)."""
        return 0.0


@dataclass
class RoadSurfaceAnalysis:
    """Analysis of road surface quality and drivability."""
    drivable_prob: float  # Probability that surface is drivable
    condition: GroundType
    roughness: float  # Surface roughness (0.0 = smooth, 1.0 = very rough)
    
    def __post_init__(self):
        self.drivable_prob = max(0.0, min(1.0, self.drivable_prob))
        self.roughness = max(0.0, min(1.0, self.roughness))


@dataclass
class GroundObject:
    """Ground object for messaging."""
    track_id: int
    confidence: float
    d_rel: float
    y_rel: float
    v_rel: float
    x_points: List[float]
    y_points: List[float]
    x_std: float
    y_std: float
    ground_type: GroundType
    depth: float
    width: float
    length: float
    camera_sources: List[str]
    measured: bool
    stationary: bool
    # Traffic light specific fields
    traffic_light_state: Optional[str] = None  # "red", "yellow", "green", "unknown"
    traffic_light_confidence: float = 0.0


@dataclass
class GroundObjectPayload:
    """Payload for surface object publication."""
    objects: List[GroundObject]
    road_surface: RoadSurfaceAnalysis


class GroundController:
    """Controller for surface evaluation and pothole detection."""

    def __init__(self) -> None:
        self.params = Params()
        self.processing_fps = DEFAULT_PROCESSING_FPS

        # Initialize models
        self.pothole_runner = None
        self.pothole_metadata = None
        self.pp_liteseg_runner = None
        self.traffic_light_classifier = None
        self.line_controller = None

        # Surface analysis state
        self.frame_id = 0
        self.track_id_counter = 0

        self._initialize_models()
    
    def _initialize_models(self) -> None:
        """Initialize RKNN models for pothole detection and segmentation."""
        try:
            # Initialize pothole detection model
            if POTHOLE_RKNN_PATH.exists() and RKNNRunner is not None:
                self.pothole_runner = RKNNRunner(
                    str(POTHOLE_RKNN_PATH), 
                    use_npu_cores="all",
                    input_keys=["image"]
                )
                logger.info("✅ Pothole detection RKNN model initialized")
                
                # Load metadata if available
                if POTHOLE_METADATA_PATH.exists():
                    import pickle
                    with open(POTHOLE_METADATA_PATH, 'rb') as f:
                        self.pothole_metadata = pickle.load(f)
            else:
                logger.warning("Pothole detection model not available")
            
            # Initialize PP-LiteSeg for road surface segmentation
            if PP_LITESEG_RKNN_PATH.exists() and PPLiteSegRKNN is not None:
                self.pp_liteseg_runner = PPLiteSegRKNN(str(PP_LITESEG_RKNN_PATH))
                logger.info("✅ PP-LiteSeg RKNN model initialized")
            else:
                logger.info("PP-LiteSeg model not available, using fallback surface analysis")

            # Initialize traffic light classifier
            if TrafficLightClassifier is not None:
                cfg = TrafficLightClassifierConfig()
                self.traffic_light_classifier = TrafficLightClassifier(cfg)
                logger.info("✅ Traffic light classifier initialized")
            else:
                logger.info("Traffic light classifier not available")

            # Initialize line detection (stop lines + lane lines)
            if LineController is not None:
                self.line_controller = LineController()
                logger.info("✅ Line detection (stop + lane lines) initialized")
            else:
                logger.info("Line detection not available")

        except Exception as e:
            logger.error(f"Model initialization failed: {e}")
            cloudlog.exception("Surface controller model initialization error")
    
    def is_available(self) -> bool:
        """Check if surface evaluation is available."""
        return self.pothole_runner is not None or self.pp_liteseg_runner is not None
    
    def _detect_ground_objects(self, frame: np.ndarray, depth_map: Optional[np.ndarray] = None) -> List[GroundObjectDetection]:
        """Run pothole detection on the input frame."""
        if self.pothole_runner is None:
            return []
        
        try:
            # Prepare input for pothole model
            input_data = self._prepare_pothole_input(frame)
            
            # Run inference
            outputs = self.pothole_runner.run_inference(input_data)
            
            # Parse detection results
            detections = self._parse_pothole_detections(outputs, frame.shape, depth_map)
            
            # Filter by confidence and size
            filtered_detections = [
                det for det in detections 
                if det.confidence >= MIN_DETECTION_CONFIDENCE
                and det.width <= MAX_POTHOLE_WIDTH
                and (depth_map is None or det.depth >= MIN_POTHOLE_DEPTH)
            ]
            
            logger.debug(f"Detected {len(filtered_detections)} potholes")
            return filtered_detections
            
        except Exception as e:
            logger.error(f"Pothole detection failed: {e}")
            return []
    
    def _prepare_pothole_input(self, frame: np.ndarray) -> np.ndarray:
        """Prepare input frame for pothole detection model."""
        # Resize to model input size (typically 640x640 or similar)
        target_size = (640, 640)  # Adjust based on model requirements
        resized = cv2.resize(frame, target_size)
        
        # Normalize and convert to float32
        input_data = resized.astype(np.float32) / 255.0
        
        # Add batch dimension and transpose to NCHW if needed
        input_data = np.transpose(input_data, (2, 0, 1))  # HWC to CHW
        input_data = np.expand_dims(input_data, axis=0)  # Add batch dimension
        
        return input_data
    
    def _parse_pothole_detections(self, outputs: np.ndarray, frame_shape: Tuple[int, int], 
                                 depth_map: Optional[np.ndarray] = None) -> List[GroundObjectDetection]:
        """Parse pothole detection outputs."""
        detections = []
        
        # This is a simplified parser - adjust based on actual model output format
        # Assuming output format similar to YOLO: [x, y, w, h, confidence, class, ...]
        
        try:
            # Parse based on metadata if available
            if self.pothole_metadata is not None:
                return self._parse_with_metadata(outputs, frame_shape, depth_map)
            else:
                return self._parse_fallback(outputs, frame_shape, depth_map)
                
        except Exception as e:
            logger.error(f"Detection parsing failed: {e}")
            return []
    
    def _parse_with_metadata(self, outputs: np.ndarray, frame_shape: Tuple[int, int], 
                            depth_map: Optional[np.ndarray] = None) -> List[GroundObjectDetection]:
        """Parse using model metadata."""
        detections = []
        
        # Extract detection boxes and scores based on metadata
        output_slices = self.pothole_metadata.get('output_slices', {})
        
        if 'boxes' in output_slices and 'scores' in output_slices:
            boxes = outputs[output_slices['boxes']]
            scores = outputs[output_slices['scores']]
            
            for i, (box, score) in enumerate(zip(boxes, scores)):
                if score < MIN_DETECTION_CONFIDENCE:
                    continue
                
                # Convert normalized coordinates to meters
                x_center, y_center, width, height = box
                
                # Convert to 3D coordinates using depth map
                depth = self._estimate_depth(depth_map, x_center, y_center) if depth_map is not None else 0.1
                
                # Convert pixel coordinates to meters (assuming camera calibration)
                x_meters = depth  # Forward distance
                y_meters = (y_center - 0.5) * 2.0 * depth / 1000  # Lateral distance (approximate)
                
                detection = GroundObjectDetection(
                    x=x_meters,
                    y=y_meters,
                    depth=depth * height if depth_map is not None else 0.05,
                    width=width * depth / 1000,
                    length=height * depth / 1000,
                    confidence=float(score),
                    ground_type=GroundType.pothole
                )
                detections.append(detection)
        
        return detections
    
    def _parse_fallback(self, outputs: np.ndarray, frame_shape: Tuple[int, int], 
                       depth_map: Optional[np.ndarray] = None) -> List[GroundObjectDetection]:
        """Fallback parser for unknown output format."""
        detections = []
        
        # Simple heuristic: look for high-confidence detections
        # This assumes the output is flattened and contains [x, y, w, h, conf, class]
        
        output_size = outputs.size
        if output_size < 6:
            return detections
        
        # Try to interpret as detection array
        try:
            # Reshape to detection format (this is a guess)
            num_detections = min(100, output_size // 6)  # Max 100 detections
            detection_array = outputs[:num_detections * 6].reshape(-1, 6)
            
            for detection in detection_array:
                x_center, y_center, width, height, confidence, class_id = detection
                
                if confidence < MIN_DETECTION_CONFIDENCE:
                    continue
                
                # Filter for pothole class (assuming class 0 = pothole)
                if int(class_id) != 0:
                    continue
                
                # Convert to 3D coordinates
                depth = self._estimate_depth(depth_map, x_center, y_center) if depth_map is not None else 0.1
                
                detection_obj = GroundObjectDetection(
                    x=depth,
                    y=(y_center - 0.5) * 2.0 * depth / 1000,
                    depth=depth * height if depth_map is not None else 0.05,
                    width=width * depth / 1000,
                    length=height * depth / 1000,
                    confidence=float(confidence),
                    ground_type=GroundType.pothole
                )
                detections.append(detection_obj)
                
        except Exception as e:
            logger.error(f"Fallback parsing failed: {e}")
        
        return detections
    
    def _estimate_depth(self, depth_map: np.ndarray, x_norm: float, y_norm: float) -> float:
        """Estimate depth at normalized coordinates."""
        if depth_map is None:
            return 0.1  # Default depth
        
        h, w = depth_map.shape
        x_pixel = int(x_norm * w)
        y_pixel = int(y_norm * h)
        
        # Clamp to valid range
        x_pixel = max(0, min(w - 1, x_pixel))
        y_pixel = max(0, min(h - 1, y_pixel))
        
        # Sample depth with small neighborhood for robustness
        y_min = max(0, y_pixel - 2)
        y_max = min(h, y_pixel + 3)
        x_min = max(0, x_pixel - 2)
        x_max = min(w, x_pixel + 3)
        
        depth_region = depth_map[y_min:y_max, x_min:x_max]
        valid_depths = depth_region[depth_region > 0]  # Filter invalid depths
        
        if len(valid_depths) > 0:
            return float(np.median(valid_depths))
        else:
            return 0.1  # Default depth
    
    def _analyze_road_surface(self, frame: np.ndarray, segmentation: Optional[np.ndarray] = None) -> RoadSurfaceAnalysis:
        """Analyze road surface quality and drivability."""
        try:
            if segmentation is not None and self.pp_liteseg_runner is not None:
                return self._analyze_with_segmentation(frame, segmentation)
            else:
                return self._analyze_fallback(frame)
                
        except Exception as e:
            logger.error(f"Road surface analysis failed: {e}")
            return RoadSurfaceAnalysis(
                drivable_prob=0.8,
                condition=GroundType.smooth,
                roughness=0.0
            )
    
    def _analyze_with_segmentation(self, frame: np.ndarray, segmentation: np.ndarray) -> RoadSurfaceAnalysis:
        """Analyze using PP-LiteSeg segmentation."""
        # Count pixels by surface type
        unique, counts = np.unique(segmentation, return_counts=True)
        total_pixels = segmentation.size
        
        # Calculate surface type distribution
        ground_probs = {}
        for ground_type, count in zip(unique, counts):
            ground_probs[ground_type] = count / total_pixels
        
        # Determine dominant surface type
        if ground_probs.get(GroundType.pothole, 0) > 0.1:
            dominant_type = GroundType.pothole
            roughness = 0.8
        elif ground_probs.get(GroundType.rough, 0) > 0.3:
            dominant_type = GroundType.rough
            roughness = 0.5
        else:
            dominant_type = GroundType.smooth
            roughness = 0.1
        
        # Calculate drivable probability
        drivable_prob = 1.0 - ground_probs.get(GroundType.pothole, 0)
        
        return RoadSurfaceAnalysis(
            drivable_prob=drivable_prob,
            condition=dominant_type,
            roughness=roughness
        )
    
    def _analyze_fallback(self, frame: np.ndarray) -> RoadSurfaceAnalysis:
        """Fallback surface analysis without segmentation."""
        # Simple heuristic: analyze texture roughness
        gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
        
        # Calculate gradient magnitude as roughness indicator
        grad_x = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
        grad_y = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
        gradient_magnitude = np.sqrt(grad_x**2 + grad_y**2)
        
        # Calculate roughness as normalized gradient
        roughness = float(np.mean(gradient_magnitude) / 255.0)
        roughness = min(1.0, roughness * 2.0)  # Scale up for sensitivity
        
        # Classify surface type
        if roughness > 0.6:
            ground_type = GroundType.rough
            drivable_prob = 0.7
        elif roughness > 0.3:
            ground_type = GroundType.rough
            drivable_prob = 0.85
        else:
            ground_type = GroundType.smooth
            drivable_prob = 0.95
        
        return RoadSurfaceAnalysis(
            drivable_prob=drivable_prob,
            condition=ground_type,
            roughness=roughness
        )
    
    def _convert_to_ground_objects(self, detections: List[GroundObjectDetection], 
                                  road_surface: RoadSurfaceAnalysis) -> List[GroundObject]:
        """Convert pothole detections to ground objects."""
        objects = []
        
        for detection in detections:
            # Generate track ID
            self.track_id_counter += 1
            track_id = self.track_id_counter
            
            # Create trajectory points (simple linear prediction)
            x_points = [detection.x, detection.x + 0.1]  # 0.1m ahead
            y_points = [detection.y, detection.y]  # Same lateral position
            
            ground_obj = GroundObject(
                track_id=track_id,
                confidence=detection.confidence,
                d_rel=detection.d_rel,
                y_rel=detection.y_rel,
                v_rel=detection.v_rel,
                x_points=x_points,
                y_points=y_points,
                x_std=0.1,  # Default uncertainty
                y_std=0.1,
                ground_type=detection.ground_type,
                depth=detection.depth,
                width=detection.width,
                length=detection.length,
                camera_sources=["road"],  # Primary camera source
                measured=True,
                stationary=True  # Potholes are stationary
            )
            objects.append(ground_obj)
        
        return objects
    
    def classify_traffic_lights(self, frame: np.ndarray, static_objects: List[log.CameraObject]) -> None:
        """
        Classify traffic light states from camera objects.

        Args:
            frame: RGB camera frame
            static_objects: List of static camera objects from stereoObjects (filtered for trafficLight type)

        This method modifies static_objects in-place by adding traffic light classification results.
        """
        if self.traffic_light_classifier is None:
            return

        for obj in static_objects:
            # Only process traffic lights
            if obj.obstacleType != log.CameraObject.ObstacleType.trafficLight:
                continue

            # Extract bounding box with margin
            try:
                x1, x2 = int(obj.x[0]), int(obj.x[1])
                y1, y2 = int(obj.y[0]), int(obj.y[1])

                # Add 8px margin (matching stereod's STEREO_TL_MARGIN default)
                margin = 8
                h, w = frame.shape[:2]
                x1 = max(0, x1 - margin)
                y1 = max(0, y1 - margin)
                x2 = min(w, x2 + margin)
                y2 = min(h, y2 + margin)

                # Extract ROI
                roi_bgr = frame[y1:y2, x1:x2]
                if roi_bgr.size == 0:
                    continue

                # Resize to classifier input size (96x96 default)
                roi_resized = cv2.resize(roi_bgr, (96, 96), interpolation=cv2.INTER_LINEAR)

                # Classify traffic light state
                state_str, confidence, _ = self.traffic_light_classifier.classify(roi_resized)

                # Store results in object (groundd will convert to GroundObject)
                if not hasattr(obj, 'trafficLightState'):
                    # Add attributes dynamically if cereal schema doesn't have them yet
                    obj.trafficLightState = state_str
                    obj.trafficLightConfidence = confidence
                else:
                    obj.trafficLightState = state_str
                    obj.trafficLightConfidence = confidence

            except Exception as e:
                logger.debug(f"Traffic light classification failed for object {obj.trackId}: {e}")

    def detect_lines(self, frame: np.ndarray, depth_map: Optional[np.ndarray] = None,
                    road_mask: Optional[np.ndarray] = None):
        """
        Detect stop lines and lane lines from camera frame.

        Args:
            frame: Camera frame (H×W×3 BGR)
            depth_map: Optional depth map for 3D projection
            road_mask: Optional road segmentation mask (H×W bool) - constrain to road area

        Returns:
            Tuple of (stop_lines, all_lane_lines)
            - stop_lines: List of horizontal stop lines
            - all_lane_lines: List of ALL detected lane lines (sorted left-to-right)
        """
        if self.line_controller is None:
            return [], []

        try:
            # Run line detection (Hough + polynomial, constrained to road mask)
            result = self.line_controller.detect_lines(frame, depth_map, road_mask=road_mask)

            # Get stop lines (horizontal, 0-10°)
            stop_lines = self.line_controller.detector.filter_stop_lines(
                result.horizontal_lines,
                frame.shape[1]
            )

            # Get ALL lane lines (sorted left-to-right)
            all_lanes = self.line_controller.all_lanes

            return stop_lines, all_lanes

        except Exception as e:
            logger.error(f"Line detection failed: {e}")
            return [], []

    def process_frame(self, frame: np.ndarray, depth_map: Optional[np.ndarray] = None,
                     timestamp: Optional[int] = None,
                     calibration: Optional[log.LiveCalibrationData] = None) -> Optional[GroundObjectPayload]:
        """Process a frame for ground evaluation."""
        self.frame_id += 1

        try:
            # Run road surface segmentation if available
            segmentation = None
            if self.pp_liteseg_runner is not None:
                segmentation = self.pp_liteseg_runner.segment(frame)

            # Analyze road surface
            road_surface = self._analyze_road_surface(frame, segmentation)

            # Detect potholes
            pothole_detections = self._detect_ground_objects(frame, depth_map)

            # Convert to ground objects
            ground_objects = self._convert_to_ground_objects(pothole_detections, road_surface)

            # Log processing stats
            if self.frame_id % 100 == 0:
                logger.info(f"Frame {self.frame_id}: {len(ground_objects)} ground objects, "
                          f"ground condition: {road_surface.condition}, "
                          f"roughness: {road_surface.roughness:.2f}")

            return GroundObjectPayload(
                objects=ground_objects,
                road_surface=road_surface
            )

        except Exception as e:
            logger.error(f"Frame processing failed: {e}")
            cloudlog.exception("Surface controller frame processing error")
            return None
    
    def __del__(self):
        """Cleanup resources."""
        try:
            if hasattr(self, 'pothole_runner') and self.pothole_runner is not None:
                self.pothole_runner.release()
        except Exception:
            pass  # Best effort cleanup
