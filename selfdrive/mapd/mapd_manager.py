#!/usr/bin/env python3
"""
Mapd manager process for EnhancedOpenPilot.

Responsibilities:
 - Keep LastGPSPosition updated in shared params for the mapd binary
 - Publish liveMapDataSP messages (speed limits, upcoming changes, road name)
"""

from openpilot.common.realtime import Ratekeeper, config_realtime_process
from openpilot.common.swaglog import cloudlog
from selfdrive.mapd.live_map_data.osm_map_data import OsmMapData


def main() -> None:
  config_realtime_process([0, 1, 2, 3], 5)

  map_data = OsmMapData()
  rk = Ratekeeper(1.0, print_delay_threshold=None)

  cloudlog.info("mapd_manager: starting live map data publisher")

  while True:
    try:
      map_data.tick()
    except Exception:
      cloudlog.exception("mapd_manager tick error")
    rk.keep_time()


if __name__ == "__main__":
  main()
