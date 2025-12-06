#!/usr/bin/env python3
"""
Ambient microphone daemon.

Samples the default ALSA/PortAudio input device, computes A-weighted sound
pressure levels, and publishes both `rawAudioData` and `soundPressure`
messages so other daemons (soundd, analytics) can react to cabin volume.
"""

from __future__ import annotations

import os
import time
import numpy as np
from functools import cache
import threading

from cereal import messaging
from openpilot.common.realtime import Ratekeeper
from openpilot.common.retry import retry
from openpilot.common.swaglog import cloudlog

RATE = 10
FFT_SAMPLES = 1600  # 100 ms windows @16 kHz
REFERENCE_SPL = 2e-5  # newtons/m^2
SAMPLE_RATE = 16000
SAMPLE_BUFFER = 800  # 50 ms
VOICE_CHUNK_TIMEOUT_S = 1.5  # fall back to direct capture if no webcam audio
USE_VOICE_AUDIO = os.getenv("MICD_USE_VOICE_CHUNKS", "1") != "0"
REQUIRE_VOICE_AUDIO = os.getenv("MICD_REQUIRE_VOICE_CHUNKS", "0") != "0"


@cache
def get_a_weighting_filter():
  freqs = np.fft.fftfreq(FFT_SAMPLES, d=1 / SAMPLE_RATE)
  A = 12194 ** 2 * freqs ** 4 / ((freqs ** 2 + 20.6 ** 2) * (freqs ** 2 + 12194 ** 2) *
                                 np.sqrt((freqs ** 2 + 107.7 ** 2) * (freqs ** 2 + 737.9 ** 2)))
  return A / np.max(A)


def calculate_spl(measurements: np.ndarray) -> tuple[float, float]:
  sound_pressure = float(np.sqrt(np.mean(measurements ** 2)))
  if sound_pressure > 0:
    sound_pressure_level = float(20 * np.log10(sound_pressure / REFERENCE_SPL))
  else:
    sound_pressure_level = 0.0
  return sound_pressure, sound_pressure_level


def apply_a_weighting(measurements: np.ndarray) -> np.ndarray:
  meas_windowed = measurements * np.hanning(len(measurements))
  return np.abs(np.fft.ifft(np.fft.fft(meas_windowed) * get_a_weighting_filter()))


