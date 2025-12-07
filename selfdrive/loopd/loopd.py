#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import cereal.messaging as messaging
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.common.realtime import configure_recorder_process

# RGA now stateless - removed session imports
from openpilot.common.hardware.rk3588.accel import MPPEncoderBackend, MppNotAvailable
from openpilot.system.hardware.hw import Paths
from openpilot.selfdrive.loopd.encode_buffer import EncodePacketBuffer, EncodePacket
from openpilot.selfdrive.loopd.health import RecorderHeartbeat

SERVICE_WIDE = 'recordingWidePackets'
SERVICE_ROAD = 'recordingRoadPackets'


@dataclass
class LoopSegment:
  path: Path
  size: int
  created_ts: float


class LoopSegmentWriter:
  def __init__(self, root: Path, duration_s: float, max_storage_gb: float) -> None:
    self.root = root
    self.duration_ns = int(duration_s * 1e9)
    self.max_bytes = int(max_storage_gb * (1024**3))
    self.root.mkdir(parents=True, exist_ok=True)
    self.current_path: Optional[Path] = None
    self.current_file: Optional[object] = None
    self.segment_start_ns: Optional[int] = None
    self.header_written = False
    self.segments: List[LoopSegment] = self._scan_existing()
    self.last_delete_ts: Optional[float] = None

  def _scan_existing(self) -> List[LoopSegment]:
    segments: List[LoopSegment] = []
    for entry in sorted(self.root.glob('loop_*.h265')):
      try:
        size = entry.stat().st_size
        created = entry.stat().st_mtime
        segments.append(LoopSegment(path=entry, size=size, created_ts=created))
      except OSError:
        continue
    return segments

  def _open_new_segment(self, timestamp_ns: int) -> None:
    self._close_current()
    ts = time.strftime('%Y%m%d-%H%M%S', time.gmtime(timestamp_ns / 1e9))
    path = self.root / f'loop_{ts}.h265'
    cloudlog.info('loopd opening new segment %s', path)
    self.current_file = open(path, 'wb')
    self.current_path = path
    self.segment_start_ns = timestamp_ns
    self.header_written = False
    self.segments.append(LoopSegment(path=path, size=0, created_ts=time.time()))

  def _close_current(self) -> None:
    if self.current_file:
      self.current_file.flush()
      self.current_file.close()
      self.current_file = None
      self.current_path = None
      self.segment_start_ns = None
      self.header_written = False
      if self.segments:
        last = self.segments[-1]
        try:
          last.size = last.path.stat().st_size
        except OSError:
          pass

  def append(self, packet: EncodePacket) -> None:
    if self.current_file is None:
      self._open_new_segment(packet.timestamp_eof_ns)
    assert self.current_file is not None
    if self.segment_start_ns is None:
      self.segment_start_ns = packet.timestamp_eof_ns
    duration = packet.timestamp_eof_ns - self.segment_start_ns
    if duration >= self.duration_ns and packet.keyframe:
      self._open_new_segment(packet.timestamp_eof_ns)
    if packet.header:
      self.current_file.write(packet.header)
    if packet.data:
      self.current_file.write(packet.data)
    if self.segments:
      try:
        self.segments[-1].size = self.current_path.stat().st_size if self.current_path else self.segments[-1].size
      except OSError:
        pass
    self._enforce_storage_limit()

  def _enforce_storage_limit(self) -> None:
    total = sum(seg.size for seg in self.segments)
    while total > self.max_bytes and len(self.segments) > 1:
      oldest = self.segments.pop(0)
      try:
        os.remove(oldest.path)
        cloudlog.info('loopd deleted old segment %s to free space', oldest.path)
        self.last_delete_ts = time.monotonic()
      except OSError:
        pass
      total = sum(seg.size for seg in self.segments)

  def shutdown(self) -> None:
    self._close_current()

  def storage_usage_bytes(self) -> int:
    total = 0
    for seg in self.segments:
      if seg.path.exists():
        try:
          seg.size = seg.path.stat().st_size
        except OSError:
          pass
      total += seg.size
    return total

  def segment_count(self) -> int:
    return len(self.segments)

  def last_deletion_age(self) -> float:
    if self.last_delete_ts is None:
      return -1.0
    return max(0.0, time.monotonic() - self.last_delete_ts)


