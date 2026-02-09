#!/usr/bin/env python3
"""Multi-camera object tracking and fusion.

Consumes calibrated camera detections and publishes unified `trackedObjects`
with stable IDs, bias compensation, and occlusion handling. This replaces the
previous fused.py + trackd.py combo with a single daemon responsible for
association and state maintenance.
"""

from __future__ import annotations

import json
import math
import os
import time
from collections import defaultdict
import logging
from typing import Dict, List, Tuple, Optional

import cereal.messaging as messaging
from cereal import log
from openpilot.common.params import Params
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.controls.radard import Track, KalmanParams, laplacian_pdf
from openpilot.selfdrive.stereod.calibration import StereoVisionCalibrator

EOP_TRACK_ENABLED = "EOPTrackEnabled"
EOP_TRACK_AVAILABLE = "EOPTrackAvailable"

logger = logging.getLogger(__name__)

# Association / tracking parameters
ASSOCIATION_THRESHOLD = 0.01
TRACK_TIMEOUT = 0.5  # seconds (low confidence)
TRACK_TIMEOUT_HIGH_CONF = 2.0  # seconds (high confidence stereo + mask)


def _propagate_unmatched_track(track: Track, dt: float, v_ego: float, a_ego: float) -> None:
  """
  Advance a track forward in time when no new measurement is available.
  Maintains constant lead/ego acceleration over the integration interval.
  """
  if dt <= 0.0:
    return

  lead_accel = track.aLeadK
  rel_accel = lead_accel - a_ego

  lead_velocity = (track.vRel + v_ego) + lead_accel * dt
  projected_v_rel = lead_velocity - v_ego
  projected_d_rel = track.dRel + track.vRel * dt + 0.5 * rel_accel * dt * dt

  track.vLead = lead_velocity
  track.vRel = projected_v_rel
  track.dRel = max(0.0, projected_d_rel)

def _env_float(name: str, default: float) -> float:
  try:
    return float(os.getenv(name, str(default)))
  except (TypeError, ValueError):
    return default

CAMERA_STEREO = "camera_stereo"
CAMERA_LEFT = "camera_left"
CAMERA_RIGHT = "camera_right"
RADAR_LEFT = "radar_left"
RADAR_RIGHT = "radar_right"
VISION_MODEL = "vision_model"
GROUND_SOURCE = "ground"

# Per-camera blending/bias parameters (fallback to defaults if not provided)
DEPTH_BLEND = {
  CAMERA_LEFT: _env_float("LEFT_DEPTH_BLEND", _env_float("REAR_LEFT_DEPTH_BLEND", 0.3)),
  CAMERA_RIGHT: _env_float("RIGHT_DEPTH_BLEND", _env_float("REAR_RIGHT_DEPTH_BLEND", 0.3)),
}

LATERAL_BLEND = {
  CAMERA_LEFT: _env_float("LEFT_LATERAL_BLEND", _env_float("REAR_LEFT_LATERAL_BLEND", 0.5)),
  CAMERA_RIGHT: _env_float("RIGHT_LATERAL_BLEND", _env_float("REAR_RIGHT_LATERAL_BLEND", 0.5)),
}

BIAS_ALPHA = {
  CAMERA_LEFT: _env_float("LEFT_BIAS_ALPHA", _env_float("REAR_LEFT_BIAS_ALPHA", 0.05)),
  CAMERA_RIGHT: _env_float("RIGHT_BIAS_ALPHA", _env_float("REAR_RIGHT_BIAS_ALPHA", 0.05)),
}

BIAS_SAVE_INTERVAL = _env_float("BIAS_SAVE_INTERVAL", 30.0)

BIAS_PARAM_KEYS = {
  CAMERA_LEFT: ("LeftCameraCalibrationBias", "RearLeftCameraCalibrationBias"),
  CAMERA_RIGHT: ("RightCameraCalibrationBias", "RearRightCameraCalibrationBias"),
}

