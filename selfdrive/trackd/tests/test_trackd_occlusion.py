import math
import sys
import types
from collections import defaultdict

import pytest


# ----------------------------------------------------------------------
# Stub external dependencies so TrackD can be imported without native libs
# ----------------------------------------------------------------------

# setproctitle stub (used by openpilot.common.realtime)
setproctitle_mod = types.ModuleType("setproctitle")
setproctitle_mod.getproctitle = lambda: ""
setproctitle_mod.setproctitle = lambda *args, **kwargs: None
sys.modules.setdefault("setproctitle", setproctitle_mod)

# msgq stubs
msgq_ipc = types.ModuleType("msgq.ipc_pyx")
msgq_ipc.Context = lambda *args, **kwargs: None
msgq_ipc.Poller = lambda *args, **kwargs: None
msgq_ipc.SubSocket = lambda *args, **kwargs: None
msgq_ipc.PubSocket = lambda *args, **kwargs: None
msgq_ipc.SocketEventHandle = object
msgq_ipc.toggle_fake_events = lambda *args, **kwargs: None
msgq_ipc.set_fake_prefix = lambda *args, **kwargs: None
msgq_ipc.get_fake_prefix = lambda *args, **kwargs: ""
msgq_ipc.delete_fake_prefix = lambda *args, **kwargs: None
msgq_ipc.wait_for_one_event = lambda *events: 0
msgq_ipc.MultiplePublishersError = Exception
msgq_ipc.IpcError = Exception
sys.modules.setdefault("msgq.ipc_pyx", msgq_ipc)

msgq_mod = types.ModuleType("msgq")
msgq_mod.context = None
msgq_mod.fake_event_handle = lambda *args, **kwargs: types.SimpleNamespace(
  recv_called_event=types.SimpleNamespace(wait=lambda timeout=None: None, clear=lambda: None, set=lambda: None),
  recv_ready_event=types.SimpleNamespace(wait=lambda timeout=None: None, clear=lambda: None, set=lambda: None),
)
msgq_mod.pub_sock = lambda *args, **kwargs: None
msgq_mod.sub_sock = lambda *args, **kwargs: None
msgq_mod.drain_sock_raw = lambda *args, **kwargs: []
sys.modules.setdefault("msgq", msgq_mod)


# cereal stubs (log + messaging)
cereal_mod = types.ModuleType("cereal")
log_mod = types.ModuleType("cereal.log")


class CameraObjectStub:
  class DepthSource:
    maskMedian = "maskMedian"
    bboxCenter = "bboxCenter"

  @classmethod
  def new_message(cls):
    return types.SimpleNamespace(
      trackId=-1,
      dRel=0.0,
      yRel=0.0,
      vRel=0.0,
      prob=0.0,
      depthSource=cls.DepthSource.bboxCenter,
      x=[],
      y=[],
      v=[],
      xStd=0.0,
      yStd=0.0,
      vStd=0.0,
    )


class TrackedObjectsStub:
  class TrackedObject:
    @classmethod
    def new_message(cls):
      return types.SimpleNamespace(
        trackId=0,
        prob=0.0,
        dRel=0.0,
        yRel=0.0,
        vRel=0.0,
        aRel=0.0,
        measured=False,
        occluded=False,
        stationary=False,
        oncoming=False,
        cameraSources=[],
        t=[],
        x=[],
        y=[],
        v=[],
        a=[],
        xStd=[],
        yStd=[],
        vStd=[],
        aStd=[],
      )


log_mod.CameraObject = CameraObjectStub
log_mod.TrackedObjects = TrackedObjectsStub
cereal_mod.log = log_mod


class DummyPubMaster:
  def __init__(self, services):
    self.services = services

  def send(self, service, msg):
    pass


class DummySubMaster:
  def __init__(self, services):
    self.services = services


def dummy_new_message(name, valid=False):
  msg = types.SimpleNamespace(valid=valid)
  setattr(msg, name, types.SimpleNamespace())
  return msg


messaging_mod = types.ModuleType("cereal.messaging")
messaging_mod.PubMaster = DummyPubMaster
messaging_mod.SubMaster = DummySubMaster
messaging_mod.new_message = dummy_new_message
messaging_mod.toggle_fake_events = lambda *args, **kwargs: None
messaging_mod.set_fake_prefix = lambda *args, **kwargs: None
messaging_mod.delete_fake_prefix = lambda *args, **kwargs: None
messaging_mod.wait_for_one_event = lambda events: 0

cereal_mod.messaging = messaging_mod
sys.modules.setdefault("cereal", cereal_mod)
sys.modules.setdefault("cereal.log", log_mod)
sys.modules.setdefault("cereal.messaging", messaging_mod)


# openpilot.common.realtime stub
common_mod = types.ModuleType("openpilot.common")
realtime_mod = types.ModuleType("openpilot.common.realtime")
realtime_mod.DT_MDL = 0.05
common_mod.realtime = realtime_mod
sys.modules.setdefault("openpilot.common", common_mod)
sys.modules.setdefault("openpilot.common.realtime", realtime_mod)


# openpilot.common.params stub
params_mod = types.ModuleType("openpilot.common.params")


class DummyParams:
  def put_bool(self, key, value):
    pass


params_mod.Params = DummyParams
common_mod.params = params_mod
sys.modules.setdefault("openpilot.common.params", params_mod)


