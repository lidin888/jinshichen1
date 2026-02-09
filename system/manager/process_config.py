import os
import operator
import platform

from cereal import car
from openpilot.common.params import Params
from openpilot.system.hardware import RK3588
from openpilot.system.manager.process import PythonProcess, NativeProcess

RK3588_CAMERAS = RK3588 and not os.getenv("DISABLE_RK3588_CAMERAS")
# Prefer the RK3588 UART7 port (ttyS7) but keep older fallbacks configurable.
UBLOX_PORTS = [p.strip() for p in os.getenv("UBLOX_TTYS", "/dev/ttyS7,/dev/ttyS4,/dev/ttyS6,/dev/ttyHS0").split(',') if p.strip()]


def driverview(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started


def notcar(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and CP.notCar


def iscar(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and not CP.notCar


def logging(started: bool, params: Params, CP: car.CarParams) -> bool:
  run = not params.get_bool("DisableLogging")
  return started and run


def ublox_available() -> bool:
  return any(os.path.exists(port) for port in UBLOX_PORTS)


def ublox(started: bool, params: Params, CP: car.CarParams) -> bool:
  available = ublox_available()
  if available != params.get_bool("UbloxAvailable"):
    params.put_bool("UbloxAvailable", available)
  return started and available


def joystick(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and params.get_bool("JoystickDebugMode")


def not_joystick(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and not params.get_bool("JoystickDebugMode")


def long_maneuver(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and params.get_bool("LongitudinalManeuverMode")


def not_long_maneuver(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and not params.get_bool("LongitudinalManeuverMode")


def always_run(started: bool, params: Params, CP: car.CarParams) -> bool:
  return True


def only_onroad(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started


def only_offroad(started: bool, params: Params, CP: car.CarParams) -> bool:
  return not started


def or_(*fns):
  return lambda *args: operator.or_(*(fn(*args) for fn in fns))


def and_(*fns):
  return lambda *args: operator.and_(*(fn(*args) for fn in fns))


def _param_enabled(params: Params, key: str, default: bool = True) -> bool:
  try:
    return params.get_bool(key)
  except Exception:
    return default



def external_perception_enabled(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and _param_enabled(params, "EOPExternalPerceptionEnabled", default=False)

def internal_perception_enabled(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started and not _param_enabled(params, "EOPExternalPerceptionEnabled", default=False)

def stereo_enabled(started: bool, params: Params, CP: car.CarParams) -> bool:
  return internal_perception_enabled(started, params, CP) and _param_enabled(params, "EOPStereoEnabled")

def left_camera_enabled(started: bool, params: Params, CP: car.CarParams) -> bool:
  return internal_perception_enabled(started, params, CP) and _param_enabled(params, "EOPLeftCameraEnabled")

def right_camera_enabled(started: bool, params: Params, CP: car.CarParams) -> bool:
  return internal_perception_enabled(started, params, CP) and _param_enabled(params, "EOPRightCameraEnabled")

def track_enabled(started: bool, params: Params, CP: car.CarParams) -> bool:
  return internal_perception_enabled(started, params, CP) and _param_enabled(params, "EOPTrackEnabled")

def predict_enabled(started: bool, params: Params, CP: car.CarParams) -> bool:
  return internal_perception_enabled(started, params, CP) and _param_enabled(params, "EOPPredictEnabled")

def grid_enabled(started: bool, params: Params, CP: car.CarParams) -> bool:
  return internal_perception_enabled(started, params, CP) and _param_enabled(params, "EOPGridEnabled")

def ground_enabled(started: bool, params: Params, CP: car.CarParams) -> bool:
  return internal_perception_enabled(started, params, CP) and _param_enabled(params, "EOPGroundEnabled")


def driver_monitoring_enabled(started: bool, params: Params, CP: car.CarParams) -> bool:
    """Enable driver monitoring if USB webcam available and user enabled"""
    webcam_available = params.get_bool("HasDriverWebcam")
    user_enabled = _param_enabled(params, "EOPUSBDriverCameraEnabled", default=True)
    return started and webcam_available and user_enabled

def camerad_enabled(started: bool, params: Params, CP: car.CarParams) -> bool:
    return driverview(started, params, CP) and RK3588_CAMERAS and internal_perception_enabled(started, params, CP)

def modeld_enabled(started: bool, params: Params, CP: car.CarParams) -> bool:
    return only_onroad(started, params, CP) and internal_perception_enabled(started, params, CP)

def sensord_enabled(started: bool, params: Params, CP: car.CarParams) -> bool:
    return only_onroad(started, params, CP) and internal_perception_enabled(started, params, CP)

procs = [
  NativeProcess("loggerd", "system/loggerd", ["./loggerd"], logging),
  NativeProcess("encoderd", "system/loggerd", ["./encoderd"], only_onroad),
  NativeProcess("stream_encoderd", "system/loggerd", ["./encoderd", "--stream"], notcar),
  PythonProcess("packetd", "selfdrive.recording.packetd", only_onroad),
  PythonProcess("annotated_renderer", "selfdrive.recording.annotated_renderer", recorders_allowed),
  PythonProcess("logmessaged", "system.logmessaged", always_run),
  PythonProcess("camerad", "selfdrive.camerad.camerad", camerad_enabled),
  NativeProcess("logcatd", "system/logcatd", ["./logcatd"], only_onroad, platform.system() != "Darwin"),
  NativeProcess("proclogd", "system/proclogd", ["./proclogd"], only_onroad, platform.system() != "Darwin"),
  PythonProcess("soundd", "selfdrive.ui.soundd", only_onroad, enabled=not os.getenv("LITE")),
  PythonProcess("timed", "system.timed", always_run),
  PythonProcess("modeld", "selfdrive.modeld.modeld", modeld_enabled),
  PythonProcess("externald", "selfdrive.externald.eop_externald", external_perception_enabled),
  PythonProcess("sensord", "selfdrive.sensord.sensord", sensord_enabled),
  # UI processes - C++ UI (keep running for now)
  NativeProcess("ui", "selfdrive/ui", ["./ui"], always_run, watchdog_max_dt=5),
  # PyQt5 UI (Phase 5: Parallel testing)
  PythonProcess("locationd", "selfdrive.locationd.locationd", only_onroad),
  # REMOVED: Old STM32 pandad - replaced with SocketCAN
  # NativeProcess("_pandad", "selfdrive/pandad", ["./pandad"], always_run, enabled=False),
  PythonProcess("calibrationd", "selfdrive.locationd.calibrationd", only_onroad),
  PythonProcess("torqued", "selfdrive.locationd.torqued", only_onroad),
  PythonProcess("controlsd", "selfdrive.controls.controlsd", and_(not_joystick, iscar)),
  PythonProcess("joystickd", "tools.joystick.joystickd", or_(joystick, notcar)),
  PythonProcess("selfdrived", "selfdrive.selfdrived.selfdrived", only_onroad),
  PythonProcess("card", "selfdrive.car.card", only_onroad),
  PythonProcess("deleter", "system.loggerd.deleter", always_run),
  PythonProcess("socketd", "selfdrive.socketd.socketd", always_run),
  PythonProcess("bluetoothd", "system.bluetoothd.bluetoothd", always_run),  # Multi-purpose BLE manager (ELM327 + Nav)
  PythonProcess("elm327d", "selfdrive.elm327d.elm327d", always_run),  # WiFi ELM327 bridge
  NativeProcess("ubloxd", "system/ubloxd", ["./ubloxd"], ublox),
  PythonProcess("pigeond", "system.ubloxd.pigeond", ublox),
  PythonProcess("paramsd", "selfdrive.locationd.paramsd", only_onroad),
  PythonProcess("lagd", "selfdrive.locationd.lagd", only_onroad),
  PythonProcess("plannerd", "selfdrive.controls.plannerd", not_long_maneuver),
  PythonProcess("maneuversd", "tools.longitudinal_maneuvers.maneuversd", long_maneuver),
  PythonProcess("radard", "selfdrive.controls.radard", only_onroad),
  PythonProcess("stereod", "selfdrive.stereod.stereod", only_onroad, enabled=stereo_enabled),
  # sided process removed - side camera data will come from external ECU via Ethernet
  PythonProcess("gridd", "selfdrive.gridd.gridd", only_onroad, enabled=grid_enabled),
  PythonProcess("groundd", "selfdrive.groundd.groundd", only_onroad, enabled=ground_enabled),
  # Map data daemon - provides OSM road geometry for TSC curve speed control
  # Auto-downloads/updates mapd binary when ethernet connected
  PythonProcess("mapd_manager", "selfdrive.mapd.mapd_manager", only_onroad),
  PythonProcess("mapd", "selfdrive.mapd.mapd", only_onroad),
  PythonProcess("trackd", "selfdrive.trackd.trackd", only_onroad, enabled=track_enabled),
  PythonProcess("predictd", "selfdrive.predictd.predictd", only_onroad, enabled=predict_enabled),
  PythonProcess("loopd", "selfdrive.loopd.loopd", recorders_allowed),
  PythonProcess("crashd", "selfdrive.crashd.crashd", recorders_allowed),
  PythonProcess("snapd", "selfdrive.snapd.snapd", recorders_allowed),
  PythonProcess("pathd", "selfdrive.pathd", only_onroad),
  # NOO (Navigation On Openpilot) disabled for testing - keeping source code
  # PythonProcess("navd", "selfdrive.navd.navd", only_onroad),
  PythonProcess("hardwared", "system.hardware.hardwared", always_run),
  PythonProcess("tombstoned", "system.tombstoned", always_run),
  PythonProcess("updated", "system.updated.updated", only_offroad),
  PythonProcess("statsd", "system.statsd", always_run),
  PythonProcess("debrisd", "selfdrive.debrisd.debrisd", only_onroad),
  # debug procs
  NativeProcess("bridge", "cereal/messaging", ["./bridge"], notcar),
  PythonProcess("webrtcd", "system.webrtc.webrtcd", notcar),
  PythonProcess("webjoystick", "tools.bodyteleop.web", notcar),
  PythonProcess("joystick", "tools.joystick.joystick_control", and_(joystick, iscar)),
  PythonProcess("eop_trip_controller", "openpilot.selfdrive.controls.lib.eop_trip_controller", always_run),
]

managed_processes = {p.name: p for p in procs}
