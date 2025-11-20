#!/usr/bin/env python3
"""
Ambient microphone daemon.

Samples the default ALSA/PortAudio input device, computes A-weighted sound
pressure levels, and publishes both `rawAudioData` and `soundPressure`
messages so other daemons (soundd, analytics) can react to cabin volume.
"""

from __future__ import annotations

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
    self.pm = messaging.PubMaster(['soundPressure', 'rawAudioData'])

    self.measurements = np.empty(0, dtype=np.float32)
    self.sound_pressure = 0.0
    self.sound_pressure_weighted = 0.0
    self.sound_pressure_level_weighted = 0.0

    self.lock = threading.Lock()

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

  def callback(self, indata, frames, _time, status) -> None:
    if status:
      cloudlog.warning(f"micd stream warning: {status}")

    audio_msg = messaging.new_message('rawAudioData', valid=True)
    audio_data_int16 = (indata[:, 0] * 32767).astype(np.int16)
    audio_msg.rawAudioData.data = audio_data_int16.tobytes()
    audio_msg.rawAudioData.sampleRate = SAMPLE_RATE
    self.pm.send('rawAudioData', audio_msg)

    with self.lock:
      self.measurements = np.concatenate((self.measurements, indata[:, 0]))

      while self.measurements.size >= FFT_SAMPLES:
        samples = self.measurements[:FFT_SAMPLES]
        self.sound_pressure, _ = calculate_spl(samples)
        weighted = apply_a_weighting(samples)
        self.sound_pressure_weighted, self.sound_pressure_level_weighted = calculate_spl(weighted)
        self.measurements = self.measurements[FFT_SAMPLES:]

  @retry(attempts=10, delay=3)
  def get_stream(self, sd):
    sd._terminate()
    sd._initialize()
    return sd.InputStream(channels=1, samplerate=SAMPLE_RATE,
                          callback=self.callback, blocksize=SAMPLE_BUFFER)

  def micd_thread(self) -> None:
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