# radard stub
openpilot_mod = sys.modules.setdefault("openpilot", types.ModuleType("openpilot"))
selfdrive_mod = sys.modules.setdefault("openpilot.selfdrive", types.ModuleType("openpilot.selfdrive"))
controls_mod = sys.modules.setdefault("openpilot.selfdrive.controls", types.ModuleType("openpilot.selfdrive.controls"))
radard_mod = types.ModuleType("openpilot.selfdrive.controls.radard")


class KalmanParams:
  def __init__(self, dt):
    self.dt = dt


class Track:
  def __init__(self, identifier: int, v_lead: float, _kp: KalmanParams):
    self.identifier = identifier
    self.dRel = 0.0
    self.yRel = 0.0
    self.vRel = 0.0
    self.vLead = v_lead
    self.aLeadK = 0.0
    self.cnt = 0

  def update(self, d_rel, y_rel, v_rel, v_lead, measured):
    self.dRel = d_rel
    self.yRel = y_rel
    self.vRel = v_rel
    self.vLead = v_lead
    self.cnt += 1


def laplacian_pdf(x, mu, b):
  b = max(b, 1e-4)
  return math.exp(-abs(x - mu) / b)


radard_mod.KalmanParams = KalmanParams
radard_mod.Track = Track
radard_mod.laplacian_pdf = laplacian_pdf
controls_mod.radard = radard_mod
sys.modules.setdefault("openpilot.selfdrive.controls.radard", radard_mod)


# Import TrackD using the stubs above
from cereal import log  # type: ignore  # noqa: E402
from openpilot.common.realtime import DT_MDL  # type: ignore  # noqa: E402
from openpilot.selfdrive.controls.radard import KalmanParams, Track  # type: ignore  # noqa: E402
from selfdrive.trackd.trackd import TrackD, _propagate_unmatched_track  # noqa: E402


class _StubPubMaster:
  def __init__(self, services):
    self.services = services

  def send(self, service, msg):
    pass


class _StubSubMaster:
  def __init__(self, services):
    self.services = services
    self.data = {svc: None for svc in services}
    self.recv_frame = defaultdict(int)
    self.logMonoTime = defaultdict(int)

  def update(self, timeout):
    pass

  def __getitem__(self, key):
    return self.data[key]

  def get(self, key):
    return self.data.get(key)


class _FakeTime:
  def __init__(self):
    self.now = 0.0

  def time(self):
    return self.now

  def advance(self, dt):
    self.now += dt


@pytest.fixture(autouse=True)
def _patch_messaging(monkeypatch):
  monkeypatch.setattr("selfdrive.trackd.trackd.messaging.PubMaster", _StubPubMaster)
  monkeypatch.setattr("selfdrive.trackd.trackd.messaging.SubMaster", _StubSubMaster)


def test_propagate_unmatched_track_advances_state():
  kp = KalmanParams(DT_MDL)
  track = Track(identifier=1, v_lead=20.0, kalman_params=kp)
  track.dRel = 30.0
  track.vRel = -5.0
  track.vLead = track.vRel + 15.0
  track.aLeadK = -1.0

  _propagate_unmatched_track(track, dt=0.5, v_ego=15.0, a_ego=0.0)

  assert math.isclose(track.dRel, 27.375, rel=1e-3)
  assert math.isclose(track.vRel, -5.5, rel=1e-3)
  assert math.isclose(track.vLead, 9.5, rel=1e-3)


def test_trackd_uses_current_ego_velocity_for_new_tracks():
  td = TrackD()
  td.v_ego = 15.0
  td.a_ego = 0.0

  camera_obj = log.CameraObject.new_message()
  camera_obj.dRel = 30.0
  camera_obj.yRel = 0.0
  camera_obj.vRel = -2.0
  camera_obj.prob = 0.9
  camera_obj.depthSource = log.CameraObject.DepthSource.maskMedian

  td.sm.data['stereoObjects'] = types.SimpleNamespace(objects=[camera_obj])
  td._update_tracks()

  track = td.tracks[0]
  assert math.isclose(track.vLead, camera_obj.vRel + td.v_ego, rel=1e-6)


def test_trackd_propagates_during_occlusion(monkeypatch):
  fake_time = _FakeTime()
  monkeypatch.setattr("selfdrive.trackd.trackd.time.time", fake_time.time)

  td = TrackD()
  td.v_ego = 15.0
  td.a_ego = 0.0

  camera_obj = log.CameraObject.new_message()
  camera_obj.dRel = 30.0
  camera_obj.yRel = 0.0
  camera_obj.vRel = -5.0
  camera_obj.prob = 0.9
  camera_obj.depthSource = log.CameraObject.DepthSource.maskMedian

  td.sm.data['stereoObjects'] = types.SimpleNamespace(objects=[camera_obj])
  td._update_tracks()

  track = td.tracks[0]
  track.dRel = 30.0
  track.vRel = -5.0
  track.vLead = track.vRel + td.v_ego
  track.aLeadK = -1.0
  td.track_last_updated[track.identifier] = fake_time.now

  td.sm.data['stereoObjects'] = types.SimpleNamespace(objects=[])
  fake_time.advance(0.5)
  td._update_tracks()

  propagated = td.tracks[track.identifier]
  assert math.isclose(propagated.dRel, 27.375, rel=1e-3)
  assert math.isclose(propagated.vRel, -5.5, rel=1e-3)
  assert track.identifier not in td.last_matched_ids
