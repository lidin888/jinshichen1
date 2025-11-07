from __future__ import annotations

import json
import time

import pytest

from selfdrive.controls.lib.eop_mtsc_controller import EopMtscController


class FakeParams:
  def __init__(self):
    self.store: dict[str, object] = {}

  def get(self, key: str, encoding: str | None = None):
    value = self.store.get(key)
    if value is None:
      return None
    if encoding is not None and isinstance(value, str):
      return value
    return value

  def put(self, key: str, value) -> None:
    self.store[key] = value

  def get_bool(self, key: str) -> bool:
    value = self.store.get(key)
    if isinstance(value, bool):
      return value
    if isinstance(value, str):
      return value.lower() in ("1", "true", "t", "yes")
    if isinstance(value, int):
      return value != 0
    return False

  def put_bool(self, key: str, value: bool) -> None:
    self.store[key] = bool(value)


@pytest.fixture
def controller() -> EopMtscController:
  params = FakeParams()
  params.put_bool("EOPMTSCEnabled", True)
  ctrl = EopMtscController(params=params)
  ctrl.mem_params = params  # type: ignore[assignment]
  return ctrl


def test_nav_gate_blocks_turn(controller: EopMtscController) -> None:
  gate_payload = json.dumps({"active": True, "blocked": True, "updatedAt": time.time()})
  controller.mem_params.put(controller.NAV_GATE_PARAM, gate_payload)
  controller.v_target = 15.0
  controller.v_cruise = 25.0
  controller._update_nav_gate_state()
  assert not controller._should_start_turn(), "Blocked nav gate should veto MTSC turn"

  gate_payload = json.dumps({"active": True, "blocked": False, "updatedAt": time.time()})
  controller.mem_params.put(controller.NAV_GATE_PARAM, gate_payload)
  controller._update_nav_gate_state()
  assert controller._should_start_turn(), "Cleared nav gate should allow MTSC turn"


def test_map_target_velocities_stale_guard(controller: EopMtscController) -> None:
  sample = json.dumps([{"latitude": 0.0, "longitude": 0.0, "velocity": 8.0}])
  controller.mem_params.put("MapTargetVelocities", sample)
  controller._last_mapd_raw = sample
  controller._last_mapd_time = time.monotonic() - controller.MAP_DATA_STALE_S - 0.1
  assert controller._get_target_velocities() == [], "Stale map data should be ignored"

  fresh = json.dumps([{"latitude": 0.0, "longitude": 0.0, "velocity": 6.0}])
  controller.mem_params.put("MapTargetVelocities", fresh)
  values = controller._get_target_velocities()
  assert values and values[0]["velocity"] == 6.0


def test_target_exists_in_forward_detection(controller: EopMtscController) -> None:
  forward_points = [
    {"latitude": 1.0, "longitude": 2.0, "velocity": 5.0},
    {"latitude": 2.0, "longitude": 3.0, "velocity": 4.0},
  ]
  controller.target_lat = 1.0
  controller.target_lon = 2.0
  assert controller._target_exists_in_forward(forward_points, v_ego=3.0)

  controller.target_lat = 9.0
  controller.target_lon = 9.0
  assert not controller._target_exists_in_forward(forward_points, v_ego=3.0)