class LoopDaemon:
  def __init__(self) -> None:
    self.params = Params()
    self.sm = messaging.SubMaster([SERVICE_WIDE, SERVICE_ROAD])
    self.packet_buffer = EncodePacketBuffer()
    self.active_service = SERVICE_WIDE
    self.last_packet_ts = 0
    self.last_packet_monotonic = 0.0
    duration = self._get_float_param('LoopdSegmentSeconds', 120.0)
    max_gb = self._get_float_param('LoopdMaxSizeGB', 5.0)
    loop_root = Path(Paths.external_record_root()) / 'loopd'
    self.writer = LoopSegmentWriter(loop_root, duration_s=duration, max_storage_gb=max_gb)
    self.pm = messaging.PubMaster(['loopdState'])
    self.last_state_time = 0.0
    self.recorders_enabled = self.params.get_bool('RecordersEnabled')
    self.encoder_backend = MPPEncoderBackend()
    self.encoder_session: object | None = None  # MPP not yet implemented
    self.encoder_fps = int(self._get_float_param('LoopdEncoderFps', 20.0))
    self.encoder_bitrate = int(self._get_float_param('LoopdEncoderBitrate', 8_000_000))
    self.encoder_gop = int(self._get_float_param('LoopdEncoderGopFrames', max(1, self.encoder_fps * 2)))
    self.mpp_warned = False
    self.heartbeat = RecorderHeartbeat("loopd")
    cloudlog.info('loopd initialized (segment %.0fs, max %.1f GB)', duration, max_gb)

  def _get_float_param(self, key: str, default: float) -> float:
    try:
      val = self.params.get(key)
      return float(val) if val is not None else default
    except Exception:
      return default

  def run(self) -> None:
    try:
      while True:
        self.sm.update(100)
        packet_msg = None
        if self.sm.updated[self.active_service]:
          packet_msg = self.sm[self.active_service]
        elif self.active_service == SERVICE_WIDE and self.sm.updated[SERVICE_ROAD]:
          packet_msg = self.sm[SERVICE_ROAD]
          self.active_service = SERVICE_ROAD
          cloudlog.warning('loopd falling back to road stream (wide unavailable)')
        elif self.active_service == SERVICE_ROAD and self.sm.updated[SERVICE_WIDE]:
          packet_msg = self.sm[SERVICE_WIDE]
          self.active_service = SERVICE_WIDE
          cloudlog.info('loopd switched back to wide stream')
        if packet_msg is None:
          time.sleep(0.01)
          continue
        self._ensure_encoder_config(packet_msg)
        packet = EncodePacketBuffer.packet_from_msg(packet_msg)
        self.writer.append(packet)
        self.last_packet_ts = packet.timestamp_eof_ns
        self.last_packet_monotonic = time.monotonic()
        self._maybe_publish_state()
    except KeyboardInterrupt:
      pass
    finally:
      self.writer.shutdown()
      self._release_encoder()

  def _maybe_publish_state(self) -> None:
    now = time.monotonic()
    if now - self.last_state_time < 1.0:
      return
    self.last_state_time = now
    msg = messaging.new_message('loopdState')
    state = msg.loopdState
    enabled = self.params.get_bool('RecordersEnabled') and self.params.get_bool('ExternalStoragePresent')
    state.enabled = enabled
    state.recording = self.writer.current_path is not None
    state.activeStream = self.active_service
    state.currentSegment = str(self.writer.current_path) if self.writer.current_path else ""
    if self.writer.segment_start_ns and self.last_packet_ts:
      state.segmentAgeSec = max(0.0, (self.last_packet_ts - self.writer.segment_start_ns) / 1e9)
    else:
      state.segmentAgeSec = 0.0
    usage_bytes = self.writer.storage_usage_bytes()
    state.storageUsageGb = usage_bytes / (1024**3)
    state.storageCapGb = self.writer.max_bytes / (1024**3)
    state.error = "" if enabled else "Recording disabled"
    state.segmentCount = min(65535, self.writer.segment_count())
    state.lastDeletionAgoSec = self.writer.last_deletion_age()
    state.packetLagSec = max(0.0, now - self.last_packet_monotonic) if self.last_packet_monotonic > 0 else -1.0
    self.pm.send('loopdState', msg)
    self.heartbeat.publish(
      recording=state.recording,
      packet_lag=state.packetLagSec,
      stream=state.activeStream,
      error=state.error,
      storage_ok=enabled,
    )

  def _ensure_encoder_config(self, packet_msg) -> None:
    if self.encoder_session is not None:
      return
    if not self.encoder_backend.available:
      if not self.mpp_warned:
        cloudlog.warning('loopd: MPP encoder pool unavailable, continuing without reservation')
        self.mpp_warned = True
      return
    width = int(getattr(packet_msg, 'width', 0) or 0)
    height = int(getattr(packet_msg, 'height', 0) or 0)
    if width <= 0 or height <= 0:
      return
    framerate = max(1, self.encoder_fps)
    bitrate = max(1_000_000, self.encoder_bitrate)
    gop = max(1, self.encoder_gop)
    try:
      self.encoder_session = self.encoder_backend.open(
        width=width,
        height=height,
        framerate=framerate,
        bitrate=bitrate,
        codec="h264",
        gop=gop,
        reservation_only=True,
      )
      reservation = self.encoder_session.metadata.get("reservation")
      encoder_id = reservation.encoder_id if reservation is not None else -1
      cloudlog.info('loopd reserved MPP encoder handle %s (%dx%d@%dfps)', encoder_id, width, height, framerate)
    except MppNotAvailable:
      if not self.mpp_warned:
        cloudlog.warning('loopd failed to reserve MPP encoder handle')
        self.mpp_warned = True
    except Exception:
      if not self.mpp_warned:
        cloudlog.exception('loopd failed to reserve MPP encoder handle due to unexpected error')
        self.mpp_warned = True

  def _release_encoder(self) -> None:
    if self.encoder_session is not None:
      self.encoder_backend.close(self.encoder_session)
      self.encoder_session = None


def main() -> None:
  configure_recorder_process(priority=1)
  daemon = LoopDaemon()
  daemon.run()


if __name__ == '__main__':
  main()