CAMERA_TOPIC_MAP = {
  CAMERA_STEREO: 'stereoObjects',
  CAMERA_LEFT: 'leftObjects',
  CAMERA_RIGHT: 'rightObjects',
}

PRIORITY_ORDER = [CAMERA_STEREO, CAMERA_LEFT, CAMERA_RIGHT, RADAR_LEFT, RADAR_RIGHT, VISION_MODEL]


class TrackD:
  def __init__(self) -> None:
    self.params = Params()
    if not self._param_enabled():
      logger.info("TrackD: disabled via parameter")
      self._set_available(False)
      raise SystemExit(0)
    self.pm = messaging.PubMaster(['trackedObjects'])
    self.sm = messaging.SubMaster([
      'carState',
      'modelV2',
      'stereoObjects',
      'leftObjects',
      'rightObjects',
      'liveTracks',    # RadarData (front + side)
      'groundObjects',  # Static ground hazards from groundd
    ])

    self.kp = KalmanParams(DT_MDL)
    self.tracks: Dict[int, Track] = {}
    self.track_sources: Dict[int, set[str]] = defaultdict(set)
    self.track_active_sources: Dict[int, set[str]] = defaultdict(set)
    self.track_last_updated: Dict[int, float] = {}
    self.track_confidence: Dict[int, str] = {}  # 'low', 'medium', 'high' based on depthSource
    self.next_id = 0

    self.v_ego = 0.0
    self.a_ego = 0.0
    self.last_v_ego_frame = -1
    self.last_update_time = time.time()
    self.last_matched_ids: set[int] = set()

    self.camera_bias = {
      CAMERA_LEFT: {'d': 0.0, 'y': 0.0},
      CAMERA_RIGHT: {'d': 0.0, 'y': 0.0},
    }
    self._active_bias_keys: Dict[str, str] = {}
    self._load_camera_bias()
    self.last_bias_save = time.time()

    # Stereo vision calibration (sample collection ONLY - no computation/persistence)
    # trackd collects lead vehicle samples, stereod handles calibration
    self.vision_calibrator = StereoVisionCalibrator()
    # NOTE: Don't load from params - trackd doesn't need existing calibration for sample collection
    logger.info("Stereo calibration: trackd will collect lead vehicle samples")

    self._set_available(False)

  def _param_enabled(self) -> bool:
    try:
      return self.params.get_bool(EOP_TRACK_ENABLED)
    except Exception:
      return True

  def _set_available(self, available: bool) -> None:
    try:
      self.params.put_bool(EOP_TRACK_AVAILABLE, available)
    except Exception:
      pass

