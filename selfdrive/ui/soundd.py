#!/usr/bin/env python3
"""Audible alert player (platform-aware).

Alerts are rendered through PortAudio/ALSA. Default sink selection uses the
platform registry (e.g., I2S0/MAX98357 on RK3588). Override via
``AUDIO_DEVICE`` (ALSA/PortAudio name) if needed.
"""

from __future__ import annotations

import os
import time
import wave
from typing import Optional

import numpy as np

from cereal import car, messaging
from common.platform.registry import get_platform
from openpilot.common.basedir import BASEDIR
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper
from openpilot.common.retry import retry
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.controls.lib.eop_buzzer_controller import EopBuzzerController
from openpilot.system import micd


SAMPLE_RATE = 48_000
SAMPLE_BUFFER = 4096  # ≈100 ms
MAX_VOLUME = 1.0
DEFAULT_VOLUME_PERCENT = 70
SELFDRIVE_STATE_TIMEOUT = 5.0  # seconds
MIN_DYNAMIC_GAIN = 0.3
AMBIENT_DB = 30.0
DB_SCALE = 30.0
FILTER_DT = 1.0 / (micd.SAMPLE_RATE / micd.FFT_SAMPLES)

PARAM_AUDIBLE_MODE = "EOPDeviceAudibleAlertMode"
PARAM_POLL_S = 1.0

AudibleAlert = car.CarControl.HUDControl.AudibleAlert

sound_list: dict[int, tuple[str, Optional[int], float]] = {
  AudibleAlert.engage: ("engage.wav", 1, MAX_VOLUME),
  AudibleAlert.disengage: ("disengage.wav", 1, MAX_VOLUME),
  AudibleAlert.refuse: ("refuse.wav", 1, MAX_VOLUME),
  AudibleAlert.prompt: ("prompt.wav", 1, MAX_VOLUME),
  AudibleAlert.promptRepeat: ("prompt.wav", None, MAX_VOLUME),
  AudibleAlert.warningSoft: ("warning_soft.wav", None, MAX_VOLUME),
  AudibleAlert.warningImmediate: ("warning_immediate.wav", None, MAX_VOLUME),
}


def _auto_detect_audio_device() -> Optional[int]:
  """Pick an I2S/MAX983-style output device if present."""
  platform = get_platform()
  try:
    import sounddevice as sd
  except Exception as e:
    cloudlog.info(f"soundd: sounddevice unavailable for auto-detect: {e}")
    return None

  try:
    devices = sd.query_devices()
  except Exception as e:
    cloudlog.warning(f"soundd: unable to query audio devices: {e}")
    return None

  hints = getattr(platform.audio, "default_sink_hints", ("i2s0", "max98357", "rockchip-i2s"))
  for idx, dev in enumerate(devices):
    try:
      name = str(dev.get('name', '')).lower()
      outputs = dev.get('max_output_channels', 0)
      if outputs and outputs > 0 and any(h in name for h in hints):
        cloudlog.info(f"soundd auto-selected audio device index {idx} ({name})")
        return idx
    except Exception:
      continue

  cloudlog.info("soundd: no matching I2S/MAX983 output found via auto-detect; using default device")
  return None


def check_selfdrive_timeout_alert(sm: messaging.SubMaster) -> bool:
  """If ``selfdriveState`` times out while enabled, force a loud alert."""
  last = sm.recv_time['selfdriveState']
  missing = time.monotonic() - last
  if missing > SELFDRIVE_STATE_TIMEOUT:
    if sm['selfdriveState'].enabled and (missing - SELFDRIVE_STATE_TIMEOUT) < 10:
      return True
  return False


