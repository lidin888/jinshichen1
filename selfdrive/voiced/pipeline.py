#!/usr/bin/env python3
"""
Audio front-end for voice command capture on RK3588.

Derived from LubanCat SenseVoice preprocessing (ring buffering + CMVN prep),
but implemented in Python so we can run entirely inside webcamd.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Callable, Deque, List, Optional, Tuple

try:
  import webrtcvad  # type: ignore
except ImportError as e:  # pragma: no cover - handled in caller
  webrtcvad = None  # type: ignore
  _vad_import_error = e
else:
  _vad_import_error = None


@dataclass
class VoiceCaptureJob:
  audio_pcm: bytes
  sample_rate: int
  sample_width: int
  channels: int
  start_time: float
  end_time: float
  context: str = "segment"

  @property
  def duration(self) -> float:
    return max(0.0, self.end_time - self.start_time)


class VoicedPipeline:
  """
  Maintains a 10s ring buffer of mono PCM audio, segments speech using VAD,
  and emits VoiceCaptureJob objects with a 1s pre-roll. The default chunk
  size assumes 20ms frames (320 samples @16kHz) which lines up with the
  LubanCat SenseVoice demo.
  """

  def __init__(
      self,
      sample_rate: int,
      sample_width: int,
      channels: int,
      chunk_samples: int,
      on_segment_ready: Optional[Callable[[VoiceCaptureJob], None]] = None,
      max_buffer_duration_s: float = 10.0,
      pre_roll_duration_s: float = 1.0,
      max_segment_duration_s: float = 10.0,
      vad_aggressiveness: int = 2,
      silence_duration_s: float = 0.6,
  ) -> None:
    if _vad_import_error is not None:
      raise ImportError("webrtcvad module is required for VoicedPipeline") from _vad_import_error

    if channels != 1:
      raise ValueError("VoicedPipeline expects mono audio input")
    if sample_width != 2:
      raise ValueError("VoicedPipeline expects 16-bit PCM data")

    self.sample_rate = sample_rate
    self.sample_width = sample_width
    self.channels = channels
    self.chunk_samples = chunk_samples
    self.chunk_duration = chunk_samples / sample_rate
    self.on_segment_ready = on_segment_ready or (lambda job: None)

    self.vad = webrtcvad.Vad(vad_aggressiveness)

    self.max_buffer_chunks = max(1, int(max_buffer_duration_s / self.chunk_duration))
    self.pre_roll_chunks = max(0, int(pre_roll_duration_s / self.chunk_duration))
    self.max_segment_chunks = max(1, int(max_segment_duration_s / self.chunk_duration))
    self.silence_chunks = max(1, int(silence_duration_s / self.chunk_duration))

    self.buffer: Deque[Tuple[float, bytes]] = deque(maxlen=self.max_buffer_chunks)
    self.reset_segment_state()
    self.total_chunks = 0

  def reset_segment_state(self) -> None:
    self.in_speech = False
    self.current_segment: List[Tuple[float, bytes]] = []
    self.silence_run = 0

  def process_chunk(self, chunk: bytes) -> None:
    """Feed PCM data (little-endian int16) into the pipeline."""
    timestamp = self.total_chunks * self.chunk_duration
    self.total_chunks += 1

    self.buffer.append((timestamp, chunk))
    is_voice = self.vad.is_speech(chunk, self.sample_rate)

    if is_voice:
      if not self.in_speech:
        self._start_segment(timestamp)
      self.current_segment.append((timestamp, chunk))
      self.silence_run = 0
    else:
      if self.in_speech:
        self.current_segment.append((timestamp, chunk))
        self.silence_run += 1
        if self._should_finalize():
          self._finalize_segment()

  def flush(self) -> None:
    """Force any active segment to finalize."""
    if self.in_speech and self.current_segment:
      self._finalize_segment()

  def _start_segment(self, current_ts: float) -> None:
    self.in_speech = True
    self.current_segment = []

    if self.pre_roll_chunks > 0:
      # include the last N chunks before speech onset
      pre_roll = list(self.buffer)[-self.pre_roll_chunks - 1:-1]
      for ts, buf in pre_roll:
        self.current_segment.append((ts, buf))

  def _should_finalize(self) -> bool:
    reached_silence = self.silence_run >= self.silence_chunks
    reached_length = len(self.current_segment) >= self.max_segment_chunks
    return reached_silence or reached_length

  def _finalize_segment(self) -> None:
    if not self.current_segment:
      self.reset_segment_state()
      return

    start_ts = self.current_segment[0][0]
    end_ts = self.current_segment[-1][0] + self.chunk_duration
    audio_bytes = b"".join(buf for _, buf in self.current_segment)

    job = VoiceCaptureJob(
      audio_pcm=audio_bytes,
      sample_rate=self.sample_rate,
      sample_width=self.sample_width,
      channels=self.channels,
      start_time=start_ts,
      end_time=end_ts,
    )
    self.on_segment_ready(job)
    self.reset_segment_state()
