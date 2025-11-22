import math

import pytest
from cereal import car

from openpilot.selfdrive.car.side_radar_interface import SideRadarInterface


def _word_bytes(val: int) -> bytes:
  return int(val).to_bytes(4, byteorder="little", signed=False)


def test_stream_id_config(monkeypatch):
  monkeypatch.delenv("SIDE_RADAR_LEFT_ID", raising=False)
  sri = SideRadarInterface(car.CarParams.new_message(), None, "left", bus=1)
  assert sri.stream_id == 0x8

  cfg_id = 0x10
  cfg = [(0x200, cfg_id.to_bytes(2, byteorder="big"), 1)]
  sri.update(cfg)
  assert sri.stream_id == cfg_id


def test_parses_single_target(monkeypatch):
  monkeypatch.delenv("SIDE_RADAR_LEFT_ID", raising=False)
  sri = SideRadarInterface(car.CarParams.new_message(), None, "left", bus=1)

  distance_m = 10.0
  velocity_ms = 2.0
  azimuth_deg = 10.0

  words = [
    SideRadarInterface.START_WORD,
    SideRadarInterface.START_WORD,
    1,  # target count
    1000,  # snr * 100 (unused in output)
    int(distance_m * 100),
    int(velocity_ms * 100 + 5000),
    int((azimuth_deg + 90.0) * 100),
    0,  # elevation unused
    SideRadarInterface.END_WORD,
  ]

  packets = [(sri.stream_id, _word_bytes(w), 1) for w in words]
  rd = sri.update(packets)
  assert rd is not None
  assert len(rd.points) == 1
  pt = rd.points[0]

  assert pt.trackId >> 32 == 1  # left side tag
  assert math.isclose(pt.vRel, velocity_ms, rel_tol=1e-3)
  assert math.isclose(pt.dRel, distance_m * math.cos(math.radians(azimuth_deg)), rel_tol=1e-3)
  assert math.isclose(pt.yRel, distance_m * math.sin(math.radians(azimuth_deg)), rel_tol=1e-3)
