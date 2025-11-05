import types

import pytest

from selfdrive.leftd import leftd as left_module
from selfdrive.rightd import rightd as right_module


class DummyParams:
  def __init__(self) -> None:
    self.calls: list[tuple[str, bool]] = []

  def put_bool(self, key: str, value: bool) -> None:
    self.calls.append((key, value))


class DummyCap:
  def __init__(self, opened: bool) -> None:
    self._opened = opened

  def isOpened(self) -> bool:
    return self._opened

  def release(self) -> None:
    self._opened = False


@pytest.mark.parametrize(
  ("module", "class_name", "keys"),
  [
    (
      left_module,
      "LeftD",
      {
        "camera": "RearLeftCameraReady",
        "depth": "RearLeftDepthReady",
        "detector": "RearLeftYoloReady",
      },
    ),
    (
      right_module,
      "RightD",
      {
        "camera": "RearRightCameraReady",
        "depth": "RearRightDepthReady",
        "detector": "RearRightYoloReady",
      },
    ),
  ],
)
def test_camera_restart_flow(monkeypatch, module, class_name, keys):
  cls = getattr(module, class_name)
  instance = cls.__new__(cls)

  params = DummyParams()
  instance.params = params
  instance.health_keys = keys
  instance._health_states = {value: False for value in keys.values()}
  instance._restart_cooldown = 0.5
  instance._restart_time = 0.0
  instance._depth_stale_sec = 0.5
  instance._last_depth_map = None
  instance._last_depth_time = 0.0
  instance._rga_dirty = False
  instance.rga_pool = None
  instance.cap = DummyCap(False)
  instance.width = 1280
  instance.height = 720
  instance.fps = 20

  # Bind instance methods
  instance._set_health = cls._set_health.__get__(instance, cls)
  instance._release_camera = cls._release_camera.__get__(instance, cls)
  instance._schedule_restart = cls._schedule_restart.__get__(instance, cls)
  instance._ensure_camera = cls._ensure_camera.__get__(instance, cls)
  instance._reset_rga_pool = lambda: setattr(instance, "_rga_dirty", False)

  open_calls = {"count": 0}

  def fake_open(initial: bool = False) -> bool:
    open_calls["count"] += 1
    instance.cap = DummyCap(True)
    instance._set_health("camera", True)
    instance._restart_time = module.time.monotonic()
    instance._rga_dirty = True
    return True

  instance._open_camera = fake_open

  fake_time = [0.0]

  monkeypatch.setattr(module.time, "monotonic", lambda: fake_time[0])

  # Trigger restart scheduling
  instance._schedule_restart()
  assert instance.cap is None
  assert params.calls[-1] == (keys["camera"], False)

  # Before cooldown expires the camera should not reopen
  fake_time[0] = 0.1
  assert instance._ensure_camera() is False
  assert open_calls["count"] == 0

  # After cooldown the camera should reopen once
  fake_time[0] = 0.6
  assert instance._ensure_camera() is True
  assert open_calls["count"] == 1
  assert params.calls[-1] == (keys["camera"], True)

  # Reset RGA pool marker to ensure downstream logic can proceed
  assert instance._rga_dirty is True
  instance._reset_rga_pool()
  assert instance._rga_dirty is False
