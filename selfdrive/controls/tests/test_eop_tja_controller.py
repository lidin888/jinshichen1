from __future__ import annotations

from types import SimpleNamespace

import pytest

from selfdrive.controls.lib.eop_tja_controller import EopTjaController


class FakeParams:
  def __init__(self):
    self.store: dict[str, str | bool] = {}

  def get(self, key: str, encoding: str | None = None):
    value = self.store.get(key)
    if value is None:
      return None
    if isinstance(value, str):
      return value
    if isinstance(value, bool):
      return "1" if value else "0"
    return str(value)

  def put(self, key: str, value: str) -> None:
    self.store[key] = value

  def get_bool(self, key: str) -> bool:
    value = self.store.get(key)
    if isinstance(value, bool):
      return value
    if isinstance(value, str):
      return value.lower() in ("1", "true", "t", "yes")
    return False

  def put_bool(self, key: str, value: bool) -> None:
    self.store[key] = bool(value)


def build_controller(tja_enabled: bool = True, auto_resume: bool = True) -> EopTjaController:
  params = FakeParams()
  params.put_bool("EOPTJAEnabled", tja_enabled)
  params.put("EOPTJAMaxHoldMinutes", "2")
  cp = SimpleNamespace(brand="brownpanda", autoResumeSng=auto_resume)
  controller = EopTjaController(cp, params)
  controller.params = params  # replace internal Params handle for tests
  return controller


def test_hold_timer_blocks_resume_after_limit() -> None:
  controller = build_controller()

  status = controller.update(enabled=True,
                             cruise_enabled=True,
                             standstill=True,
                             cruise_standstill=True,
                             should_stop=False,
                             brake_pressed=False,
                             gas_pressed=False,
                             v_ego=0.0,
                             now=0.0)
  assert status.resume_command

  status = controller.update(enabled=True,
                             cruise_enabled=True,
                             standstill=True,
                             cruise_standstill=True,
                             should_stop=False,
                             brake_pressed=False,
                             gas_pressed=False,
                             v_ego=0.0,
                             now=200.0)
  assert not status.resume_command
  assert status.resume_required


def test_hold_timer_resets_when_stop_requested() -> None:
  controller = build_controller()

  controller.update(enabled=True,
                    cruise_enabled=True,
                    standstill=True,
                    cruise_standstill=True,
                    should_stop=True,
                    brake_pressed=False,
                    gas_pressed=False,
                    v_ego=0.0,
                    now=0.0)

  status = controller.update(enabled=True,
                             cruise_enabled=True,
                             standstill=True,
                             cruise_standstill=True,
                             should_stop=False,
                             brake_pressed=False,
                             gas_pressed=False,
                             v_ego=0.0,
                             now=20.0)
  assert pytest.approx(status.hold_time_s, abs=1e-3) == 0.0


def test_accel_limit_ramps_and_releases() -> None:
  controller = build_controller()

  start = 10.0
  status = controller.update(enabled=True,
                             cruise_enabled=True,
                             standstill=True,
                             cruise_standstill=True,
                             should_stop=False,
                             brake_pressed=False,
                             gas_pressed=False,
                             v_ego=0.0,
                             now=start)
  assert pytest.approx(status.accel_limit, abs=1e-3) == controller.FAST_RELEASE_MIN
  assert status.fast_resume

  status = controller.update(enabled=True,
                             cruise_enabled=True,
                             standstill=False,
                             cruise_standstill=True,
                             should_stop=False,
                             brake_pressed=False,
                             gas_pressed=False,
                             v_ego=1.0,
                             now=start + 1.0)
  mid_expected = controller.FAST_RELEASE_MIN + 0.5 * (controller.TJA_MAX_ACCEL - controller.FAST_RELEASE_MIN)
  assert pytest.approx(status.accel_limit, abs=1e-3) == mid_expected
  assert status.fast_resume

  status = controller.update(enabled=True,
                             cruise_enabled=True,
                             standstill=False,
                             cruise_standstill=True,
                             should_stop=False,
                             brake_pressed=False,
                             gas_pressed=False,
                             v_ego=2.0,
                             now=start + 2.1)
  assert status.accel_limit is None
  assert not status.fast_resume


def test_disabled_passthrough() -> None:
  controller = build_controller(tja_enabled=False)

  status = controller.update(enabled=True,
                             cruise_enabled=True,
                             standstill=True,
                             cruise_standstill=True,
                             should_stop=False,
                             brake_pressed=False,
                             gas_pressed=False,
                             v_ego=0.0,
                             now=0.0)
  assert status.resume_command
  assert not status.resume_required
  assert not status.active
  assert status.accel_limit is None


def test_gas_pressed_resets_hold_timer() -> None:
  controller = build_controller()
  controller.update(enabled=True,
                    cruise_enabled=True,
                    standstill=True,
                    cruise_standstill=True,
                    should_stop=False,
                    brake_pressed=False,
                    gas_pressed=False,
                    v_ego=0.0,
                    now=0.0)

  _ = controller.update(enabled=True,
                        cruise_enabled=True,
                        standstill=True,
                        cruise_standstill=True,
                        should_stop=False,
                        brake_pressed=False,
                        gas_pressed=False,
                        v_ego=0.0,
                        now=200.0)
  assert controller.status.resume_required

  status = controller.update(enabled=True,
                             cruise_enabled=True,
                             standstill=True,
                             cruise_standstill=True,
                             should_stop=False,
                             brake_pressed=False,
                             gas_pressed=True,
                             v_ego=0.0,
                             now=201.0)
  assert not status.resume_required
  assert status.resume_command
