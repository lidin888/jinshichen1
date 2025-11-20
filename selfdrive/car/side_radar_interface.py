from __future__ import annotations

from typing import Optional

from cereal import car
from opendbc.car.interfaces import RadarInterfaceBase
from opendbc.car.structs import RadarData


class SideRadarInterface(RadarInterfaceBase):
  """
  Placeholder side radar interface (ARS408-like 77 GHz).
  Exposes a radar data stub so downstream consumers can subscribe to left/right side radar outputs.
  """

  def __init__(self, CP: car.CarParams, CP_SP: car.CarParamsSP, side: str):
    super().__init__(CP, CP_SP)
    assert side in ("left", "right")
    self.side = side

  def update(self, can_packets) -> Optional[RadarData]:
    self.frame += 1
    # Placeholder: emit empty RadarData at 20 Hz
    if (self.frame % 5) == 0:
      return car.RadarData.new_message()
    return None
