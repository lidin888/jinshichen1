#!/usr/bin/env python3
import math
import time
from dataclasses import dataclass
from numbers import Number
from typing import Optional

from cereal import car, log
import cereal.messaging as messaging
from openpilot.common.constants import CV
from openpilot.common.params import Params
from openpilot.common.realtime import config_realtime_process, Priority, Ratekeeper, BIG_CORES
from openpilot.common.swaglog import cloudlog

from opendbc.car.car_helpers import interfaces
from opendbc.car.vehicle_model import VehicleModel
from openpilot.selfdrive.controls.lib.drive_helpers import clip_curvature
from openpilot.selfdrive.controls.lib.latcontrol import LatControl
from openpilot.selfdrive.controls.lib.latcontrol_pid import LatControlPID
from openpilot.selfdrive.controls.lib.latcontrol_angle import LatControlAngle, STEER_ANGLE_SATURATION_THRESHOLD
from openpilot.selfdrive.controls.lib.latcontrol_torque import LatControlTorque
from openpilot.selfdrive.controls.lib.longcontrol import LongControl
from openpilot.selfdrive.controls.lib.eop_lqr_adjuster import EopLqrAdjuster
from openpilot.selfdrive.controls.lib.eop_alcc_controller import AlccStatus, EopAlccController
from openpilot.selfdrive.controls.lib.eop_dlp_controller import DlpStatus, EopDlpController
from openpilot.selfdrive.controls.lib.eop_lca_controller import LcaStatus, EopLcaController
from openpilot.selfdrive.controls.lib.eop_tja_controller import EopTjaController
from openpilot.selfdrive.locationd.helpers import PoseCalibrator, Pose

State = log.SelfdriveState.OpenpilotState
LaneChangeState = log.LaneChangeState
LaneChangeDirection = log.LaneChangeDirection

ACTUATOR_FIELDS = tuple(car.CarControl.Actuators.schema.fields.keys())
LongCtrlState = car.CarControl.Actuators.LongControlState


@dataclass
class RemoteCommand:
  accel: float
  long_state: car.CarControl.Actuators.LongControlState
  torque: float
  steering_angle_deg: float
  curvature: float


