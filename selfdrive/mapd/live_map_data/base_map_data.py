from __future__ import annotations

from abc import ABC, abstractmethod
import json

import cereal.messaging as messaging
from openpilot.common.params import Params
from openpilot.selfdrive.navd.helpers import Coordinate

# Reuses the legacy map limit cap from Sunnypilot's implementation
MAX_SPEED_LIMIT = 55.0  # m/s (~200 km/h)


class BaseMapData(ABC):
  """
  Base helper for publishing live map data (speed limits, road name).

  The derived class is responsible for populating the Params entries
  (speed limit, next limit, road name) in whatever way the platform supports.
  """

  def __init__(self) -> None:
    self.params = Params()
    self.mem_params = Params("/dev/shm/params")

    self.sm = messaging.SubMaster(['liveLocationKalman'])
    self.pm = messaging.PubMaster(['liveMapDataSP'])

    self.localizer_valid = False
    self.last_position = None
    self.last_bearing = None

  @abstractmethod
  def update_location(self) -> None:
    """Update GPS position and any Params needed by mapd."""

  def get_current_speed_limit(self) -> float:
    try:
      return float(self.mem_params.get("MapSpeedLimit") or 0.0)
    except Exception:
      return 0.0

  def get_current_road_name(self) -> str:
    try:
      return str(self.mem_params.get("RoadName") or "")
    except Exception:
      return ""

  def get_next_speed_limit_and_distance(self) -> tuple[float, float]:
    next_speed_limit = 0.0
    distance = 0.0
    try:
      next_limit_raw = self.mem_params.get("NextMapSpeedLimit", encoding='utf-8')
      if not next_limit_raw:
        return next_speed_limit, distance
      section = json.loads(next_limit_raw)
      next_speed_limit = float(section.get('speedlimit', 0.0) or 0.0)
      lat = section.get('latitude')
      lon = section.get('longitude')
      if lat is not None and lon is not None and self.last_position is not None:
        distance = self.last_position.distance_to(Coordinate(lat, lon))  # type: ignore[attr-defined]
    except Exception:
      return 0.0, 0.0
    return next_speed_limit, distance

  def publish(self) -> None:
    speed_limit = self.get_current_speed_limit()
    next_speed_limit, next_distance = self.get_next_speed_limit_and_distance()

    msg = messaging.new_message('liveMapDataSP')
    live_map = msg.liveMapDataSP

    live_map.speedLimitValid = bool(MAX_SPEED_LIMIT > speed_limit > 0)
    live_map.speedLimit = speed_limit
    live_map.speedLimitAheadValid = bool(MAX_SPEED_LIMIT > next_speed_limit > 0)
    live_map.speedLimitAhead = next_speed_limit
    live_map.speedLimitAheadDistance = next_distance
    live_map.roadName = self.get_current_road_name()

    self.pm.send('liveMapDataSP', msg)

  def tick(self) -> None:
    self.sm.update(0)
    self.update_location()
    if self.localizer_valid:
      self.publish()