# ---------------------------------------------------------------------
# Bias management
# ---------------------------------------------------------------------
  def _load_camera_bias(self) -> None:
    for source, key_candidates in BIAS_PARAM_KEYS.items():
      for key in key_candidates:
        stored = self.params.get(key, block=False)
        if not stored:
          continue
        try:
          data = json.loads(stored.decode('utf-8'))
          self.camera_bias[source]['d'] = float(data.get('d', 0.0))
          self.camera_bias[source]['y'] = float(data.get('y', 0.0))
          self._active_bias_keys[source] = key
          break
        except Exception as e:
          logger.warning("Failed to parse %s: %s", key, e)
      if source not in self._active_bias_keys:
        self._active_bias_keys[source] = key_candidates[0]

  def _maybe_save_camera_bias(self) -> None:
    now = time.time()
    if now - self.last_bias_save < BIAS_SAVE_INTERVAL:
      return
    for source, key_candidates in BIAS_PARAM_KEYS.items():
      key = self._active_bias_keys.get(source, key_candidates[0])
      payload = json.dumps(self.camera_bias[source]).encode('utf-8')
      self.params.put(key, payload)
    self.last_bias_save = now

  # ---------------------------------------------------------------------
  # Stereo calibration sample collection
  # ---------------------------------------------------------------------
  def _collect_lead_calibration_samples(self) -> None:
    """Collect calibration samples by matching stereo vehicles with modelV2 leads."""
    model_v2 = self.sm.get('modelV2')
    stereo_msg = self.sm.get('stereoObjects')

    if not model_v2 or not hasattr(model_v2, 'leadsV3') or not model_v2.leadsV3:
      return
    if not stereo_msg or not hasattr(stereo_msg, 'objects') or not stereo_msg.objects:
      return

    # Match each modelV2 lead with closest stereo vehicle
    for model_lead in model_v2.leadsV3:
      if model_lead.prob < 0.7:  # High confidence leads only
        continue

      model_x = -model_lead.y[0] if len(model_lead.y) > 0 else 0.0  # modelV2 uses y for lateral
      model_y = model_lead.x[0] if len(model_lead.x) > 0 else 0.0   # modelV2 uses x for forward

      # Find closest stereo vehicle
      best_match = None
      best_distance = float('inf')

      for stereo_obj in stereo_msg.objects:
        # Only use mask-based detections for calibration (most accurate)
        if not hasattr(stereo_obj, 'depthSource') or \
           stereo_obj.depthSource != log.CameraObject.DepthSource.maskMedian:
          continue

        stereo_x = stereo_obj.yRel  # Device frame: y is lateral
        stereo_y = stereo_obj.dRel  # Device frame: d is forward

        # Compute match distance
        lateral_error = abs(model_x - stereo_x)
        forward_error = abs(model_y - stereo_y)
        match_distance = math.sqrt(lateral_error**2 + forward_error**2)

        if match_distance < best_distance:
          best_distance = match_distance
          best_match = stereo_obj

      # Add sample if match is good enough
      if best_match and best_distance < 5.0:  # 5m tolerance for initial matching
        stereo_x = best_match.yRel
        stereo_y = best_match.dRel

        # Compute vehicle dimensions from bounding box (if available)
        stereo_width_m = 1.8   # Default car width
        stereo_height_m = 1.5  # Default car height

        # TODO: Extract actual bbox from YOLO detections in stereod
        # For now, use defaults - will be enhanced when bbox data is available

        self.vision_calibrator.add_lead_sample(
          model_lead_x=model_x,
          model_lead_y=model_y,
          stereo_lead_x=stereo_x,
          stereo_lead_y=stereo_y,
          stereo_width_m=stereo_width_m,
          stereo_height_m=stereo_height_m,
          confidence=model_lead.prob
        )

    # NOTE: trackd ONLY collects samples, does NOT calibrate
    # stereod handles calibration computation and persistence to prevent race conditions
    # trackd's vision_calibrator is only used for sample collection (add_lead_sample)

  # ---------------------------------------------------------------------
  # Data association
  # ---------------------------------------------------------------------
  def _collect_detections(self) -> List[Tuple[str, log.CameraObject]]:
    detections: List[Tuple[str, log.CameraObject]] = []

    for source, topic in CAMERA_TOPIC_MAP.items():
      msg = self.sm.get(topic)
      if msg and hasattr(msg, 'objects') and msg.objects:
        detections.extend((source, obj) for obj in msg.objects)

    model_v2 = self.sm.get('modelV2')
    if model_v2 and hasattr(model_v2, 'leadsV3'):
      for lead in model_v2.leadsV3:
        if lead.prob > 0.5:
          vision_obj = log.CameraObject.new_message()
          vision_obj.trackId = -1
          vision_obj.dRel = lead.x[0] if len(lead.x) > 0 else 0.0
          vision_obj.yRel = -lead.y[0] if len(lead.y) > 0 else 0.0
          vision_obj.vRel = lead.v[0] if len(lead.v) > 0 else 0.0
          vision_obj.prob = lead.prob
          detections.append((VISION_MODEL, vision_obj))

    # Add ground objects (static hazards) from groundd
    ground_msg = self.sm.get('groundObjects')
    if ground_msg and hasattr(ground_msg, 'objects') and ground_msg.objects:
      for ground_obj in ground_msg.objects:
        # Convert GroundObject to CameraObject for tracking
        cam_obj = log.CameraObject.new_message()
        cam_obj.trackId = ground_obj.trackId
        cam_obj.dRel = ground_obj.dRel
        cam_obj.yRel = ground_obj.yRel
        cam_obj.vRel = 0.0  # Ground objects are stationary
        cam_obj.prob = ground_obj.prob
        cam_obj.x = list(ground_obj.x) if ground_obj.x else [ground_obj.dRel]
        cam_obj.y = list(ground_obj.y) if ground_obj.y else [ground_obj.yRel]
        cam_obj.obstacleType = log.CameraObject.ObstacleType.bump  # Generic static marker
        detections.append((GROUND_SOURCE, cam_obj))

    radar_msg = self.sm.get('liveTracks')
    if radar_msg and hasattr(radar_msg, 'points') and radar_msg.points:
      for pt in radar_msg.points:
        cam_obj = log.CameraObject.new_message()
        cam_obj.trackId = int(pt.trackId)
        cam_obj.dRel = float(pt.dRel)
        cam_obj.yRel = float(pt.yRel)
        cam_obj.vRel = float(pt.vRel)
        cam_obj.prob = 0.8 if getattr(pt, "measured", False) else 0.5
        cam_obj.measured = bool(getattr(pt, "measured", False))
        cam_obj.obstacleType = log.CameraObject.ObstacleType.unknown
        side_tag = (int(pt.trackId) >> 32) & 0xFFFFFFFF
        if side_tag == 1:
          source = RADAR_LEFT
        elif side_tag == 2:
          source = RADAR_RIGHT
        else:
          source = RADAR_LEFT if cam_obj.yRel >= 0 else RADAR_RIGHT
        detections.append((source, cam_obj))

    priority = {name: idx for idx, name in enumerate(PRIORITY_ORDER)}
    detections.sort(key=lambda c: priority.get(c[0], len(PRIORITY_ORDER)))
    return detections

  def _find_match(self, camera_obj: log.CameraObject, camera_source: str) -> Tuple[Track | None, float]:
    if not self.tracks:
      return None, 0.0

    def match_prob(track: Track) -> float:
      prob_distance = laplacian_pdf(track.dRel, camera_obj.dRel, max(abs(camera_obj.dRel) * 0.1, 1.0))
      prob_lateral = laplacian_pdf(track.yRel, camera_obj.yRel, 0.5)
      prob_velocity = laplacian_pdf(track.vRel + self.v_ego, camera_obj.vRel + self.v_ego, 2.0)
      base_prob = prob_distance * prob_lateral * prob_velocity

      # Boost probability for mask-based detections (more reliable depth)
      if camera_source == CAMERA_STEREO and hasattr(camera_obj, 'depthSource') and \
         camera_obj.depthSource == log.CameraObject.DepthSource.maskMedian:
        return base_prob * 1.5  # 50% boost for mask-based detections
      return base_prob

    best_track = max(self.tracks.values(), key=match_prob)
    probability = match_prob(best_track)
    return (best_track, probability) if probability > ASSOCIATION_THRESHOLD else (None, 0.0)

  def _update_tracks(self) -> None:
    detections = self._collect_detections()
    matched_ids = set()
    stereo_updated = set()
    measurement_log: Dict[int, Dict[str, Dict[str, float]]] = defaultdict(dict)

    current_time = time.time()
    for camera_source, camera_obj in detections:
      matched_track, _ = self._find_match(camera_obj, camera_source)
      lead_velocity = camera_obj.vRel + self.v_ego
      original_measurement = {'d': camera_obj.dRel, 'y': camera_obj.yRel}

      if matched_track:
        # Allow side camera updates if stereo data is stale or track is occluded
        if camera_source in (CAMERA_LEFT, CAMERA_RIGHT) and matched_track.identifier in stereo_updated:
          track_age = current_time - self.track_last_updated.get(matched_track.identifier, current_time)
          if track_age < 0.1:  # Stereo data is fresh, skip side camera to avoid conflicts
            continue
          # Otherwise allow side camera update - stereo may have lost object due to occlusion

        meas_d = camera_obj.dRel
        meas_y = camera_obj.yRel
        meas_v = camera_obj.vRel

        if camera_source in (CAMERA_LEFT, CAMERA_RIGHT):
          bias = self.camera_bias[camera_source]
          meas_d -= bias['d']
          meas_y -= bias['y']
          blend_z = DEPTH_BLEND.get(camera_source, 0.3)
          blend_y = LATERAL_BLEND.get(camera_source, 0.5)
          meas_d = blend_z * meas_d + (1.0 - blend_z) * matched_track.dRel
          meas_y = blend_y * meas_y + (1.0 - blend_y) * matched_track.yRel
          meas_v = blend_z * meas_v + (1.0 - blend_z) * matched_track.vRel

        matched_track.update(meas_d, meas_y, meas_v, lead_velocity, True)
        track_id = matched_track.identifier
        if track_id not in matched_ids:
          self.track_active_sources[track_id] = set()
        matched_ids.add(track_id)
        self.track_sources[track_id].add(camera_source)
        self.track_active_sources[track_id].add(camera_source)
        measurement_log[track_id][camera_source] = original_measurement
        self.track_last_updated[track_id] = current_time

        # Update confidence based on depthSource
        if camera_source == CAMERA_STEREO and hasattr(camera_obj, 'depthSource') and \
           camera_obj.depthSource == log.CameraObject.DepthSource.maskMedian:
          self.track_confidence[track_id] = 'high'
        elif camera_source == CAMERA_STEREO:
          self.track_confidence[track_id] = 'medium'
        elif track_id not in self.track_confidence:
          self.track_confidence[track_id] = 'low'

        if camera_source == CAMERA_STEREO:
          stereo_updated.add(track_id)
        elif camera_source in (CAMERA_LEFT, CAMERA_RIGHT) and CAMERA_STEREO in measurement_log[track_id]:
          stereo_meas = measurement_log[track_id][CAMERA_STEREO]
          diff_d = original_measurement['d'] - stereo_meas['d']
          diff_y = original_measurement['y'] - stereo_meas['y']
          bias = self.camera_bias[camera_source]
          alpha = BIAS_ALPHA.get(camera_source, 0.05)
          bias['d'] = (1.0 - alpha) * bias['d'] + alpha * diff_d
          bias['y'] = (1.0 - alpha) * bias['y'] + alpha * diff_y
      else:
        new_track = Track(self.next_id, lead_velocity, self.kp)
        meas_d = camera_obj.dRel
        meas_y = camera_obj.yRel
        meas_v = camera_obj.vRel
        if camera_source in (CAMERA_LEFT, CAMERA_RIGHT):
          bias = self.camera_bias[camera_source]
          meas_d -= bias['d']
          meas_y -= bias['y']
        new_track.update(meas_d, meas_y, meas_v, lead_velocity, True)
        self.tracks[self.next_id] = new_track
        matched_ids.add(self.next_id)
        self.track_sources[self.next_id].add(camera_source)
        self.track_active_sources[self.next_id] = {camera_source}
        measurement_log[self.next_id][camera_source] = original_measurement
        self.track_last_updated[self.next_id] = current_time

        # Set initial confidence based on depthSource
        if camera_source == CAMERA_STEREO and hasattr(camera_obj, 'depthSource') and \
           camera_obj.depthSource == log.CameraObject.DepthSource.maskMedian:
          self.track_confidence[self.next_id] = 'high'
        elif camera_source == CAMERA_STEREO:
          self.track_confidence[self.next_id] = 'medium'
        else:
          self.track_confidence[self.next_id] = 'low'

        self.next_id += 1

    # Save bias if needed
    self._maybe_save_camera_bias()

    # Prune stale tracks with adaptive timeout
    for track_id in list(self.tracks.keys()):
      if track_id not in matched_ids:
        # Adaptive timeout based on track confidence
        timeout = TRACK_TIMEOUT_HIGH_CONF if self.track_confidence.get(track_id) == 'high' else TRACK_TIMEOUT

        age = current_time - self.track_last_updated.get(track_id, current_time)
        if age > timeout:
          self.tracks.pop(track_id, None)
          self.track_sources.pop(track_id, None)
          self.track_active_sources.pop(track_id, None)
          self.track_last_updated.pop(track_id, None)
          self.track_confidence.pop(track_id, None)
        else:
          track = self.tracks[track_id]
          dt = max(0.0, current_time - self.last_update_time)
          _propagate_unmatched_track(track, dt, self.v_ego, self.a_ego)
          track.measured = False
          self.track_active_sources[track_id].clear()

    self.last_update_time = current_time
    self.last_matched_ids = matched_ids

  def _update_collision_monitoring(self, tracked_objects: List, current_time: float) -> None:
    """
    Monitor for collision threats and add TTC (Time To Collision) data
    This provides direct input to controlsd for emergency braking
    """
    # Emergency collision thresholds
    CRITICAL_TTC = 2.0  # seconds - immediate emergency braking
    WARNING_TTC = 4.0   # seconds - prepare for braking
    
    critical_objects = []
    warning_objects = []
    
    for obj in tracked_objects:
      if not hasattr(obj, 'dRel') or not hasattr(obj, 'vRel') or not hasattr(obj, 'yRel'):
        continue
        
      if obj.prob < 0.7:  # High confidence only for collision detection
        continue
        
      # Only consider objects ahead of us
      if obj.dRel <= 0:
        continue
        
      # Calculate Time To Collision
      relative_speed = abs(obj.vRel)
      time_to_collision = obj.dRel / max(relative_speed + 0.1, 0.1)
      
      # Categorize by threat level
      if time_to_collision < CRITICAL_TTC and abs(obj.yRel) < 2.0:  # In our path
        critical_objects.append({
          'track_id': obj.trackId,
          'dRel': obj.dRel,
          'yRel': obj.yRel,
          'vRel': obj.vRel,
          'ttc': time_to_collision,
          'confidence': obj.prob
        })
      elif time_to_collision < WARNING_TTC and abs(obj.yRel) < 3.0:  # Near our path
        warning_objects.append({
          'track_id': obj.trackId,
          'dRel': obj.dRel,
          'yRel': obj.yRel,
          'vRel': obj.vRel,
          'ttc': time_to_collision,
          'confidence': obj.prob
        })
    
    # Add collision data to message metadata (if cereal schema supports it)
    # For now, we'll enhance the existing objects with TTC data
    for obj in tracked_objects:
      if hasattr(obj, 'dRel') and hasattr(obj, 'vRel'):
        relative_speed = abs(obj.vRel)
        time_to_collision = obj.dRel / max(relative_speed + 0.1, 0.1) if obj.dRel > 0 else float('inf')
        
        # Add TTC as custom field (extend cereal schema later if needed)
        # For now, store in existing fields or use metadata
        if hasattr(obj, 'aStd'):
          # Use aStd field to store TTC temporarily
          obj.aStd = [time_to_collision] if not math.isnan(time_to_collision) else [float('inf')]
    
    # Log critical situations for debugging
    if critical_objects:
      most_critical = min(critical_objects, key=lambda x: x['ttc'])
      if most_critical['ttc'] < 1.0:  # Very critical
        logger.error("CRITICAL: TTC %.1fs with object %s at %.1fm",
                     most_critical['ttc'], most_critical['track_id'], most_critical['dRel'])
    
    # Store for potential future use in control messages
    self.last_collision_data = {
      'critical_objects': critical_objects,
      'warning_objects': warning_objects,
      'timestamp': current_time
    }

  # ---------------------------------------------------------------------
  # Main loop
  # ---------------------------------------------------------------------
  def update(self) -> None:
    self.sm.update(0)

    if self.sm.recv_frame['carState'] != self.last_v_ego_frame:
      car_state = self.sm['carState']
      self.v_ego = car_state.vEgo
      self.a_ego = getattr(car_state, 'aEgo', self.a_ego)
      self.last_v_ego_frame = self.sm.recv_frame['carState']

    self._update_tracks()

    # Collect stereo calibration samples from lead vehicles
    if self.sm.updated['modelV2'] and self.sm.updated['stereoObjects']:
      self._collect_lead_calibration_samples()

    msg = messaging.new_message('trackedObjects')
    msg.trackedObjects.mdMonoTime = self.sm.logMonoTime.get('carState', 0)
    msg.trackedObjects.carStateMonoTime = self.sm.logMonoTime.get('carState', 0)

    tracked_list: List[log.TrackedObjects.TrackedObject] = []
    current_time = self.last_update_time
    for track_id, track in self.tracks.items():
      obj = log.TrackedObjects.TrackedObject.new_message()
      obj.trackId = track_id

      age = current_time - self.track_last_updated.get(track_id, current_time)
      base_prob = 0.9 if track.cnt > 5 else 0.6
      if track_id in self.last_matched_ids:
        prob = base_prob
        measured_flag = True
        occluded_flag = False
      else:
        # Use adaptive timeout for decay calculation
        timeout = TRACK_TIMEOUT_HIGH_CONF if self.track_confidence.get(track_id) == 'high' else TRACK_TIMEOUT
        decay = max(0.0, 1.0 - age / timeout)
        prob = max(0.1, base_prob * decay)
        measured_flag = False
        occluded_flag = True  # Track not detected this frame but kept alive via prediction
      track.measured = measured_flag

      obj.prob = float(min(1.0, prob))
      obj.dRel = float(track.dRel)
      obj.yRel = float(track.yRel)
      obj.vRel = float(track.vRel)
      obj.aRel = float(track.aLeadK)
      obj.measured = measured_flag
      obj.occluded = occluded_flag

      # Ground objects are always stationary (no motion)
      is_ground_object = 'ground' in self.track_sources.get(track_id, [])
      obj.stationary = is_ground_object or abs(track.vRel) < 1.0
      obj.oncoming = not is_ground_object and track.vRel < -5.0
      obj.cameraSources = list(self.track_sources.get(track_id, []))
      
      # NEW: Add collision monitoring data for direct controlsd consumption
      if track.dRel > 0:  # Object ahead
        relative_speed = abs(track.vRel)
        time_to_collision = track.dRel / max(relative_speed + 0.1, 0.1)
        obj.timeToCollision = time_to_collision
        
        # Threat level: 0=none, 1=warning, 2=critical
        if time_to_collision < 2.0 and abs(track.yRel) < 2.0:  # Critical
          obj.collisionThreatLevel = 2
        elif time_to_collision < 4.0 and abs(track.yRel) < 3.0:  # Warning
          obj.collisionThreatLevel = 1
        else:
          obj.collisionThreatLevel = 0
      else:
        obj.timeToCollision = 999.0  # No threat
        obj.collisionThreatLevel = 0

      obj.t = [0.0]
      obj.x = [float(track.dRel)]
      obj.y = [float(track.yRel)]
      obj.v = [float(track.vRel)]
      obj.a = [float(track.aLeadK)]
      obj.xStd = [0.0]
      obj.yStd = [0.0]
      obj.vStd = [0.0]
      obj.aStd = [0.0]

      tracked_list.append(obj)

    # Add TTC monitoring and emergency collision data
    self._update_collision_monitoring(tracked_list, current_time)

    msg.trackedObjects.objects = tracked_list
    self.pm.send('trackedObjects', msg)

  def run(self) -> None:
    self._set_available(True)
    try:
      while True:
        self.update()
    except KeyboardInterrupt:
      logger.info("TrackD: interrupted by user")
    finally:
      self._set_available(False)


def main() -> None:
  # ASIL-B multi-object tracking - needs big cores for fusion algorithms
  from openpilot.common.realtime import config_realtime_process, BIG_CORES, Priority
  config_realtime_process([BIG_CORES[0]], Priority.CTRL_LOW)  # Core 4 (shared with voxeld)

  TrackD().run()


if __name__ == "__main__":
  main()
