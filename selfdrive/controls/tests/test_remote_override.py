from types import SimpleNamespace

import pytest

from selfdrive.controls.controlsd import LongCtrlState, RemoteDriveOverride


class FakeParams:
  def __init__(self):
    self.value = False

  def get_bool(self, key: str) -> bool:
    return self.value

  def put_bool(self, key: str, val: bool) -> None:
    if key == "RemoteDriveEnabled":
      self.value = val


class FakeSM:
  def __init__(self):
    self.updated = {'remoteDriveStick': False}
    self.data = {'remoteDriveStick': SimpleNamespace(axes=[], buttons=[])}

  def set(self, axes, buttons):
    self.data['remoteDriveStick'] = SimpleNamespace(axes=axes, buttons=buttons)
    self.updated['remoteDriveStick'] = True

  def clear(self):
    self.updated['remoteDriveStick'] = False

  def __getitem__(self, key):
    return self.data[key]


class FakeVM:
  @staticmethod
  def get_steer_from_curvature(curvature, v_ego, roll):
    # Minimal approximation for testing
    return curvature


class SilentLogger:
  def info(self, *args, **kwargs):
    pass


class MonotonicMock:
  def __init__(self):
    self.t = 0.0

  def advance(self, dt):
    self.t += dt

  def __call__(self):
    return self.t


@pytest.fixture
def override(monkeypatch):
  params = FakeParams()
  CP = SimpleNamespace(vEgoStopping=0.2, openpilotLongitudinalControl=True)
  mono = MonotonicMock()
  monkeypatch.setattr('selfdrive.controls.controlsd.time.monotonic', mono)

  rjo = RemoteDriveOverride(params, CP)
  rjo.logger = SilentLogger()
  rjo.PARAM_REFRESH_S = 0.0
  rjo.ACTIVE_TIMEOUT_S = 1.0
  return rjo, params, mono


def test_remote_override_engage_and_timeout(override):
  rjo, params, mono = override
  params.value = True

  sm = FakeSM()
  cs = SimpleNamespace(vEgo=5.0)
  lp = SimpleNamespace(roll=0.0)
  vm = FakeVM()

  sm.set([0.5, -0.5], [])
  active, command = rjo.update(sm, cs, lp, vm)
  assert active
  assert pytest.approx(command.accel, rel=1e-6) == 2.0
  assert command.long_state == LongCtrlState.pid
  assert pytest.approx(command.torque, rel=1e-6) == -0.5
  assert command.steering_angle_deg < 0.0
  assert command.curvature > 0.0
  sm.clear()

  mono.advance(1.1)
  active, command = rjo.update(sm, cs, lp, vm)
  assert not active
  assert command is None


def test_remote_override_disabled(override):
  rjo, params, _ = override
  params.value = False

  sm = FakeSM()
  cs = SimpleNamespace(vEgo=10.0)
  lp = SimpleNamespace(roll=0.0)
  vm = FakeVM()

  sm.set([1.0, 1.0], [True])
  active, command = rjo.update(sm, cs, lp, vm)
  assert not active
  assert command is None


def test_remote_override_emergency_stop(override):
  rjo, params, mono = override
  params.value = True

  sm = FakeSM()
  cs = SimpleNamespace(vEgo=2.0)
  lp = SimpleNamespace(roll=0.0)
  vm = FakeVM()

  sm.set([0.2, 0.1], [])
  active, command = rjo.update(sm, cs, lp, vm)
  assert active
  assert command is not None

  sm.set([0.0, 0.0], [True])
  active, command = rjo.update(sm, cs, lp, vm)
  assert not active
  assert command is None
  assert params.value is False

  # Re-arm by setting param back to true and sending fresh input
  params.value = True
  mono.advance(0.1)
  sm.set([0.3, -0.2], [])
  active, command = rjo.update(sm, cs, lp, vm)
  assert active
  assert command is not None
