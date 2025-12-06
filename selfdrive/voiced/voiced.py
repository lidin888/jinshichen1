#!/usr/bin/env python3
"""
Lightweight voice pipeline: subscribes to `voiceAudioChunk`, detects the wake words
"Hi Pilot" / "Hello Pilot", and publishes `voiceCommand` messages.

This is a CPU-friendly placeholder that relies on `faster-whisper` when available and
falls back to a simple RMS gate otherwise.
"""

import os
import time
from typing import Tuple

import numpy as np
from difflib import SequenceMatcher

import cereal.messaging as messaging
from cereal import log
from openpilot.common.realtime import select_core_pool, set_core_affinity
from openpilot.common.swaglog import cloudlog

try:
    from faster_whisper import WhisperModel  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    WhisperModel = None

VoiceCommand = log.VoiceCommand

WAKE_PHRASES = ("hi pilot", "hello pilot")
VOICE_CORE_POOL_ENV = "VOICE_CORE_POOL"
LITTLE_CORES = select_core_pool(VOICE_CORE_POOL_ENV, default="little")


class VoicePipeline:
  def __init__(self):
    self.sample_rate = int(os.getenv("VOICE_SAMPLE_RATE", "16000"))
    self.buffer = np.zeros(0, dtype=np.float32)
    self.max_buffer_sec = float(os.getenv("VOICE_BUFFER_SEC", "8.0"))
    self.analysis_interval = float(os.getenv("VOICE_ANALYSIS_INTERVAL", "1.0"))
    self.command_window = float(os.getenv("VOICE_COMMAND_WINDOW_SEC", "4.0"))
    self.min_wake_gap = float(os.getenv("VOICE_MIN_WAKE_GAP_SEC", "3.0"))
    self.energy_threshold = float(os.getenv("VOICE_ENERGY_THRESHOLD", "0.02"))
    self.wakeword_enabled = os.getenv("VOICE_USE_WAKEWORD", "1") != "0"
    self.confirm_min_confidence = float(os.getenv("VOICE_CONFIRM_MIN_CONF", "0.15"))
    self.confirm_listen_timeout = float(os.getenv("VOICE_CONFIRM_LISTEN_TIMEOUT_SEC", "4.0"))
    # Neutral confirmation phrases; CPU-friendly
    confirm_phrases = os.getenv("VOICE_CONFIRM_PHRASES", "pilot ok;ok pilot")
    self.confirm_phrases = tuple(filter(None, confirm_phrases.lower().split(';')))
    self.confirm_intent = os.getenv("VOICE_CONFIRM_INTENT", "voice_ok")

    self.last_analysis = 0.0
    self.last_wake_ts = 0.0
    self.awaiting_command = False
    self.command_deadline = 0.0
    self.command_buffer = np.zeros(0, dtype=np.float32)
    self.confirm_listening = False
    self.confirm_deadline = 0.0
    self.confirm_buffer = np.zeros(0, dtype=np.float32)

    self.pm = messaging.PubMaster(['voiceCommand'])
    self.whisper = self._init_whisper()
    self.language = os.getenv("VOICE_LANGUAGE", "en")

    if self.whisper is None:
      cloudlog.warning("voiced: faster-whisper is not available, using energy trigger fallback")

  def _init_whisper(self):
    if WhisperModel is None:
      return None
    model_size = os.getenv("VOICE_MODEL_SIZE", "tiny")
    device = os.getenv("VOICE_MODEL_DEVICE", "cpu")
    compute_type = os.getenv("VOICE_MODEL_COMPUTE", "int8")
    try:
      return WhisperModel(model_size, device=device, compute_type=compute_type)
    except Exception as e:
      cloudlog.error(f"voiced: failed to load Whisper model ({model_size}): {e}")
      return None

  def handle_chunk(self, chunk_msg):
    pcm = np.frombuffer(chunk_msg.chunk, dtype=np.int16)
    if pcm.size == 0:
      return

    incoming_rate = int(chunk_msg.sampleRate) if chunk_msg.sampleRate else self.sample_rate
    pcm = pcm.astype(np.float32) / 32768.0
    self._ingest_audio(pcm, incoming_rate)

  def handle_raw_audio(self, audio_msg) -> None:
    """Ingest micd rawAudioData to avoid double-opening ALSA when available."""
    pcm = np.frombuffer(audio_msg.data, dtype=np.int16)
    if pcm.size == 0:
      return
    incoming_rate = int(audio_msg.sampleRate) if audio_msg.sampleRate else self.sample_rate
    pcm = pcm.astype(np.float32) / 32768.0
    self._ingest_audio(pcm, incoming_rate)

  def handle_microphone_data(self, mic_msg) -> None:
    """Ingest structured microphoneData from micd."""
    pcm = np.frombuffer(mic_msg.pcm, dtype=np.int16)
    if pcm.size == 0:
      return
    incoming_rate = int(mic_msg.sampleRate) if mic_msg.sampleRate else self.sample_rate
    pcm = pcm.astype(np.float32) / 32768.0
    self._ingest_audio(pcm, incoming_rate)

  def _ingest_audio(self, pcm: np.ndarray, incoming_rate: int) -> None:
    if pcm.size == 0:
      return
    if incoming_rate > 0 and incoming_rate != self.sample_rate:
      # Resample to the internal rate to keep timing windows consistent
      t_in = np.arange(pcm.size) / incoming_rate
      t_out = np.arange(int(pcm.size * self.sample_rate / incoming_rate)) / self.sample_rate
      pcm = np.interp(t_out, t_in, pcm).astype(np.float32, copy=False)

    if pcm.size == 0:
      return

    self.buffer = np.concatenate((self.buffer, pcm))
    max_samples = int(self.sample_rate * self.max_buffer_sec)
    if self.buffer.size > max_samples:
      self.buffer = self.buffer[-max_samples:]

    if self.awaiting_command:
      self.command_buffer = np.concatenate((self.command_buffer, pcm))
      if time.monotonic() >= self.command_deadline:
        self._process_command_buffer()

    if self.confirm_listening:
      self.confirm_buffer = np.concatenate((self.confirm_buffer, pcm))
      if (self.confirm_buffer.size >= int(self.sample_rate * 0.5)) or (time.monotonic() >= self.confirm_deadline):
        self._process_confirm_buffer()

    now = time.monotonic()
    if self.wakeword_enabled and now - self.last_analysis >= self.analysis_interval:
      self.last_analysis = now
      self._analyze_buffer()

  def _analyze_buffer(self):
    if self.buffer.size < int(self.sample_rate * 1.0):
      return

    if self.whisper:
      text, confidence = self._run_whisper(self.buffer)
      if text:
        self._check_wake_phrase(text, confidence)
    else:
      if self._energy_trigger():
        self._handle_wake_detection("energy-trigger", 0.3)

  def _run_whisper(self, audio: np.ndarray) -> Tuple[str, float]:
    try:
      segments, info = self.whisper.transcribe(
        audio,
        language=self.language,
        beam_size=1,
        vad_filter=True,
        condition_on_previous_text=False,
      )
    except Exception as e:
      cloudlog.error(f"voiced: Whisper inference failed: {e}")
      return "", 0.0

    text = " ".join(seg.text.strip() for seg in segments).strip().lower()
    confidence = 1.0 - float(getattr(info, "no_speech_prob", 0.0) or 0.0)
    return text, confidence

  def _energy_trigger(self) -> bool:
    rms = float(np.sqrt(np.mean(np.square(self.buffer[-int(self.sample_rate * 1.5):]))))
    return rms >= self.energy_threshold and (time.monotonic() - self.last_wake_ts) > self.min_wake_gap

  def _check_wake_phrase(self, transcript: str, confidence: float) -> None:
    if not transcript:
      return
    lowered = transcript.lower()
    if any(phrase in lowered for phrase in WAKE_PHRASES):
      self._handle_wake_detection(transcript, confidence)

  def _handle_wake_detection(self, transcript: str, confidence: float) -> None:
    now = time.monotonic()
    if now - self.last_wake_ts < self.min_wake_gap:
      return
    self.last_wake_ts = now
    self.awaiting_command = True
    self.command_deadline = now + self.command_window
    self.command_buffer = np.zeros(0, dtype=np.float32)

    self._publish_voice_command(
      wake=True,
      transcript=transcript or "wake-word",
      confidence=confidence,
      latency_ms=0.0,
      error="",
    )

  def _match_confirm_phrase(self, transcript: str) -> bool:
    text = transcript.lower()
    return any(self._phrase_match(text, p) for p in self.confirm_phrases)

  @staticmethod
  def _phrase_match(text: str, target: str, threshold: float = 0.6) -> bool:
    """Lightweight fuzzy match for fixed phrases, CPU friendly."""
    if target in text:
      return True
    ratio = SequenceMatcher(None, text, target).ratio()
    return ratio >= threshold

  def _process_command_buffer(self) -> None:
    self.awaiting_command = False
    audio = self.command_buffer.copy()
    self.command_buffer = np.zeros(0, dtype=np.float32)

    transcript = ""
    confidence = 0.0
    error = ""
    intent = ""

    if audio.size < int(self.sample_rate * 0.5):
      error = "command_too_short"
    elif self.whisper:
      transcript, confidence = self._run_whisper(audio)
      if not transcript:
        error = "no_transcription"
    else:
      error = "whisper_unavailable"

    latency_ms = self.command_window * 1000.0
    self._publish_voice_command(
      wake=False,
      transcript=transcript,
      confidence=confidence,
      latency_ms=latency_ms,
      error=error,
      intent=intent,
    )

  def _process_confirm_buffer(self) -> None:
    audio = self.confirm_buffer.copy()
    self.confirm_buffer = np.zeros(0, dtype=np.float32)
    self.confirm_listening = False

    if audio.size < int(self.sample_rate * 0.5):
      return

    transcript = ""
    confidence = 0.0
    if self.whisper:
      transcript, confidence = self._run_whisper(audio)
    else:
      if not self._energy_trigger():
        return

    if transcript and confidence >= self.confirm_min_confidence and self._match_confirm_phrase(transcript):
      latency_ms = (self.confirm_deadline - time.monotonic()) * 1000.0
      self._publish_voice_command(
        wake=False,
        transcript=transcript,
        confidence=confidence,
        latency_ms=max(latency_ms, 0.0),
        error="",
        intent=self.confirm_intent,
      )

  def _publish_voice_command(self, wake: bool, transcript: str, confidence: float, latency_ms: float, error: str, intent: str = "") -> None:
    msg = messaging.new_message('voiceCommand')
    vc = msg.voiceCommand
    vc.timestamp = int(time.time() * 1e9)
    vc.wakeWord = wake
    vc.transcript = transcript or ""
    vc.language = self.language
    vc.confidence = float(max(confidence, 0.0))
    vc.latencyMs = latency_ms
    vc.error = error or ""
    vc.intent = intent or ""
    try:
      self.pm.send('voiceCommand', msg)
    except Exception as e:
      cloudlog.error(f"voiced: failed to publish voiceCommand: {e}")

