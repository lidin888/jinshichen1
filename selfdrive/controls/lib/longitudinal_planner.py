#!/usr/bin/env python3
import math
import numpy as np
from typing import Optional

import cereal.messaging as messaging
from opendbc.car.interfaces import ACCEL_MIN, ACCEL_MAX
from openpilot.common.constants import CV
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.selfdrive.controls.lib.longcontrol import LongCtrlState
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import LongitudinalMpc
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import T_IDXS as T_IDXS_MPC
from openpilot.selfdrive.controls.lib.drive_helpers import CONTROL_N, get_accel_from_plan
from openpilot.selfdrive.car.cruise import V_CRUISE_MAX, V_CRUISE_UNSET
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.controls.lib.eop_tsc_controller import EopTscController
from openpilot.selfdrive.controls.lib.eop_tlsc_controller import EopTlscController

LON_MPC_STEP = 0.2  # first step is 0.2s
A_CRUISE_MAX_VALS = [1.6, 1.2, 0.8, 0.6]
A_CRUISE_MAX_BP = [0., 10.0, 25., 40.]
CONTROL_N_T_IDX = ModelConstants.T_IDXS[:CONTROL_N]
ALLOW_THROTTLE_THRESHOLD = 0.4
MIN_ALLOW_THROTTLE_SPEED = 2.5

# Lookup table for turns
_A_TOTAL_MAX_V = [1.7, 3.2]
_A_TOTAL_MAX_BP = [20., 40.]

def get_max_accel(v_ego):
  return np.interp(v_ego, A_CRUISE_MAX_BP, A_CRUISE_MAX_VALS)

def get_coast_accel(pitch):
  return np.sin(pitch) * -5.65 - 0.3  # fitted from data using xx/projects/allow_throttle/compute_coast_accel.py


def limit_accel_in_turns(v_ego, angle_steers, a_target, CP):
  """
  This function returns a limited long acceleration allowed, depending on the existing lateral acceleration
  this should avoid accelerating when losing the target in turns
  """
  # FIXME: This function to calculate lateral accel is incorrect and should use the VehicleModel
  # The lookup table for turns should also be updated if we do this
  a_total_max = np.interp(v_ego, _A_TOTAL_MAX_BP, _A_TOTAL_MAX_V)
  a_y = v_ego ** 2 * angle_steers * CV.DEG_TO_RAD / (CP.steerRatio * CP.wheelbase)
  a_x_allowed = math.sqrt(max(a_total_max ** 2 - a_y ** 2, 0.))

  return [a_target[0], min(a_target[1], a_x_allowed)]


