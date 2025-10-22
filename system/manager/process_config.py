import os
import operator
import platform

from cereal import car
from openpilot.common.params import Params
from openpilot.system.hardware import RK3588
from openpilot.system.manager.process import PythonProcess, NativeProcess

WEBCAM = os.getenv("USE_WEBCAM") is not None
RK3588_CAMERAS = RK3588 and not os.getenv("DISABLE_RK3588_CAMERAS")
# Prefer the RK3588 UART7 port (ttyS7) but keep older fallbacks configurable.
UBLOX_PORTS = [p.strip() for p in os.getenv("UBLOX_TTYS", "/dev/ttyS7,/dev/ttyS4,/dev/ttyS6,/dev/ttyHS0").split(',') if p.strip()]

def driverview(started: bool, params: Params, CP: car.CarParams) -> bool:
  return started or params.get_bool("IsDriverViewEnabled")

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

def dashy(started: bool, params: Params, CP: car.CarParams) -> bool:
  return int(params.get("np_dev_dashy") or 0) > 0

def dashy_with_video(started: bool, params: Params, CP: car.CarParams) -> bool:
  return int(params.get("np_dev_dashy") or 0) == 2

def or_(*fns):
  return lambda *args: operator.or_(*(fn(*args) for fn in fns))

def and_(*fns):
  return lambda *args: operator.and_(*(fn(*args) for fn in fns))

procs = [
  NativeProcess("loggerd", "system/loggerd", ["./loggerd"], logging),
  NativeProcess("encoderd", "system/loggerd", ["./encoderd"], only_onroad),
  NativeProcess("stream_encoderd", "system/loggerd", ["./encoderd", "--stream"], or_(notcar, and_(dashy_with_video, only_onroad))),
  PythonProcess("logmessaged", "system.logmessaged", always_run),

  PythonProcess("camerad", "selfdrive.camerad.camerad", driverview, enabled=RK3588_CAMERAS or WEBCAM),
  NativeProcess("logcatd", "system/logcatd", ["./logcatd"], only_onroad, platform.system() != "Darwin"),
  NativeProcess("proclogd", "system/proclogd", ["./proclogd"], only_onroad, platform.system() != "Darwin"),
  PythonProcess("soundd", "selfdrive.ui.soundd", only_onroad, enabled=not os.getenv("LITE")),
  PythonProcess("timed", "system.timed", always_run),

  PythonProcess("modeld", "selfdrive.modeld.modeld", only_onroad),

  PythonProcess("sensord", "selfdrive.sensord.sensord", only_onroad),

  # UI processes - C++ UI (keep running for now)
  NativeProcess("ui", "selfdrive/ui", ["./ui"], always_run, watchdog_max_dt=5),

  # PyQt5 UI (Phase 5: Parallel testing)
  PythonProcess("pyqt5_ui", "selfdrive.ui.pyqt5.main", always_run,
                enabled=True,  # Enable for parallel testing
                watchdog_max_dt=5),

  PythonProcess("np_beepd", "nagaspilot.selfdrive.ui.np_beepd", only_onroad, enabled=(Params().get_bool("np_device_beep") and os.getenv("LITE"))),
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
  PythonProcess("socketcand", "selfdrive.socketcan.socketcand", always_run),
  NativeProcess("ubloxd", "system/ubloxd", ["./ubloxd"], ublox),
  PythonProcess("pigeond", "system.ubloxd.pigeond", ublox),
  PythonProcess("paramsd", "selfdrive.locationd.paramsd", only_onroad),
  PythonProcess("lagd", "selfdrive.locationd.lagd", only_onroad),
  PythonProcess("plannerd", "selfdrive.controls.plannerd", not_long_maneuver),
  PythonProcess("maneuversd", "tools.longitudinal_maneuvers.maneuversd", long_maneuver),
  PythonProcess("radard", "selfdrive.controls.radard", only_onroad),
  PythonProcess("stereod", "selfdrive.controls.stereod", only_onroad),
  PythonProcess("leftd", "selfdrive.controls.leftd", only_onroad),
  PythonProcess("rightd", "selfdrive.controls.rightd", only_onroad),
  PythonProcess("fused", "selfdrive.controls.fused", only_onroad),
  PythonProcess("trackd", "selfdrive.controls.trackd", only_onroad),
  PythonProcess("stard", "selfdrive.controls.stard", only_onroad),
  PythonProcess("navd", "selfdrive.navd.navd", only_onroad),
  PythonProcess("hardwared", "system.hardware.hardwared", always_run),
  PythonProcess("tombstoned", "system.tombstoned", always_run),
  PythonProcess("updated", "system.updated.updated", only_offroad),
  PythonProcess("statsd", "system.statsd", always_run),

  # debug procs
  NativeProcess("bridge", "cereal/messaging", ["./bridge"], or_(notcar, and_(dashy_with_video, only_onroad))),
  PythonProcess("webrtcd", "system.webrtc.webrtcd", or_(notcar, and_(dashy_with_video, only_onroad))),
  PythonProcess("webjoystick", "tools.bodyteleop.web", notcar),
  PythonProcess("joystick", "tools.joystick.joystick_control", and_(joystick, iscar)),
  PythonProcess("np_dashy", "nagaspilot.dashy.backend.server", dashy),
  PythonProcess("np_trip_controller", "nagaspilot.selfdrive.controls.lib.np_trip_controller", always_run),
]

managed_processes = {p.name: p for p in procs}
