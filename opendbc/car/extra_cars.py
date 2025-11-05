from dataclasses import dataclass

from opendbc.car import structs, Platforms, ExtraPlatformConfig
from opendbc.car.docs_definitions import ExtraCarDocs, SupportType


# Tesla-only fork - no extra community cars
class CAR(Platforms):
  config: ExtraPlatformConfig
  pass
