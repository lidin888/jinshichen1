from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

import numpy as np

import cereal.messaging as messaging
from openpilot.common.swaglog import cloudlog
from system import micd


@dataclass
class SoundPressureEstimate:
  sound_pressure: float = 0.0
  sound_pressure_weighted: float = 0.0
  sound_pressure_level_weighted: float = 0.0


class MicAnalyzer:
  """Replicates the sound-pressure reporting from `system.micd` using audio
  chunks sourced from `webcamd`/`voiced`.
  """

  def __init__(self, pm: messaging.PubMaster, sample_rate: int = micd.SAMPLE_RATE) -> None:
    self.pm = pm
    self.sample_rate = sample_rate
    self.measurements = np.empty(0, dtype=np.float32)
    self.estimate = SoundPressureEstimate()
    self.last_publish_ts = time.monotonic()

  def process_chunk(self, chunk: bytes) -> None:
    if not chunk:
      return

    # Broadcast raw audio (mirrors micd)
    raw_msg = messaging.new_message('rawAudioData', valid=True)
    raw_msg.rawAudioData.data = chunk
    raw_msg.rawAudioData.sampleRate = self.sample_rate
    self.pm.send('rawAudioData', raw_msg)

    pcm = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) / 32768.0
    self.measurements = np.concatenate((self.measurements, pcm))

    while self.measurements.size >= micd.FFT_SAMPLES:
      window = self.measurements[:micd.FFT_SAMPLES]
      self.measurements = self.measurements[micd.FFT_SAMPLES:]

      sp, _ = micd.calculate_spl(window)
      weighted = micd.apply_a_weighting(window)
      sp_weighted, sp_level_weighted = micd.calculate_spl(weighted)

      self.estimate = SoundPressureEstimate(
        sound_pressure=float(sp),
        sound_pressure_weighted=float(sp_weighted),
        sound_pressure_level_weighted=float(sp_level_weighted),
      )

    now = time.monotonic()
    if (now - self.last_publish_ts) >= 1.0 / micd.RATE:
      self._publish_sound_pressure()
      self.last_publish_ts = now

  def _publish_sound_pressure(self) -> None:
    msg = messaging.new_message('soundPressure', valid=True)
    msg.soundPressure.soundPressure = self.estimate.sound_pressure
    msg.soundPressure.soundPressureWeighted = self.estimate.sound_pressure_weighted
    msg.soundPressure.soundPressureWeightedDb = self.estimate.sound_pressure_level_weighted
    self.pm.send('soundPressure', msg)