class Mic:
  def __init__(self) -> None:
    self.rk = Ratekeeper(RATE)
    self.pm = messaging.PubMaster(['soundPressure', 'rawAudioData', 'microphoneData'])

    self.measurements = np.empty(0, dtype=np.float32)
    self.sound_pressure = 0.0
    self.sound_pressure_weighted = 0.0
    self.sound_pressure_level_weighted = 0.0

    self.lock = threading.Lock()
    self.last_voice_audio = 0.0

  def update(self) -> None:
    with self.lock:
      sp = self.sound_pressure
      sp_weighted = self.sound_pressure_weighted
      spl_weighted = self.sound_pressure_level_weighted

    msg = messaging.new_message('soundPressure', valid=True)
    msg.soundPressure.soundPressure = float(sp)
    msg.soundPressure.soundPressureWeighted = float(sp_weighted)
    msg.soundPressure.soundPressureWeightedDb = float(spl_weighted)
    self.pm.send('soundPressure', msg)

    self.rk.keep_time()

  def _process_samples(self, samples: np.ndarray, sample_rate: int) -> None:
    """Normalize samples, publish rawAudioData/microphoneData, and update SPL metrics."""
    if samples.size == 0:
      return

    # Flatten and convert to int16 PCM
    if samples.ndim > 1:
      samples = samples[:, 0]
    int16_samples = samples.astype(np.int16, copy=False)
    if samples.dtype != np.int16:
      int16_samples = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16, copy=False)

    # Float32 normalized
    float_samples = int16_samples.astype(np.float32, copy=False) / 32767.0

    # Publish rawAudioData (legacy)
    audio_msg = messaging.new_message('rawAudioData', valid=True)
    audio_msg.rawAudioData.data = int16_samples.tobytes()
    audio_msg.rawAudioData.sampleRate = sample_rate
    self.pm.send('rawAudioData', audio_msg)

    # Publish microphoneData (structured)
    mic_msg = messaging.new_message('microphoneData', valid=True)
    mic = mic_msg.microphoneData
    mic.pcm = int16_samples.tobytes()
    mic.sampleRate = sample_rate
    mic.channels = 1
    mic.timestamp = time.monotonic_ns()
    mic.level = float(np.sqrt(np.mean(np.square(float_samples)))) if float_samples.size else 0.0
    self.pm.send('microphoneData', mic_msg)

    with self.lock:
      self.measurements = np.concatenate((self.measurements, float_samples))

      while self.measurements.size >= FFT_SAMPLES:
        window = self.measurements[:FFT_SAMPLES]
        self.sound_pressure, _ = calculate_spl(window)
        weighted = apply_a_weighting(window)
        self.sound_pressure_weighted, self.sound_pressure_level_weighted = calculate_spl(weighted)
        self.measurements = self.measurements[FFT_SAMPLES:]

  def callback(self, indata, frames, _time, status) -> None:
    if status:
      cloudlog.warning(f"micd stream warning: {status}")

    # indata comes as int16 (configured below); ensure 1-D
    samples = indata[:, 0] if indata.ndim > 1 else indata
    self._process_samples(samples, SAMPLE_RATE)

  @retry(attempts=10, delay=3)
  def get_stream(self, sd):
    sd._terminate()
    sd._initialize()
    return sd.InputStream(channels=1, samplerate=SAMPLE_RATE, dtype='int16',
                          callback=self.callback, blocksize=SAMPLE_BUFFER)

  def run_from_voice_audio(self) -> bool:
    """Consume webcam audio (voiceAudioChunk) to avoid double-opening the mic device."""
    if not USE_VOICE_AUDIO:
      return False

    sm = messaging.SubMaster(['voiceAudioChunk'], conflate=True)
    self.last_voice_audio = time.monotonic()
    cloudlog.info("micd: using voiceAudioChunk as audio source (webcamd)")
    rk = Ratekeeper(RATE)

    while True:
      sm.update(int(1000 / RATE))
      if sm.updated['voiceAudioChunk']:
        vac = sm['voiceAudioChunk']
        pcm = np.frombuffer(vac.chunk, dtype=np.int16)
        if pcm.size == 0:
          continue
        sample_rate = int(vac.sampleRate) if vac.sampleRate else SAMPLE_RATE
        if sample_rate > 0 and sample_rate != SAMPLE_RATE:
          # Resample to 16 kHz for consistent SPL filters
          t_in = np.arange(pcm.size) / sample_rate
          t_out = np.arange(int(pcm.size * SAMPLE_RATE / sample_rate)) / SAMPLE_RATE
          pcm = np.interp(t_out, t_in, pcm).astype(np.int16, copy=False)
          sample_rate = SAMPLE_RATE
        self._process_samples(pcm, sample_rate)
        self.last_voice_audio = time.monotonic()
      elif self.last_voice_audio and (time.monotonic() - self.last_voice_audio) > VOICE_CHUNK_TIMEOUT_S:
        if REQUIRE_VOICE_AUDIO:
          cloudlog.warning("micd: voiceAudioChunk inactive but required; waiting for webcamd to resume")
          self.last_voice_audio = time.monotonic()
        else:
          cloudlog.warning("micd: voiceAudioChunk inactive, falling back to direct ALSA capture")
          return False

      self.update()
      rk.keep_time()

  def micd_thread(self) -> None:
    # Prefer reusing the webcam's audio stream to avoid fighting over the same ALSA device.
    if self.run_from_voice_audio():
      return

    import sounddevice as sd

    with self.get_stream(sd) as stream:
      cloudlog.info(f"micd stream started: samplerate={stream.samplerate} channels={stream.channels} "
                    f"dtype={stream.dtype} device={stream.device}, blocksize={stream.blocksize}")
      while True:
        self.update()


def main() -> None:
  Mic().micd_thread()


if __name__ == "__main__":
  main()