def _pin_to_little_cores() -> None:
    """Pin voiced to LITTLE cores (auto-detected) to save power."""
    try:
        set_core_affinity(LITTLE_CORES)
        cloudlog.info(f"voiced: pinned to cores {LITTLE_CORES} (pool={VOICE_CORE_POOL_ENV or 'little'})")
    except Exception as e:
        cloudlog.warning(f"voiced: unable to set CPU affinity to little cores: {e}")


def _lower_priority() -> None:
    """Lower process priority to keep wake/STT as background work."""
    try:
        os.nice(10)
    except Exception as e:
        cloudlog.warning(f"voiced: unable to lower priority: {e}")


def main() -> None:
    _pin_to_little_cores()
    _lower_priority()
    pipeline = VoicePipeline()
    # Prefer micd microphoneData/rawAudioData (single capture owner) and fall back to voiceAudioChunk from webcamd
    sm = messaging.SubMaster(['microphoneData', 'rawAudioData', 'voiceAudioChunk', 'controlsState'])
    cloudlog.info("voiced: starting voice pipeline (wake phrases: %s, confirm intent=%s)", WAKE_PHRASES, pipeline.confirm_intent)

    try:
        while True:
            sm.update(1000)
            # Prioritize micd feed when present to avoid device contention
            if sm.updated['microphoneData']:
                pipeline.handle_microphone_data(sm['microphoneData'])
            elif sm.updated['rawAudioData']:
                pipeline.handle_raw_audio(sm['rawAudioData'])
            elif sm.updated['voiceAudioChunk']:
                pipeline.handle_chunk(sm['voiceAudioChunk'])
            if sm.updated['controlsState']:
                cs = sm['controlsState']
                if cs.laneChangeState == log.ControlsState.LaneChangeState.preLaneChange and \
                   cs.laneChangeDirection != log.ControlsState.LaneChangeDirection.none:
                    if not pipeline.confirm_listening:
                        pipeline.confirm_listening = True
                        pipeline.confirm_deadline = time.monotonic() + pipeline.confirm_listen_timeout
                        pipeline.confirm_buffer = np.zeros(0, dtype=np.float32)
                elif cs.laneChangeState in (log.ControlsState.LaneChangeState.off,
                                            log.ControlsState.LaneChangeState.laneChangeFinishing):
                    pipeline.confirm_listening = False
                    pipeline.confirm_buffer = np.zeros(0, dtype=np.float32)
    except KeyboardInterrupt:
        cloudlog.info("voiced: interrupted by user")
    except Exception as e:
        cloudlog.error(f"voiced: fatal error: {e}")
        raise


if __name__ == "__main__":
    main()
