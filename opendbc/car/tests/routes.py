from typing import NamedTuple

from opendbc.car.tesla.values import CAR as TESLA
from opendbc.car.values import Platform

# Tesla-only fork - no test routes configured yet
non_tested_cars = [
  TESLA.TESLA_MODEL_3,
  TESLA.TESLA_MODEL_Y,
  TESLA.TESLA_MODEL_X,
]


class RouteInfo(NamedTuple):
  route: str
  segment: int
  platform: Platform


routes: list[RouteInfo] = [
  # TODO: Add Tesla test routes when available
]