class LongitudinalPlanner:
  def __init__(self, CP, init_v=0.0, init_a=0.0, dt=DT_MDL):
    self.CP = CP
    self.mpc = LongitudinalMpc(dt=dt)
    # TODO remove mpc modes when TR released
    self.mpc.mode = 'acc'
    self.fcw = False
    self.dt = dt
    self.allow_throttle = True

    self.a_desired = init_a
    self.v_desired_filter = FirstOrderFilter(init_v, 2.0, self.dt)
    self.prev_accel_clip = [ACCEL_MIN, ACCEL_MAX]
    self.output_a_target = 0.0
    self.output_should_stop = False

    self.v_desired_trajectory = np.zeros(CONTROL_N)
    self.a_desired_trajectory = np.zeros(CONTROL_N)
    self.j_desired_trajectory = np.zeros(CONTROL_N)
    self.solverExecutionTime = 0.0

    # EnhancedOpenPilot: Unified Turn Speed Controller (map + vision + self-calibration)
    self.tsc = EopTscController()

    # EnhancedOpenPilot: Traffic Light Speed Controller (red/yellow light braking)
    self.tlsc = EopTlscController()


  @staticmethod
  def parse_model(model_msg):
    if (len(model_msg.position.x) == ModelConstants.IDX_N and
      len(model_msg.velocity.x) == ModelConstants.IDX_N and
      len(model_msg.acceleration.x) == ModelConstants.IDX_N):
      x = np.interp(T_IDXS_MPC, ModelConstants.T_IDXS, model_msg.position.x)
      v = np.interp(T_IDXS_MPC, ModelConstants.T_IDXS, model_msg.velocity.x)
      a = np.interp(T_IDXS_MPC, ModelConstants.T_IDXS, model_msg.acceleration.x)
      j = np.zeros(len(T_IDXS_MPC))
    else:
      x = np.zeros(len(T_IDXS_MPC))
      v = np.zeros(len(T_IDXS_MPC))
      a = np.zeros(len(T_IDXS_MPC))
      j = np.zeros(len(T_IDXS_MPC))
    if len(model_msg.meta.disengagePredictions.gasPressProbs) > 1:
      throttle_prob = model_msg.meta.disengagePredictions.gasPressProbs[1]
    else:
      throttle_prob = 1.0
    return x, v, a, j, throttle_prob

  def update(self, sm):
    v_ego = sm['carState'].vEgo

    # --- Parse model outputs used for longitudinal planning ---
    x, v, a, j, throttle_prob = self.parse_model(sm['modelV2'])
    # Don't clip at low speeds since throttle_prob doesn't account for creep
    self.allow_throttle = throttle_prob > ALLOW_THROTTLE_THRESHOLD or v_ego <= MIN_ALLOW_THROTTLE_SPEED

    # Determine MPC mode
    if sm['selfdriveState'].experimentalMode:
      mode = 'blended'
    else:
      mode = 'acc'

    if len(sm['carControl'].orientationNED) == 3:
      accel_coast = get_coast_accel(sm['carControl'].orientationNED[1])
    else:
      accel_coast = ACCEL_MAX

    v_ego = sm['carState'].vEgo
    v_cruise_kph = min(sm['carState'].vCruise, V_CRUISE_MAX)
    v_cruise = v_cruise_kph * CV.KPH_TO_MS
    v_cruise_initialized = sm['carState'].vCruise != V_CRUISE_UNSET

    long_control_off = sm['controlsState'].longControlState == LongCtrlState.off
    long_enabled = not long_control_off
    long_override = bool(getattr(sm['carState'], 'gasPressed', False) or getattr(sm['carState'], 'brakePressed', False))
    force_slow_decel = sm['controlsState'].forceDecel

    # Reset current state when not engaged, or user is controlling the speed
    reset_state = long_control_off if self.CP.openpilotLongitudinalControl else not sm['selfdriveState'].enabled
    # PCM cruise speed may be updated a few cycles later, check if initialized
    reset_state = reset_state or not v_cruise_initialized

    # No change cost when user is controlling the speed, or when standstill
    prev_accel_constraint = not (reset_state or sm['carState'].standstill)

    if mode == 'acc':
      accel_clip = [ACCEL_MIN, get_max_accel(v_ego)]
      steer_angle_without_offset = sm['carState'].steeringAngleDeg - sm['liveParameters'].angleOffsetDeg
      accel_clip = limit_accel_in_turns(v_ego, steer_angle_without_offset, accel_clip, self.CP)
    else:
      accel_clip = [ACCEL_MIN, ACCEL_MAX]

    if reset_state:
      self.v_desired_filter.x = v_ego
      # Clip aEgo to cruise limits to prevent large accelerations when becoming active
      self.a_desired = np.clip(sm['carState'].aEgo, accel_clip[0], accel_clip[1])

    # Prevent divergence, smooth in current v_ego
    self.v_desired_filter.x = max(0.0, self.v_desired_filter.update(v_ego))

    if not self.allow_throttle:
      clipped_accel_coast = max(accel_coast, accel_clip[0])
      clipped_accel_coast_interp = np.interp(v_ego, [MIN_ALLOW_THROTTLE_SPEED, MIN_ALLOW_THROTTLE_SPEED*2], [accel_clip[1], clipped_accel_coast])
      accel_clip[1] = min(accel_clip[1], clipped_accel_coast_interp)

    if force_slow_decel:
      v_cruise = 0.0

    # Apply speed reduction for tracked/predicted objects
    v_cruise_adjusted = self._apply_enhanced_speed_adjustment(v_cruise, sm)

    personality = sm['selfdriveState'].personality
    self.mpc.set_weights(prev_accel_constraint, personality=personality)
    self.mpc.set_cur_state(self.v_desired_filter.x, self.a_desired)
    self.mpc.update(sm['radarState'], v_cruise_adjusted, x, v, a, j, personality=personality)

    self.v_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, self.mpc.v_solution)
    self.a_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, self.mpc.a_solution)
    self.j_desired_trajectory = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC[:-1], self.mpc.j_solution)

    # TODO counter is only needed because radar is glitchy, remove once radar is gone
    self.fcw = self.mpc.crash_cnt > 2 and not sm['carState'].standstill
    if self.fcw:
      cloudlog.info("FCW triggered")

    # Interpolate 0.05 seconds and save as starting point for next iteration
    a_prev = self.a_desired
    self.a_desired = float(np.interp(self.dt, CONTROL_N_T_IDX, self.a_desired_trajectory))
    self.v_desired_filter.x = self.v_desired_filter.x + self.dt * (self.a_desired + a_prev) / 2.0

    action_t =  self.CP.longitudinalActuatorDelay + DT_MDL
    output_a_target_mpc, output_should_stop_mpc = get_accel_from_plan(self.v_desired_trajectory, self.a_desired_trajectory, CONTROL_N_T_IDX,
                                                                        action_t=action_t, vEgoStopping=self.CP.vEgoStopping)
    output_a_target_e2e = sm['modelV2'].action.desiredAcceleration
    output_should_stop_e2e = sm['modelV2'].action.shouldStop

    if mode == 'acc':
      output_a_target = output_a_target_mpc
      self.output_should_stop = output_should_stop_mpc
    else:
      output_a_target = min(output_a_target_mpc, output_a_target_e2e)
      self.output_should_stop = output_should_stop_e2e or output_should_stop_mpc

    for idx in range(2):
      accel_clip[idx] = np.clip(accel_clip[idx], self.prev_accel_clip[idx] - 0.05, self.prev_accel_clip[idx] + 0.05)
    self.output_a_target = np.clip(output_a_target, accel_clip[0], accel_clip[1])
    self.prev_accel_clip = accel_clip

  def _apply_enhanced_speed_adjustment(self, v_cruise: float, sm) -> float:
    v_cruise_adjusted = v_cruise

    # Apply enhanced trajectory speed adjustment (if available)
    if sm.updated.get('enhancedTrajectory', False):
      enhanced = sm.get('enhancedTrajectory', None)
      if enhanced is not None and hasattr(enhanced, 'speedAdjustment') and enhanced.speedAdjustment:
        speed_reduction = enhanced.speedAdjustment[0]
        if speed_reduction < 0:
          v_cruise_adjusted = max(v_cruise_adjusted + float(speed_reduction), 0.0)

    # EnhancedOpenPilot: Apply TSC (Turn Speed Controller) curve speed limiting
    # Unified controller combining:
    # - Vision-based curve detection (modelV2)
    # - Map-based curve detection (GPS + OSM, optional)
    # - Self-calibrating lateral acceleration (learns from driving)
    # Uses intelligent fusion to provide safest limit from all sources
    try:
      import time
      t_since_boot = time.monotonic()

      # Get GPS location if available
      gps_location = None
      if 'gpsLocationExternal' in sm and sm['gpsLocationExternal'].flags:
        gps_ext = sm['gpsLocationExternal']
        gps_location = {
          'latitude': gps_ext.latitude,
          'longitude': gps_ext.longitude,
        }

      # TSC intelligently fuses map + vision + calibration
      tsc_speed_limit = self.tsc.update(
        sm['carState'].vEgo,
        sm['carState'].aEgo,
        v_cruise,
        long_enabled,
        long_override,
        t_since_boot,
        sm['modelV2'],
        gps_location,
      )

      if tsc_speed_limit is not None:
        # Apply the more restrictive limit
        v_cruise_adjusted = min(v_cruise_adjusted, tsc_speed_limit)
    except Exception as e:
      # Safety: never crash on TSC error, just log and continue
      cloudlog.warning(f"TSC error: {e}")

    # EnhancedOpenPilot: Traffic Light Speed Controller (TLSC) - red/yellow light braking
    # SAFETY: Only engages when NO lead vehicle present (avoids rear-ending)
    try:
      tlsc_speed_limit = self.tlsc.update(
        sm['carState'].vEgo,
        sm['carState'].aEgo,
        v_cruise,
        sm['radarState'].leadOne.status if 'radarState' in sm else False,  # has_lead
        sm['groundObjects'] if 'groundObjects' in sm else None,
        t_since_boot,
      )

      if tlsc_speed_limit is not None:
        # Apply the more restrictive limit
        v_cruise_adjusted = min(v_cruise_adjusted, tlsc_speed_limit)
    except Exception as e:
      # Safety: never crash on TLSC error, just log and continue
      cloudlog.warning(f"TLSC error: {e}")

    # EnhancedOpenPilot: Apply object-based speed adjustment using trackedObjects
    # Follows dragonpilot pattern: enhances existing control with vision data
    # Uses TTC and collision threat data from trackd for speed reduction
    try:
      tracked_objects_speed_limit = self._apply_object_based_speed_adjustment(sm)
      if tracked_objects_speed_limit is not None:
        # Apply the most restrictive limit across all controllers
        v_cruise_adjusted = min(v_cruise_adjusted, tracked_objects_speed_limit)
    except Exception as e:
      # Safety: never crash on object tracking error, just log and continue
      cloudlog.warning(f"Object tracking error: {e}")

    return v_cruise_adjusted

  def _apply_object_based_speed_adjustment(self, sm) -> Optional[float]:
    """
    Apply speed reduction based on trackedObjects collision threats.
    
    Follows dragonpilot pattern: uses vision data to influence control
    without creating parallel control paths. Only reduces speed when
    trackedObjects indicates collision threats ahead.
    
    Args:
      sm: State manager with access to trackedObjects
      
    Returns:
      Safe speed limit (m/s) or None if no adjustment needed
    """
    # Check if trackedObjects is available and updated
    if not sm.updated['trackedObjects']:
      return None
      
    tracked_objects = sm['trackedObjects']
    if not hasattr(tracked_objects, 'objects'):
      return None
    
    # Filter for objects ahead in our path with collision threats
    critical_objects = []
    current_speed = sm['carState'].vEgo
    
    for obj in tracked_objects.objects:
      # Only consider objects ahead and in our lane
      if (hasattr(obj, 'dRel') and obj.dRel > 0 and obj.dRel < 100.0 and  # Within 100m ahead
          hasattr(obj, 'yRel') and abs(obj.yRel) < 2.5 and  # In our lane
          hasattr(obj, 'collisionThreatLevel') and obj.collisionThreatLevel >= 1):  # Warning or critical
        
        critical_objects.append(obj)
    
    if not critical_objects:
      return None
    
    # Find the most critical threat (lowest TTC)
    most_critical = min(critical_objects, key=lambda x: getattr(x, 'timeToCollision', 999.0))
    
    threat_level = most_critical.collisionThreatLevel
    ttc = getattr(most_critical, 'timeToCollision', 999.0)
    d_rel = most_critical.dRel
    
    # Calculate speed reduction based on threat level and TTC
    # Using physics-based approach similar to VTSC/MTSC
    # Only apply reduction if calculated speed is lower than current speed
    if threat_level == 2:  # Critical threat
      if ttc < 2.0:  # Very close, need immediate reduction
        # Hard braking scenario - return very low speed
        reduced_speed = max(current_speed * 0.3, 2.0)  # Reduce to 30% speed or 2 m/s minimum
      elif ttc < 4.0:
        # Moderate threat - gradual reduction
        reduced_speed = max(current_speed * 0.6, 5.0)  # Reduce to 60% speed or 5 m/s minimum
      else:
        # Distant critical threat
        reduced_speed = max(current_speed * 0.8, 8.0)  # Reduce to 80% speed or 8 m/s minimum
        
    elif threat_level == 1:  # Warning threat
      if ttc < 3.0:
        # Close warning threat
        reduced_speed = max(current_speed * 0.7, 6.0)  # Reduce to 70% speed or 6 m/s minimum
      elif ttc < 6.0:
        # Moderate warning threat
        reduced_speed = max(current_speed * 0.85, 8.0)  # Reduce to 85% speed or 8 m/s minimum
      else:
        # Distant warning threat
        reduced_speed = max(current_speed * 0.9, 10.0)  # Reduce to 90% speed or 10 m/s minimum
    
    # Only return speed limit if it's actually lower than current speed
    if reduced_speed < current_speed:
      return reduced_speed
    else:
      return None
    
    return None

  def publish(self, sm, pm):
    plan_send = messaging.new_message('longitudinalPlan')

    plan_send.valid = sm.all_checks(service_list=['carState', 'controlsState', 'selfdriveState', 'radarState', 'trackedObjects'])

    longitudinalPlan = plan_send.longitudinalPlan
    longitudinalPlan.modelMonoTime = sm.logMonoTime['modelV2']
    longitudinalPlan.processingDelay = (plan_send.logMonoTime / 1e9) - sm.logMonoTime['modelV2']
    longitudinalPlan.solverExecutionTime = self.mpc.solve_time

    longitudinalPlan.speeds = self.v_desired_trajectory.tolist()
    longitudinalPlan.accels = self.a_desired_trajectory.tolist()
    longitudinalPlan.jerks = self.j_desired_trajectory.tolist()

    longitudinalPlan.hasLead = sm['radarState'].leadOne.status
    longitudinalPlan.longitudinalPlanSource = self.mpc.source
    longitudinalPlan.fcw = self.fcw

    longitudinalPlan.aTarget = float(self.output_a_target)
    longitudinalPlan.shouldStop = bool(self.output_should_stop)
    longitudinalPlan.allowBrake = True
    longitudinalPlan.allowThrottle = bool(self.allow_throttle)

    pm.send('longitudinalPlan', plan_send)