class RemoteDriveOverride:
  """Map remoteDriveStick axis inputs to actuators, mirroring local driver overrides."""
  AXIS_DEADZONE = 0.05
  ACTIVE_TIMEOUT_S = 0.3
  PARAM_REFRESH_S = 0.5
  ACCEL_SCALE = 4.0
  MAX_LAT_ACCEL = 3.0

  def __init__(self, params: Params, CP: car.CarParams):
    self.params = params
    self.CP = CP
    self.enabled = False
    self.emergency_latched = False
    self.last_param_refresh = 0.0
    self.axes: list[float] = [0.0, 0.0]
    self.buttons: list[bool] = []
    self.last_buttons: list[bool] = []
    self.last_msg_time = 0.0
    self.active = False
    self.logger = cloudlog
    self.last_log_time = 0.0
    self.last_log_time = 0.0

  def _refresh_param(self, now: float):
    if now - self.last_param_refresh >= self.PARAM_REFRESH_S:
      new_state = self.params.get_bool("RemoteDriveEnabled")
      if new_state != self.enabled:
        self.logger.info("RemoteDriveEnabled set to %s", new_state)
        if not new_state and self.active:
          self.logger.info("Remote control disabled via parameter")
        if new_state and self.emergency_latched:
          self.logger.info("Remote control re-armed after emergency stop")
          self.emergency_latched = False
        self.enabled = new_state
      self.last_param_refresh = now

  @staticmethod
  def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))

  def emergency_stop(self, reason: str) -> None:
    if self.emergency_latched:
      return
    self.logger.error("Remote emergency stop triggered: %s", reason)
    try:
      self.params.put_bool("RemoteDriveEnabled", False)
    except Exception:
      self.logger.exception("Failed to clear RemoteDriveEnabled during emergency stop")
    self.emergency_latched = True
    self.enabled = False
    self.active = False
    self.axes = [0.0, 0.0]
    self.buttons = []
    self.last_buttons = []

  def update(self, sm: messaging.SubMaster, CS: car.CarState, lp: log.LiveParametersData, VM: VehicleModel) -> tuple[bool, Optional[RemoteCommand]]:
    now = time.monotonic()
    self._refresh_param(now)

    if self.emergency_latched:
      return False, None

    if self.enabled and sm.updated['remoteDriveStick']:
      msg = sm['remoteDriveStick']
      raw_axes = list(msg.axes)
      while len(raw_axes) < 2:
        raw_axes.append(0.0)
      self.axes = [self._clip(float(a), -1.0, 1.0) for a in raw_axes[:2]]
      self.buttons = [bool(b) for b in msg.buttons]
      self.last_msg_time = now
      button_active = any(self.buttons)
      last_button_active = any(self.last_buttons)
      if button_active and not last_button_active:
        self.emergency_stop("button_press")
      self.last_buttons = list(self.buttons)

    recently_active = (now - self.last_msg_time) < self.ACTIVE_TIMEOUT_S
    input_active = any(abs(axis) > self.AXIS_DEADZONE for axis in self.axes) or any(self.buttons)
    remote_active = self.enabled and recently_active and input_active

    if remote_active:
      accel_axis = self.axes[0]
      lat_axis = self.axes[1]
      accel = self.ACCEL_SCALE * accel_axis
      long_state = LongCtrlState.pid if CS.vEgo > self.CP.vEgoStopping else LongCtrlState.stopping

      max_curvature = self.MAX_LAT_ACCEL / max(CS.vEgo ** 2, 5.0)
      max_angle = math.degrees(VM.get_steer_from_curvature(max_curvature, CS.vEgo, lp.roll))

      torque = lat_axis
      steering_angle_deg = torque * max_angle
      curvature = -torque * max_curvature

      if not self.active:
        self.logger.info("Remote control engaged: axes=%s buttons=%s", self.axes, self.buttons)
      elif now - self.last_log_time >= 1.0:
        self.logger.info("Remote control command accel=%.3f steer=%.3f", accel_axis, lat_axis)
        self.last_log_time = now
      self.active = True
      return True, RemoteCommand(accel=accel,
                                 long_state=long_state,
                                 torque=torque,
                                 steering_angle_deg=steering_angle_deg,
                                 curvature=curvature)

    if self.active and self.enabled and not recently_active:
      self.logger.info("Remote control timed out, returning to autonomous control")
    self.active = False
    return False, None


