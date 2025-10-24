import asyncio
import io
import logging
import os
from contextlib import suppress
from typing import Optional

import aiortc
import av
import numpy as np
import pyaudio

from cereal import messaging


logger = logging.getLogger("webrtcd.audio")


class AudioInputStreamTrack(aiortc.mediastreams.AudioStreamTrack):
  PYAUDIO_TO_AV_FORMAT_MAP = {
      pyaudio.paUInt8: 'u8',
      pyaudio.paInt16: 's16',
      pyaudio.paInt24: 's24',
      pyaudio.paInt32: 's32',
      pyaudio.paFloat32: 'flt',
  }
  PYAUDIO_TO_NUMPY_DTYPE = {
      pyaudio.paUInt8: np.uint8,
      pyaudio.paInt16: np.int16,
      pyaudio.paInt24: np.int32,
      pyaudio.paInt32: np.int32,
      pyaudio.paFloat32: np.float32,
  }

  @classmethod
  def create_if_available(cls,
                          audio_format: int = pyaudio.paInt16,
                          rate: int = 16000,
                          channels: int = 1,
                          packet_time: float = 0.020,
                          preferred_device: Optional[str] = None):
    device_index = cls._select_device_index(preferred_device)
    if device_index is None:
      logger.warning("No audio input device available, skipping outbound audio stream")
      return None

    try:
      return cls(audio_format=audio_format,
                 rate=rate,
                 channels=channels,
                 packet_time=packet_time,
                 device_index=device_index)
    except OSError as err:
      logger.warning("Unable to initialize audio input device (%s): %s", device_index, err)
    except Exception:
      logger.exception("Unexpected failure creating audio input stream")
    return None

  @staticmethod
  def _select_device_index(preferred_device: Optional[str]) -> Optional[int]:
    preferred_device = preferred_device or os.getenv("WEBRTC_AUDIO_INPUT_DEVICE")
    audio = pyaudio.PyAudio()
    try:
      device_count = audio.get_device_count()
      candidates: list[tuple[int, dict]] = []
      for idx in range(device_count):
        info = audio.get_device_info_by_index(idx)
        if int(info.get("maxInputChannels", 0)) <= 0:
          continue
        candidates.append((idx, info))

      if not candidates:
        return None

      if preferred_device:
        preferred_device_lower = preferred_device.lower()
        if preferred_device_lower.isdigit():
          idx = int(preferred_device_lower)
          if any(idx == candidate_idx for candidate_idx, _ in candidates):
            return idx
          logger.warning("Preferred audio input index %s not available", preferred_device)
        else:
          for candidate_idx, info in candidates:
            if preferred_device_lower in info.get("name", "").lower():
              return candidate_idx
          logger.warning("Preferred audio input device %s not found", preferred_device)

      usb_candidates = [idx for idx, info in candidates if "usb" in info.get("name", "").lower()]
      if usb_candidates:
        return usb_candidates[0]

      with suppress(OSError):
        default_device = audio.get_default_input_device_info()
        default_index = int(default_device["index"])
        if any(default_index == candidate_idx for candidate_idx, _ in candidates):
          return default_index

      return candidates[0][0]
    finally:
      audio.terminate()

  def __init__(self, audio_format: int = pyaudio.paInt16, rate: int = 16000, channels: int = 1, packet_time: float = 0.020, device_index: int = None):
    super().__init__()

    self.p = pyaudio.PyAudio()
    chunk_size = int(packet_time * rate)
    self.stream = self.p.open(format=audio_format,
                              channels=channels,
                              rate=rate,
                              frames_per_buffer=chunk_size,
                              input=True,
                              input_device_index=device_index)
    self.format = audio_format
    self.rate = rate
    self.channels = channels
    self.packet_time = packet_time
    self.chunk_size = chunk_size
    self.pts = 0

  async def recv(self):
    mic_data = self.stream.read(self.chunk_size)
    dtype = self.PYAUDIO_TO_NUMPY_DTYPE.get(self.format, np.int16)
    mic_array = np.frombuffer(mic_data, dtype=dtype)
    mic_array = np.expand_dims(mic_array, axis=0)
    layout = 'stereo' if self.channels > 1 else 'mono'
    frame = av.AudioFrame.from_ndarray(mic_array, format=self.PYAUDIO_TO_AV_FORMAT_MAP[self.format], layout=layout)
    frame.rate = self.rate
    frame.pts = self.pts
    self.pts += frame.samples

    return frame

  def stop(self):
    if getattr(self, "stream", None) is not None:
      if self.stream.is_active():
        self.stream.stop_stream()
      self.stream.close()
    if getattr(self, "p", None) is not None:
      self.p.terminate()
    super().stop()


