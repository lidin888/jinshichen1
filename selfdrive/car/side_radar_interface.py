from __future__ import annotations

import os
from typing import List, Optional, Tuple

from cereal import car
from opendbc.car.interfaces import RadarInterfaceBase
from opendbc.car.structs import RadarData


class SideRadarInterface(RadarInterfaceBase):
  """
  Parser for BSD side radars (door-mounted, 500 kbps).

  Packets appear as 32-bit words on the configured bus with the following sequence:
  - 0xFFDDFECB (twice): start sentinel
  - target count (word)
  - Per-target words: SNR*100, range*100 (m), velocity*100+5000 (m/s), azimuth*100-90 (deg), elevation*100-90 (deg)
  - 0xFFDDFEC4: end sentinel

  We decode the stream into RadarData points so downstream consumers (trackd/gridd/predictd)
  can consume side radar obstacles alongside vision tracks.
  """

  START_WORD = 0xFFDDFECB
  END_WORD = 0xFFDDFEC4
  WORDS_PER_TARGET = 5

  def __init__(self, CP: car.CarParams, CP_SP: Optional[car.CarParamsSP], side: str, bus: int):
    super().__init__(CP, CP_SP)
    assert side in ("left", "right")
    self.side = side
    self.bus = bus
    env_id = os.getenv(f"SIDE_RADAR_{side.upper()}_ID")
    self.stream_id = int(env_id, 0) if env_id else 0x8
    self._buffer: List[int] = []
    self._track_seq = 0

  @staticmethod
  def _to_word(data: bytes) -> int:
    # DBC is little-endian for WORD signal
    return int.from_bytes(data[:4].ljust(4, b'\x00'), byteorder="little", signed=False)

  def _parse_targets(self, words: List[int]) -> List[Tuple[int, float, float, float]]:
    # Expect start,start,count then target payload then end
    if len(words) < 4:
      return []

    # Find first start sentinel
    while words and words[0] != self.START_WORD:
      words.pop(0)
    if len(words) < 4:
      return []

    count = words[2]
    expected_len = 3 + count * self.WORDS_PER_TARGET
    if len(words) < expected_len:
      return []

    if len(words) > expected_len and words[expected_len] != self.END_WORD:
      # Misaligned stream; drop upto next start
      self._buffer.clear()
      return []

    targets: List[Tuple[int, float, float, float]] = []
    for idx in range(count):
      base = 3 + idx * self.WORDS_PER_TARGET
      try:
        snr_word, dist_word, vel_word, az_word, _ = words[base:base + self.WORDS_PER_TARGET]
      except ValueError:
        continue

      distance_m = dist_word / 100.0
      velocity = (vel_word - 5000) / 100.0
      azimuth_deg = (az_word / 100.0) - 90.0
      snr_db = snr_word / 100.0

      targets.append((idx, distance_m, velocity, azimuth_deg))

    # Keep trailing words (if any) for next frame
    self._buffer = words[expected_len + 1:] if len(words) > expected_len else []
    return targets

  @staticmethod
  def _polar_to_relative(distance: float, azimuth_deg: float) -> Tuple[float, float]:
    import math

    rad = math.radians(azimuth_deg)
    d_rel = distance * math.cos(rad)
    y_rel = distance * math.sin(rad)
    return d_rel, y_rel

  def update(self, can_packets) -> Optional[RadarData]:
    # can_packets is a flat list of (address, data, bus)
    detections: List[Tuple[int, float, float, float]] = []
    for address, data, src in can_packets:
      if src != self.bus or len(data) < 2:
        continue
      if address == 0x200 and len(data) >= 2:
        # Config message can update stream ID; bytes are big-endian per doc example "00 08"
        configured = int.from_bytes(data[:2], byteorder="big", signed=False)
        if configured > 0:
          self.stream_id = configured
        continue
      if len(data) < 4 or address != self.stream_id:
        continue
      word = self._to_word(data)

      # Sentinel handling
      if word == self.START_WORD and self._buffer and self._buffer[-1] != self.START_WORD:
        self._buffer.clear()
      self._buffer.append(word)

      if word == self.END_WORD:
        detections.extend(self._parse_targets(list(self._buffer)))
        self._buffer.clear()

    if not detections:
      return None

    radar_msg = car.RadarData.new_message()
    radar_msg.errors.canError = False
    radar_msg.errors.radarFault = False
    radar_msg.errors.wrongConfig = False
    radar_msg.errors.radarUnavailableTemporary = False

    points = []
    for idx, distance_m, velocity, azimuth_deg in detections:
      d_rel, y_rel = self._polar_to_relative(distance_m, azimuth_deg)
      rp = car.RadarData.RadarPoint.new_message()
      rp.trackId = (1 if self.side == "left" else 2) << 32 | (self._track_seq & 0xFFFFFFFF)
      rp.dRel = float(d_rel)
      rp.yRel = float(y_rel)
      rp.vRel = float(velocity)
      rp.aRel = 0.0
      rp.yvRel = 0.0
      rp.measured = True
      points.append(rp)
      self._track_seq += 1

    radar_msg.points = points
    return radar_msg
