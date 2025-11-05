import importlib
import sys
import types

import pytest

# ---------------------------------------------------------------------------
# Stub external dependencies before importing camerad
# ---------------------------------------------------------------------------

# Stub msgq and VisionIPC
msgq_mod = types.ModuleType("msgq")
msgq_mod.context = None
msgq_mod.fake_event_handle = lambda *args, **kwargs: None
msgq_mod.pub_sock = lambda *args, **kwargs: None
msgq_mod.sub_sock = lambda *args, **kwargs: None
msgq_mod.drain_sock_raw = lambda *args, **kwargs: []
sys.modules["msgq"] = msgq_mod

visionipc_mod = types.ModuleType("msgq.visionipc")


class DummyVisionStreamType:
  VISION_STREAM_ROAD = "road"
  VISION_STREAM_WIDE_ROAD = "wide"


visionipc_mod.VisionStreamType = DummyVisionStreamType


class StubVisionIpcServer:
  def __init__(self, name: str):
    self.name = name
    self.created = []
    self.sent = []

  def create_buffers(self, stream_type, buffer_count, width, height):
    self.created.append((stream_type, buffer_count, width, height))

  def start_listener(self):
    pass

  def send(self, stream_type, nv12_data, frame_id, ts_sof, ts_eof):
    self.sent.append((stream_type, frame_id))


visionipc_mod.VisionIpcServer = StubVisionIpcServer
sys.modules["msgq.visionipc"] = visionipc_mod

# Stub cereal.messaging
cereal_mod = types.ModuleType("cereal")
messaging_mod = types.ModuleType("cereal.messaging")


class DummyPubMaster:
  def __init__(self, services):
    self.services = services
    self.published = []

  def send(self, service, msg):
    self.published.append(service)


def dummy_new_message(name, valid=False):
  return types.SimpleNamespace(valid=valid)


messaging_mod.PubMaster = DummyPubMaster
messaging_mod.new_message = dummy_new_message
cereal_mod.messaging = messaging_mod
sys.modules["cereal"] = cereal_mod
sys.modules["cereal.messaging"] = messaging_mod

# Stub common.realtime
common_mod = types.ModuleType("common")
realtime_mod = types.ModuleType("common.realtime")


class DummyRatekeeper:
  def __init__(self, fps, _):
    self.period = 1.0 / fps if fps else 0.05

  def keep_time(self):
    pass


realtime_mod.Ratekeeper = DummyRatekeeper
common_mod.realtime = realtime_mod
sys.modules["common"] = common_mod
sys.modules["common.realtime"] = realtime_mod

# Stub openpilot.system.hardware
openpilot_mod = types.ModuleType("openpilot")
system_mod = types.ModuleType("openpilot.system")
hardware_mod = types.ModuleType("openpilot.system.hardware")


class DummyHardware:
  def get_camera_configs(self):
    return []


hardware_mod.HARDWARE = DummyHardware()
system_mod.hardware = hardware_mod
openpilot_mod.system = system_mod
sys.modules["openpilot"] = openpilot_mod
sys.modules["openpilot.system"] = system_mod
sys.modules["openpilot.system.hardware"] = hardware_mod

# Stub openpilot.common.params
common_ns = types.ModuleType("openpilot.common")
params_mod = types.ModuleType("openpilot.common.params")


class BaseParams:
  def put_bool(self, key, value):
    pass


params_mod.Params = BaseParams
common_ns.params = params_mod
openpilot_mod.common = common_ns
sys.modules["openpilot.common"] = common_ns
sys.modules["openpilot.common.params"] = params_mod

# Import camerad after stubbing dependencies
camerad = importlib.reload(importlib.import_module("selfdrive.camerad.camerad"))


def test_camerad_restart(monkeypatch):
  # Stub Params to track health flag writes
  class DummyParams:
    def __init__(self):
      self.calls = []

    def put_bool(self, key, value):
      self.calls.append((key, value))
      setattr(self, key, value)

  monkeypatch.setattr(camerad, "Params", DummyParams)

  # Use the stub VisionIPC server defined above
  monkeypatch.setattr(camerad, "VisionIpcServer", StubVisionIpcServer)

  # Use the stub PubMaster already provided via cereal.messaging
  monkeypatch.setattr(camerad.messaging, "PubMaster", DummyPubMaster)
  monkeypatch.setattr(camerad.messaging, "new_message", dummy_new_message)

  # Always report CSI devices as present
  monkeypatch.setattr(camerad.os.path, "exists", lambda *_: True)

  # Prepare stub camera that yields a single frame before exhausting, then a new frame on restart
  class StubCamera:
    sequences = [[b"frame0"], [b"frame1"]]
    created = 0

    def __init__(self, *args, **kwargs):
      idx = StubCamera.created
      StubCamera.created += 1
      self.sequence = list(StubCamera.sequences[idx])
      self.sensor_specs = {'fps': 20}
      self.W = 1280
      self.H = 720
      self.cap = types.SimpleNamespace(isOpened=lambda: True, release=lambda: None)
      self.cur_frame_id = 0

    def read_frames(self):
      for frame in self.sequence:
        yield frame

  monkeypatch.setattr(camerad, "RK3588Camera", StubCamera)

  # Configure a single camera entry
  camerad.RK3588_CAMERAS[:] = [
    camerad.CameraType("roadCameraState", camerad.VisionStreamType.VISION_STREAM_ROAD, "/dev/video0", "road_camera")
  ]

  daemon = camerad.RK3588Camerad()
  params = daemon.params
  state = daemon.camera_states[0]

  # First frame comes through and sets health to True
  frame = daemon._get_frame(state)
  assert frame == b"frame0"
  assert params.calls == [("RoadCameraReady", True)]

  # Generator exhausts -> health flagged false and camera released
  frame = daemon._get_frame(state)
  assert frame is None
  assert params.calls[-1] == ("RoadCameraReady", False)
  assert state.camera is None

  # Allow immediate restart and ensure a new camera is created
  state.restart_time = 0.0
  assert daemon._ensure_camera(state) is True
  assert StubCamera.created == 2

  frame = daemon._get_frame(state)
  assert frame == b"frame1"
  assert params.calls[-1] == ("RoadCameraReady", True)
  assert params.calls == [
    ("RoadCameraReady", True),
    ("RoadCameraReady", False),
    ("RoadCameraReady", True),
  ]