class Controls:
  def __init__(self) -> None:
    self.params = Params()
    cloudlog.info("controlsd is waiting for CarParams")
    self.CP = messaging.log_from_bytes(self.params.get("CarParams", block=True), car.CarParams)
    cloudlog.info("controlsd got CarParams")

    self.CI = interfaces[self.CP.carFingerprint](self.CP)

    self.sm = messaging.SubMaster(['liveParameters', 'liveTorqueParameters', 'modelV2', 'selfdriveState',
                                   'enhancedTrajectory', 'driverStateV2', 'trackedObjects',
                                   'liveCalibration', 'livePose', 'longitudinalPlan', 'carState', 'carOutput',
                                   'onroadEvents', 'driverAssistance', 'remoteDriveStick', 'voiceCommand'], poll='selfdriveState')
    self.pm = messaging.PubMaster(['carControl', 'controlsState', 'eopControlsState'])

    self.steer_limited_by_controls = False
    self.curvature = 0.0
    self.desired_curvature = 0.0

    # Enhanced trajectory integration state
    self.curvature_adj_filtered = 0.0
    self.enhanced_trajectory_timeout = 0
    self.MAX_ENHANCED_TIMEOUT = 5  # frames (~100ms at 50Hz)

    self.pose_calibrator = PoseCalibrator()
    self.calibrated_pose: Pose | None = None

    self.LoC = LongControl(self.CP)
    self.VM = VehicleModel(self.CP)
    self.LaC: LatControl
    if self.CP.steerControlType == car.CarParams.SteerControlType.angle:
      self.LaC = LatControlAngle(self.CP, self.CI)
    elif self.CP.lateralTuning.which() == 'pid':
      self.LaC = LatControlPID(self.CP, self.CI)
    elif self.CP.lateralTuning.which() == 'torque':
      self.LaC = LatControlTorque(self.CP, self.CI)

    # EP LQR Adjuster - lateral control enhancement
    self.LQR_adj = EopLqrAdjuster(self.CP)

    self.alcc = EopAlccController(self.CP, self.params)
    self.alcc_status = AlccStatus(lat_active=False, assist_active=False, paused=False, available=False)
    self.lca = EopLcaController(self.CP, self.params)
    self.lca_status = LcaStatus()
    self.dlp = EopDlpController(self.params)
    self.dlp_status = DlpStatus(mode=self.dlp.mode, desired_laneless=self.params.get_bool("ExperimentalMode"),
                                active_laneless=self.params.get_bool("ExperimentalMode"), reason="init")
    self.remote_override = RemoteDriveOverride(self.params, self.CP)
    self.tja = EopTjaController(self.CP, self.params)
    self.tja_status = self.tja.status

  def update(self):
    self.sm.update(15)
    if self.sm.updated["liveCalibration"]:
      self.pose_calibrator.feed_live_calib(self.sm['liveCalibration'])
    if self.sm.updated["livePose"]:
      device_pose = Pose.from_live_pose(self.sm['livePose'])
      self.calibrated_pose = self.pose_calibrator.build_calibrated_pose(device_pose)

  def state_control(self):
    CS = self.sm['carState']

    # Update VehicleModel
    lp = self.sm['liveParameters']
    x = max(lp.stiffnessFactor, 0.1)
    sr = max(lp.steerRatio, 0.1)
    self.VM.update_params(x, sr)

    steer_angle_without_offset = math.radians(CS.steeringAngleDeg - lp.angleOffsetDeg)
    self.curvature = -self.VM.calc_curvature(steer_angle_without_offset, CS.vEgo, lp.roll)

    # Update Torque Params
    if self.CP.lateralTuning.which() == 'torque':
      torque_params = self.sm['liveTorqueParameters']
      if self.sm.all_checks(['liveTorqueParameters']) and torque_params.useParams:
        self.LaC.update_live_torque_params(torque_params.latAccelFactorFiltered, torque_params.latAccelOffsetFiltered,
                                           torque_params.frictionCoefficientFiltered)

    long_plan = self.sm['longitudinalPlan']
    model_v2 = self.sm['modelV2']
    sd_state = self.sm['selfdriveState']

    CC = car.CarControl.new_message()
    CC.enabled = sd_state.enabled

    # Check which actuators can be enabled
    standstill = abs(CS.vEgo) <= max(self.CP.minSteerSpeed, 0.3) or CS.standstill
    lat_allowed = not CS.steerFaultTemporary and not CS.steerFaultPermanent and \
                  (not standstill or self.CP.steerAtStandstill)
    self.alcc_status = self.alcc.update(sd_state, CS, lat_allowed, standstill)
    lat_active = self.alcc_status.lat_active
    
    # Update Lane Change Assist controller - now just provides enhanced input to modeld
    voice_lca_dir = None
    if self.sm.updated['voiceCommand']:
      vc = self.sm['voiceCommand']
      if vc.intent == "voice_ok":
        # Direction determined by active blinker when confirmation arrives
        if self.sm['carState'].leftBlinker and not self.sm['carState'].rightBlinker:
          voice_lca_dir = LaneChangeDirection.left
        elif self.sm['carState'].rightBlinker and not self.sm['carState'].leftBlinker:
          voice_lca_dir = LaneChangeDirection.right

    self.lca_torque_dummy, self.lca_status, self.lca_enhanced_input = self.lca.update(self.sm, CS, lat_active, model_v2.meta.laneChangeProb, voice_lca_dir)
    
    # Feed enhanced input to modeld (modeld will use this for better lane change decisions)
    if self.lca_enhanced_input and 'emergency_mode' in self.lca_enhanced_input:
        # Emergency mode coordination with pathd
        emergency_active = self.lca_enhanced_input['emergency_mode']
        if emergency_active and hasattr(self, 'pathd_emergency_override'):
            self.pathd_emergency_override = True
    
    CC.latActive = lat_active
    CC.longActive = CC.enabled and not any(e.overrideLongitudinal for e in self.sm['onroadEvents']) and self.CP.openpilotLongitudinalControl

    self.dlp_status = self.dlp.update(model_v2, CS)

    actuators = CC.actuators
    actuators.longControlState = self.LoC.long_control_state

    # Enable blinkers while lane changing
    if model_v2.meta.laneChangeState != LaneChangeState.off:
      CC.leftBlinker = model_v2.meta.laneChangeDirection == LaneChangeDirection.left
      CC.rightBlinker = model_v2.meta.laneChangeDirection == LaneChangeDirection.right

    if not CC.latActive:
      self.LaC.reset()
    if not CC.longActive:
      self.LoC.reset()

    remote_active, remote_cmd = self.remote_override.update(self.sm, CS, lp, self.VM)
    if remote_active and remote_cmd is not None:
      CC.enabled = True
      CC.latActive = True
      CC.longActive = self.CP.openpilotLongitudinalControl

      actuators.accel = float(remote_cmd.accel)
      actuators.longControlState = remote_cmd.long_state
      actuators.torque = float(remote_cmd.torque)
      actuators.steeringAngleDeg = float(remote_cmd.steering_angle_deg)
      actuators.curvature = float(remote_cmd.curvature)

      self.desired_curvature = actuators.curvature
      self.steer_limited_by_controls = False
      self.LoC.reset()
      self.LaC.reset()
      return CC, None

    self.tja_status = self.tja.update(enabled=CC.enabled,
                                      cruise_enabled=CS.cruiseState.enabled,
                                      standstill=standstill,
                                      cruise_standstill=CS.cruiseState.standstill,
                                      should_stop=long_plan.shouldStop,
                                      brake_pressed=CS.brakePressed,
                                      gas_pressed=CS.gasPressed,
                                      v_ego=CS.vEgo)

    # Emergency collision detection based on trackd TTC data (DIRECT - no planning layers)
    emergency_brake = self._check_emergency_collision()
    if emergency_brake:
      # Override normal control with emergency braking - IMMEDIATE response
      actuators.accel = -4.0  # Hard brake (m/s²)
      actuators.longControlState = LongCtrlState.stopping
      cloudlog.warning(f"Emergency braking triggered: TTC={self.emergency_ttc:.1f}s")
    else:
      # Normal longitudinal control
      pid_accel_limits = self.CI.get_pid_accel_limits(self.CP, CS.vEgo, CS.vCruise * CV.KPH_TO_MS)
      plan_a_target = long_plan.aTarget
      if self.tja_status.accel_limit is not None and plan_a_target > self.tja_status.accel_limit:
        plan_a_target = self.tja_status.accel_limit
      actuators.accel = float(self.LoC.update(CC.longActive, CS, plan_a_target, long_plan.shouldStop, pid_accel_limits))

    # Steering PID loop and lateral MPC
    # Reset desired curvature to current to avoid violating the limits on engage
    base_curvature = model_v2.action.desiredCurvature
    adjusted_curvature = self._apply_enhanced_trajectory(base_curvature, CC.latActive)
    new_desired_curvature = adjusted_curvature if CC.latActive else self.curvature
    self.desired_curvature, curvature_limited = clip_curvature(CS.vEgo, self.desired_curvature, new_desired_curvature, lp.roll)

    actuators.curvature = self.desired_curvature
    steer, steeringAngleDeg, lac_log = self.LaC.update(CC.latActive, CS, self.VM, lp,
                                                       self.steer_limited_by_controls, self.desired_curvature,
                                                       curvature_limited)  # TODO what if not available

    # Apply EP LQR adjustment to lateral output
    actual_curvature = -self.VM.calc_curvature(math.radians(CS.steeringAngleDeg - lp.angleOffsetDeg), CS.vEgo, lp.roll)
    steer, lqr_state = self.LQR_adj.adjust(
      active=CC.latActive,
      v_ego=CS.vEgo,
      desired_curvature=self.desired_curvature,
      actual_curvature=actual_curvature,
      base_output=steer
    )

    actuators.torque = float(steer)
    actuators.steeringAngleDeg = float(steeringAngleDeg)
    # Ensure no NaNs/Infs
    for p in ACTUATOR_FIELDS:
      attr = getattr(actuators, p)
      if not isinstance(attr, Number):
        continue

      if not math.isfinite(attr):
        cloudlog.error(f"actuators.{p} not finite {actuators.to_dict()}")
        setattr(actuators, p, 0.0)

    return CC, lac_log

  def _apply_enhanced_trajectory(self, base_curvature: float, lat_active: bool) -> float:
    """
    Apply multi-object collision avoidance adjustments to base curvature.

    Integrates enhancedTrajectory from pathd.py with full fallback to modelV2.
    Falls back if: not available, stale, or no objects detected.

    Args:
      base_curvature: Desired curvature from modelV2.action.desiredCurvature
      lat_active: Whether lateral control is active

    Returns:
      Adjusted curvature with collision avoidance, or base_curvature on fallback
    """
    # Fallback 1: Lateral control not active
    if not lat_active:
      self.curvature_adj_filtered = 0.0  # Reset filter
      return base_curvature

    # Fallback 2: enhancedTrajectory not available
    if not self.sm.updated['enhancedTrajectory']:
      self.enhanced_trajectory_timeout += 1
      # After timeout, reset filter gradually
      if self.enhanced_trajectory_timeout > self.MAX_ENHANCED_TIMEOUT:
        self.curvature_adj_filtered *= 0.9  # Fade out over ~10 frames
      return base_curvature

    # Reset timeout on successful update
    self.enhanced_trajectory_timeout = 0
    enhanced = self.sm['enhancedTrajectory']

    # Fallback 3: No objects detected
    if enhanced.numObjectsConsidered == 0:
      # Gradually fade out adjustment
      self.curvature_adj_filtered *= 0.8
      return base_curvature + self.curvature_adj_filtered

    # Fallback 4: No lateral adjustments available
    if not enhanced.lateralAdjustment or len(enhanced.lateralAdjustment) == 0:
      self.curvature_adj_filtered *= 0.8
      return base_curvature + self.curvature_adj_filtered

    # Get lateral adjustment at current position (first point in trajectory)
    lat_adj = enhanced.lateralAdjustment[0]

    # Convert lateral offset (meters) to curvature change (rad/m)
    # Using geometric approximation: κ_adj ≈ 2 * y_offset / lookahead²
    LOOKAHEAD = 50.0  # meters (typical MPC horizon)
    MAX_CURVATURE_ADJ = 0.01  # rad/m (safety limit, ~1.0m lateral at 50m)

    raw_curvature_adj = 2.0 * lat_adj / (LOOKAHEAD * LOOKAHEAD)
    raw_curvature_adj = max(min(raw_curvature_adj, MAX_CURVATURE_ADJ), -MAX_CURVATURE_ADJ)

    # Apply low-pass filter for smooth transitions
    # Prevents jerky steering from rapid object detection changes
    FILTER_ALPHA = 0.3  # 30% new, 70% old (adjust for responsiveness vs smoothness)
    self.curvature_adj_filtered = (
        (1.0 - FILTER_ALPHA) * self.curvature_adj_filtered +
        FILTER_ALPHA * raw_curvature_adj
    )

    # Log for debugging (every second at 20Hz)
    if self.sm.frame % 20 == 0 and enhanced.numObjectsConsidered > 0:
      cloudlog.info(f"Enhanced trajectory: objects={enhanced.numObjectsConsidered}, "
                    f"lat_adj={lat_adj:.3f}m, curv_adj={self.curvature_adj_filtered:.5f}rad/m")

    return base_curvature + self.curvature_adj_filtered

  def publish(self, CC, lac_log):
    CS = self.sm['carState']
    sd_state = self.sm['selfdriveState']

    # Orientation and angle rates can be useful for carcontroller
    # Only calibrated (car) frame is relevant for the carcontroller
    CC.currentCurvature = self.curvature
    if self.calibrated_pose is not None:
      CC.orientationNED = self.calibrated_pose.orientation.xyz.tolist()
      CC.angularVelocity = self.calibrated_pose.angular_velocity.xyz.tolist()

    CC.cruiseControl.override = CC.enabled and not CC.longActive and self.CP.openpilotLongitudinalControl
    CC.cruiseControl.cancel = CS.cruiseState.enabled and (not CC.enabled or not self.CP.pcmCruise)
    CC.cruiseControl.resume = self.tja_status.resume_command

    hudControl = CC.hudControl
    hudControl.setSpeed = float(CS.vCruiseCluster * CV.KPH_TO_MS)
    hudControl.speedVisible = CC.enabled
    hudControl.lanesVisible = CC.enabled
    hudControl.leadVisible = self.sm['longitudinalPlan'].hasLead
    hudControl.leadDistanceBars = self.sm['selfdriveState'].personality.raw + 1
    hudControl.visualAlert = self.sm['selfdriveState'].alertHudVisual

    hudControl.rightLaneVisible = True
    hudControl.leftLaneVisible = True
    if self.sm.valid['driverAssistance']:
      hudControl.leftLaneDepart = self.sm['driverAssistance'].leftLaneDeparture
      hudControl.rightLaneDepart = self.sm['driverAssistance'].rightLaneDeparture

    if self.sm['selfdriveState'].active:
      CO = self.sm['carOutput']
      if self.CP.steerControlType == car.CarParams.SteerControlType.angle:
        self.steer_limited_by_controls = abs(CC.actuators.steeringAngleDeg - CO.actuatorsOutput.steeringAngleDeg) > \
                                              STEER_ANGLE_SATURATION_THRESHOLD
      else:
        self.steer_limited_by_controls = abs(CC.actuators.torque - CO.actuatorsOutput.torque) > 1e-2

    # TODO: both controlsState and carControl valids should be set by
    #       sm.all_checks(), but this creates a circular dependency

    # eopControlsState
    dat = messaging.new_message('eopControlsState')
    dat.valid = True
    ncs = dat.eopControlsState
    alcc_ui_active = self.alcc_status.assist_active or (self.alcc_status.lat_active and not sd_state.active)
    ncs.alccActive = alcc_ui_active
    ncs.alccPaused = self.alcc_status.paused
    ncs.dlpMode = int(self.dlp_status.mode)
    ncs.dlpLanelessActive = self.dlp_status.active_laneless
    self.pm.send('eopControlsState', dat)

    # controlsState
    dat = messaging.new_message('controlsState')
    dat.valid = CS.canValid
    cs = dat.controlsState

    cs.curvature = self.curvature
    cs.longitudinalPlanMonoTime = self.sm.logMonoTime['longitudinalPlan']
    cs.lateralPlanMonoTime = self.sm.logMonoTime['modelV2']
    cs.desiredCurvature = self.desired_curvature
    cs.longControlState = self.LoC.long_control_state
    cs.upAccelCmd = float(self.LoC.pid.p)
    cs.uiAccelCmd = float(self.LoC.pid.i)
    cs.ufAccelCmd = float(self.LoC.pid.f)
    cs.forceDecel = bool((self.sm['driverStateV2'].awarenessStatus < 0.) or
                         (self.sm['selfdriveState'].state == State.softDisabling))
    cs.tjaActive = self.tja_status.active
    cs.tjaResumeRequired = self.tja_status.resume_required
    cs.tjaHoldTime = float(self.tja_status.hold_time_s)

    lat_tuning = self.CP.lateralTuning.which()
    if lac_log is not None:
      if self.CP.steerControlType == car.CarParams.SteerControlType.angle:
        cs.lateralControlState.angleState = lac_log
      elif lat_tuning == 'pid':
        cs.lateralControlState.pidState = lac_log
      elif lat_tuning == 'torque':
        cs.lateralControlState.torqueState = lac_log

    self.pm.send('controlsState', dat)

    # carControl
    cc_send = messaging.new_message('carControl')
    cc_send.valid = CS.canValid
    cc_send.carControl = CC
    self.pm.send('carControl', cc_send)

  def run(self):
    rk = Ratekeeper(100, print_delay_threshold=None)
    while True:
      self.update()
      CC, lac_log = self.state_control()
      self.publish(CC, lac_log)
      rk.monitor_time()


def main():
  # Run on big cores (A76) for ADAS critical path - low latency control loop
  config_realtime_process(BIG_CORES, Priority.CTRL_HIGH)
  controls = Controls()
  controls.run()


if __name__ == "__main__":
  main()
