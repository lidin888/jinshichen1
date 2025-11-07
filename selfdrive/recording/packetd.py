#!/usr/bin/env python3
"""Bridge process that subscribes to encoder streams once and republishes
filtered packets for recorders (loopd/crashd/snapd)."""

from __future__ import annotations

import time

import cereal.messaging as messaging
from openpilot.common.swaglog import cloudlog
from openpilot.common.realtime import configure_recorder_process

ROAD_ENCODE_SERVICE = 'roadEncodeData'
WIDE_ENCODE_SERVICE = 'wideRoadEncodeData'
UI_ENCODE_SERVICE = 'uiEncodeData'
PUB_ROAD = 'recordingRoadPackets'
PUB_WIDE = 'recordingWidePackets'
PUB_UI = 'recordingUiPackets'


class PacketBridge:
  def __init__(self) -> None:
    self.sm = messaging.SubMaster([ROAD_ENCODE_SERVICE, WIDE_ENCODE_SERVICE, UI_ENCODE_SERVICE])
    self.pm = messaging.PubMaster([PUB_ROAD, PUB_WIDE, PUB_UI])

  def run(self) -> None:
    cloudlog.info("packetd started (bridging road/wide encode streams)")
    configure_recorder_process(priority=1)
    while True:
      self.sm.update(0)
      if self.sm.updated[ROAD_ENCODE_SERVICE]:
        road_pkt = self.sm.data[ROAD_ENCODE_SERVICE]
        self.pm.send(PUB_ROAD, road_pkt)
      if self.sm.updated[WIDE_ENCODE_SERVICE]:
        self.pm.send(PUB_WIDE, self.sm.data[WIDE_ENCODE_SERVICE])
      if self.sm.updated[UI_ENCODE_SERVICE]:
        self.pm.send(PUB_UI, self.sm.data[UI_ENCODE_SERVICE])
      elif not self.sm.alive[UI_ENCODE_SERVICE] and self.sm.updated[ROAD_ENCODE_SERVICE]:
        # Fallback to road stream if annotated feed is unavailable
        self.pm.send(PUB_UI, self.sm.data[ROAD_ENCODE_SERVICE])
      time.sleep(0.001)


def main() -> None:
  try:
    bridge = PacketBridge()
    bridge.run()
  except KeyboardInterrupt:
    pass


if __name__ == "__main__":
  main()