class AudioOutputSpeaker:
  def __init__(self, audio_format: int = pyaudio.paInt16, rate: int = 48000, channels: int = 2, packet_time: float = 0.2, device_index: int = None):

    chunk_size = int(packet_time * rate)
    self.p = pyaudio.PyAudio()
    self.buffer = io.BytesIO()
    self.channels = channels
    self.stream = self.p.open(format=audio_format,
                              channels=channels,
                              rate=rate,
                              frames_per_buffer=chunk_size,
                              output=True,
                              output_device_index=device_index,
                              stream_callback=self.__pyaudio_callback)
    self.tracks_and_tasks: list[tuple[aiortc.MediaStreamTrack, asyncio.Task | None]] = []

  def __pyaudio_callback(self, in_data, frame_count, time_info, status):
    if self.buffer.getbuffer().nbytes < frame_count * self.channels * 2:
      buff = b'\x00\x00' * frame_count * self.channels
    elif self.buffer.getbuffer().nbytes > 115200:  # 3x the usual read size
      self.buffer.seek(0)
      buff = self.buffer.read(frame_count * self.channels * 4)
      buff = buff[:frame_count * self.channels * 2]
      self.buffer.seek(2)
    else:
      self.buffer.seek(0)
      buff = self.buffer.read(frame_count * self.channels * 2)
      self.buffer.seek(2)
    return (buff, pyaudio.paContinue)

  async def __consume(self, track):
    while True:
      try:
        frame = await track.recv()
      except aiortc.MediaStreamError:
        return

      self.buffer.write(bytes(frame.planes[0]))

  def hasTrack(self, track: aiortc.MediaStreamTrack) -> bool:
    return any(t == track for t, _ in self.tracks_and_tasks)

  def addTrack(self, track: aiortc.MediaStreamTrack):
    if not self.hasTrack(track):
      self.tracks_and_tasks.append((track, None))

  def start(self):
    for index, (track, task) in enumerate(self.tracks_and_tasks):
      if task is None:
        self.tracks_and_tasks[index] = (track, asyncio.create_task(self.__consume(track)))

  def stop(self):
    for _, task in self.tracks_and_tasks:
      if task is not None:
        task.cancel()

    self.tracks_and_tasks = []
    self.stream.stop_stream()
    self.stream.close()
    self.p.terminate()


class VoiceChunkAudioStreamTrack(aiortc.mediastreams.AudioStreamTrack):
  """Audio stream sourced from the `voiceAudioChunk` service."""

  kind = "audio"

  def __init__(self, sample_rate: int = 16000, channels: int = 1):
    super().__init__()
    self.sample_rate = sample_rate
    self.channels = channels
    self.sock = messaging.sub_sock("voiceAudioChunk", conflate=True)
    self.pts = 0

  @classmethod
  def create_if_available(cls) -> Optional['VoiceChunkAudioStreamTrack']:
    try:
      return cls()
    except Exception as err:
      logger.warning("Unable to subscribe to voiceAudioChunk: %s", err)
      return None

  async def recv(self):
    while True:
      msg = messaging.recv_one_or_none(self.sock)
      if msg is None:
        await asyncio.sleep(0)
        continue

      chunk = msg.voiceAudioChunk.chunk
      if not chunk:
        continue

      sample_rate = msg.voiceAudioChunk.sampleRate or self.sample_rate
      samples = np.frombuffer(chunk, dtype=np.int16)
      frame = av.AudioFrame.from_ndarray(samples.reshape(1, -1), format='s16', layout='mono')
      frame.rate = sample_rate
      frame.pts = self.pts
      self.pts += frame.samples
      return frame

  def stop(self):
    super().stop()
