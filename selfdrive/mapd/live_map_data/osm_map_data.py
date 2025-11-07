from __future__ import annotations

import json
import math

from cereal import log
from openpilot.selfdrive.navd.helpers import Coordinate
from openpilot.common.params import Params

from .base_map_data import BaseMapData


class OsmMapData(BaseMapData):
  """
  Lightweight map data helper that keeps LastGPSPosition updated and republishes
  speed limit info coming from the mapd binary.
  """

  def __init__(self) -> None:
    super().__init__()
    self.params = Params()

  def update_location(self) -> None:
    location = self.sm['liveLocationKalman']
    self.localizer_valid = (location.status == log.LiveLocationKalman.Status.valid) and location.positionGeodetic.valid

    if not self.localizer_valid:
      return

    lat = location.positionGeodetic.value[0]
    lon = location.positionGeodetic.value[1]
    bearing = math.degrees(location.calibratedOrientationNED.value[2])

    coord = Coordinate(lat, lon)
    self.last_position = coord
    self.last_bearing = bearing

    payload = {
      "latitude": coord.latitude,
      "longitude": coord.longitude,
      "bearing": bearing,
    }
    self.mem_params.put("LastGPSPosition", json.dumps(payload))
    self.mem_params.put("LastGPSPositionLLK", json.dumps(payload))