class Soundd:
  def __init__(self) -> None:
    self.params = Params()
    self.audio_device = self._resolve_audio_device()

    self.buzzer = EopBuzzerController(False)
    self.load_sounds()

    self.current_alert = AudibleAlert.none
    self.current_sound_frame = 0

    self.selfdrive_timeout_alert = False
    self.base_volume = DEFAULT_VOLUME_PERCENT / 100.0
    self.dynamic_volume = 1.0
    self.spl_filter_weighted = FirstOrderFilter(0.0, 2.5, FILTER_DT, initialized=False)

    self._device_audible_alert_mode = 0
    self._last_param_check = 0.0
    self._refresh_params(force=True)

  def _resolve_audio_device(self) -> Optional[str | int]:
    # Prefer platform default; allow override
    device = os.getenv("AUDIO_DEVICE")
    if device:
      trimmed = device.strip()
      if trimmed.lower() in {"", "auto", "default"}:
        return None
      cloudlog.info(f"soundd forcing audio device '{trimmed}'")
      return trimmed
    auto = _auto_detect_audio_device()
    if auto is not None:
      return auto
    return None

  def _refresh_params(self, *, force: bool = False) -> None:
    now = time.monotonic()
    if not force and (now - self._last_param_check) < PARAM_POLL_S:
      return
    self._last_param_check = now

    try:
      raw = self.params.get(PARAM_AUDIBLE_MODE)
      self._device_audible_alert_mode = int(raw) if raw is not None else 0
    except Exception:
      self._device_audible_alert_mode = 0

    try:
      self.buzzer.set_enabled(self.params.get_bool("EOPDeviceBeep"))
    except Exception:
      self.buzzer.set_enabled(False)

    try:
      raw_volume = self.params.get("EOPAlertVolumePercent")
      if raw_volume:
        percent = int(raw_volume.decode() if isinstance(raw_volume, (bytes, bytearray)) else raw_volume)
        percent = max(0, min(percent, 100))
        self.base_volume = (percent / 100.0) * MAX_VOLUME
      else:
        self.base_volume = DEFAULT_VOLUME_PERCENT / 100.0
        self.params.put("EPAlertVolumePercent", str(DEFAULT_VOLUME_PERCENT))
    except Exception as e:
      cloudlog.warning(f"Failed to read EOPAlertVolumePercent: {e}")
      self.base_volume = DEFAULT_VOLUME_PERCENT / 100.0

  def load_sounds(self) -> None:
    self.loaded_sounds: dict[int, np.ndarray] = {}

    for sound, (filename, _, _) in sound_list.items():
      path = os.path.join(BASEDIR, "selfdrive", "assets", "sounds", filename)
      with wave.open(path, 'r') as wavefile:
        assert wavefile.getnchannels() == 1
        assert wavefile.getsampwidth() == 2
        assert wavefile.getframerate() == SAMPLE_RATE

        length = wavefile.getnframes()
        pcm = wavefile.readframes(length)
        self.loaded_sounds[sound] = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / (2**15)

  def get_sound_data(self, frames: int) -> np.ndarray:
    ret = np.zeros(frames, dtype=np.float32)

    if self.current_alert != AudibleAlert.none:
      num_loops = sound_list[self.current_alert][1]
      sound_data = self.loaded_sounds[self.current_alert]
      written_frames = 0

      current_sound_frame = self.current_sound_frame % len(sound_data)
      loops = self.current_sound_frame // len(sound_data)

      while written_frames < frames and (num_loops is None or loops < num_loops):
        available_frames = sound_data.shape[0] - current_sound_frame
        frames_to_write = min(available_frames, frames - written_frames)
        ret[written_frames : written_frames + frames_to_write] = sound_data[current_sound_frame : current_sound_frame + frames_to_write]
        written_frames += frames_to_write
        self.current_sound_frame += frames_to_write
        current_sound_frame = self.current_sound_frame % len(sound_data)
        loops = self.current_sound_frame // len(sound_data)

        if frames_to_write == available_frames and current_sound_frame == 0 and num_loops is not None and loops >= num_loops:
          break

      volume = self.base_volume * self.dynamic_volume
      if self._device_audible_alert_mode == 2 or (self._device_audible_alert_mode == 1 and self.current_alert in (AudibleAlert.engage, AudibleAlert.disengage)):
        volume = 0.0

    else:
      volume = 0.0

    return ret * volume

  def calculate_dynamic_gain(self, weighted_db: float) -> float:
    gain = ((weighted_db - AMBIENT_DB) / DB_SCALE) * (1.0 - MIN_DYNAMIC_GAIN) + MIN_DYNAMIC_GAIN
    return float(np.clip(gain, MIN_DYNAMIC_GAIN, 1.0))

  def callback(self, data_out: np.ndarray, frames: int, _time, status) -> None:
    if status:
      cloudlog.warning(f"soundd stream over/underflow: {status}")
    data_out[:frames, 0] = self.get_sound_data(frames)

  def update_alert(self, new_alert: int) -> None:
    current_alert_played_once = self.current_alert == AudibleAlert.none
    if not current_alert_played_once and self.current_alert in self.loaded_sounds:
      current_alert_played_once = self.current_sound_frame > len(self.loaded_sounds[self.current_alert])
    if self.current_alert != new_alert and (new_alert != AudibleAlert.none or current_alert_played_once):
      self.current_alert = new_alert
      self.current_sound_frame = 0
      self.buzzer.handle_alert(new_alert)

  def get_audible_alert(self, sm: messaging.SubMaster) -> None:
    if sm.updated['selfdriveState']:
      new_alert = sm['selfdriveState'].alertSound.raw
      self.update_alert(new_alert)
    elif check_selfdrive_timeout_alert(sm):
      self.update_alert(AudibleAlert.warningImmediate)
      self.selfdrive_timeout_alert = True
    elif self.selfdrive_timeout_alert:
      self.update_alert(AudibleAlert.none)
      self.selfdrive_timeout_alert = False

  @retry(attempts=7, delay=3)
  def get_stream(self, sd):
    sd._terminate()
    sd._initialize()
    return sd.OutputStream(
      channels=1,
      samplerate=SAMPLE_RATE,
      callback=self.callback,
      blocksize=SAMPLE_BUFFER,
      dtype='float32',
      device=self.audio_device,
    )

  def soundd_thread(self) -> None:
    import sounddevice as sd

    sm = messaging.SubMaster(['selfdriveState', 'soundPressure'])

    with self.get_stream(sd) as stream:
      rk = Ratekeeper(20)
      cloudlog.info(
        f"soundd stream started: samplerate={stream.samplerate} channels={stream.channels} "
        f"dtype={stream.dtype} device={stream.device} blocksize={stream.blocksize}"
      )

      while True:
        sm.update(0)
        self._refresh_params()

        if sm.updated.get('soundPressure') and self.current_alert == AudibleAlert.none:
          weighted_db = float(sm['soundPressure'].soundPressureWeightedDb)
          if np.isfinite(weighted_db):
            self.spl_filter_weighted.update(weighted_db)
            self.dynamic_volume = self.calculate_dynamic_gain(float(self.spl_filter_weighted.x))

        self.get_audible_alert(sm)
        rk.keep_time()
        assert stream.active


def main() -> None:
  Soundd().soundd_thread()


if __name__ == "__main__":
  main()
