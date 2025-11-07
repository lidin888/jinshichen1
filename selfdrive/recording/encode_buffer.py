from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Deque, Iterable, List, Optional

V4L2_BUF_FLAG_KEYFRAME = 8


@dataclass
class EncodePacket:
  timestamp_eof_ns: int
  data: bytes
  header: bytes
  keyframe: bool


class EncodePacketBuffer:
  """
  Maintains a rolling window of encoded camera packets (HEVC/H264) so recorders
  can snapshot the last N seconds without re-encoding. Designed to sit on little
  cores so the ADAS big cores remain free.
  """

  def __init__(self, max_duration_s: float = 60.0):
    self.max_duration_ns = int(max_duration_s * 1e9)
    self.buffer: Deque[EncodePacket] = deque()

  @staticmethod
  def packet_from_msg(msg) -> EncodePacket:
    idx = msg.idx
    data = bytes(msg.data) if msg.data is not None else b""
    header = bytes(msg.header) if msg.header is not None else b""
    keyframe = bool(idx.flags & V4L2_BUF_FLAG_KEYFRAME)
    return EncodePacket(
      timestamp_eof_ns=idx.timestampEof,
      data=data,
      header=header,
      keyframe=keyframe,
    )

  def append(self, msg) -> EncodePacket:
    """
    Append a packet from a cereal EncodeData message and prune stale entries.
    Returns the EncodePacket for convenient reuse (e.g. post-trigger buffers).
    """
    packet = self.packet_from_msg(msg)
    self.buffer.append(packet)
    self._prune(packet.timestamp_eof_ns)
    return packet

  def _prune(self, latest_timestamp_ns: int) -> None:
    while self.buffer and latest_timestamp_ns - self.buffer[0].timestamp_eof_ns > self.max_duration_ns:
      self.buffer.popleft()

  def snapshot(self) -> List[EncodePacket]:
    """
    Returns a shallow copy of the current packet window.
    """
    return list(self.buffer)

  @staticmethod
  def write_clip(packets: Iterable[EncodePacket], output_path: Path) -> None:
    """
    Writes the provided packets to disk in raw elementary stream form (e.g., .h265).
    Headers (SPS/PPS) are written whenever present to keep downstream muxing simple.
    """
    with output_path.open("wb") as f:
      for packet in packets:
        if packet.header:
          f.write(packet.header)
        if packet.data:
          f.write(packet.data)
