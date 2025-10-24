#!/usr/bin/env python3
"""
voiced - voice interaction coordinator.

Consumes audio chunks from webcamd, detects the "HELLO PILOT" wake phrase,
captures the subsequent command window, and forwards audio to the SenseVoice
transcriber. Results are emitted via the `voiceCommand` service and mirrored
into Params for the UI layer to present an overlay.

This implementation stays fully in Python by shelling out to the LubanCat
SenseVoice demo binary for recognition and uses WebRTC VAD to segment speech.
"""
from __future__ import annotations

import time
from typing import List, Optional

import cereal.messaging as messaging
from cereal import log
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper, config_realtime_process, LITTLE_CORES
from openpilot.common.swaglog import cloudlog

from .pipeline import VoicedPipeline, VoiceCaptureJob
from .transcriber import SenseVoiceTranscriber
from .worker import TranscriptionWorker, VoiceCommandResult
from .mic_analyzer import MicAnalyzer

# UI parameter keys
PARAM_OVERLAY_ACTIVE = "VoiceOverlayActive"
PARAM_OVERLAY_TEXT = "VoiceOverlayText"
PARAM_VOICE_HEALTH = "WebcamVoiceHealthy"

# Wake phrase variants to match (lower-case comparison)
WAKE_PHRASES = [
  "hello pilot",
  "hey pilot",
  "hi pilot",
  "สวัสดีไพลอต",  # Thai transliteration
  "เฮลโลไพลอต",
]

LISTENING_TIMEOUT_S = 8.0


class VoicedDaemon:
  def __init__(self) -> None:
    self.params = Params()
    self.pm = messaging.PubMaster(['voiceCommand', 'soundPressure', 'rawAudioData'])
    self.params.put_bool_nonblocking(PARAM_VOICE_HEALTH, False)

    self.transcriber = SenseVoiceTranscriber()
    self.worker = TranscriptionWorker(self.transcriber, on_result=self._handle_transcription_result)
    self.worker.start()

    self.mic_analyzer = MicAnalyzer(self.pm)

    self.pipeline: Optional[VoicedPipeline] = None
    self.sample_rate = 0
    self.sample_width = 0
    self.channels = 0

    self.listening = False
    self.last_wake_mono: float = 0.0
    self.pending_command_jobs: List[VoiceCaptureJob] = []
    self.last_audio_ts: float = 0.0
    self._last_health_state: Optional[bool] = None

  def run(self) -> None:
    sm = messaging.SubMaster(['voiceAudioChunk'])
    rk = Ratekeeper(100, print_delay_threshold=None)
    cloudlog.info("voiced daemon starting (SenseVoice available=%s)", self.transcriber.is_available())

    try:
      while True:
        sm.update(0)

        if sm.updated['voiceAudioChunk']:
          self._handle_audio_chunk(sm['voiceAudioChunk'].voiceAudioChunk)

        self._check_timeouts()
        self._update_voice_health()
        rk.keep_time()
    except KeyboardInterrupt:
      cloudlog.info("voiced daemon interrupted by user")
    finally:
      self.worker.stop()
      self._deactivate_overlay()
      self.params.put_bool_nonblocking(PARAM_VOICE_HEALTH, False)

  def _handle_audio_chunk(self, chunk_msg: log.VoiceAudioChunk) -> None:
    chunk_bytes = bytes(chunk_msg.chunk)
    if not chunk_bytes:
      return

    self.mic_analyzer.process_chunk(chunk_bytes)
    self.last_audio_ts = time.monotonic()

    if self.pipeline is None:
      chunk_samples = len(chunk_bytes) // (chunk_msg.sampleWidth * chunk_msg.channels)
      if chunk_samples <= 0:
        cloudlog.warning("voiced received invalid audio chunk size")
        return
      self.sample_rate = chunk_msg.sampleRate
      self.sample_width = chunk_msg.sampleWidth
      self.channels = chunk_msg.channels
      self.pipeline = VoicedPipeline(
        sample_rate=self.sample_rate,
        sample_width=self.sample_width,
        channels=self.channels,
        chunk_samples=chunk_samples,
        on_segment_ready=self._on_segment_ready,
      )

    assert self.pipeline is not None
    self.pipeline.process_chunk(chunk_bytes)

  def _on_segment_ready(self, job: VoiceCaptureJob) -> None:
    if not self.transcriber.is_available():
      # No speech recognition backend; emit wake events only.
      return

    if not self.listening:
      job.context = "wake_probe"
      self.worker.submit(job)
    else:
      job.context = "command"
      self.pending_command_jobs.append(job)
      self._finalize_command_capture()

  def _finalize_command_capture(self) -> None:
    if not self.pending_command_jobs:
      return

    combined_audio = b"".join(j.audio_pcm for j in self.pending_command_jobs)
    start_ts = self.pending_command_jobs[0].start_time
    end_ts = self.pending_command_jobs[-1].end_time

    command_job = VoiceCaptureJob(
      audio_pcm=combined_audio,
      sample_rate=self.sample_rate,
      sample_width=self.sample_width,
      channels=self.channels,
      start_time=start_ts,
      end_time=end_ts,
      context="command",
    )
    self.worker.submit(command_job)
    self.pending_command_jobs.clear()
    self.listening = False
    self._deactivate_overlay()

  def _handle_transcription_result(self, result: VoiceCommandResult) -> None:
    transcript = (result.text or "").strip()
    transcript_lower = transcript.lower()

    if result.job.context == "wake_probe":
      if any(keyword in transcript_lower for keyword in WAKE_PHRASES):
        cloudlog.info("Wake phrase detected: %s", transcript)
        self._publish_voice_event(wake_word=True, transcript=transcript, latency=result.latency)
        self._activate_overlay()
        self.listening = True
        self.last_wake_mono = time.monotonic()
      return

    if result.job.context == "command":
      if not transcript:
        cloudlog.warning("Command transcription returned empty text (error=%s)", result.error)
      else:
        cloudlog.info("Voice command recognized: %s", transcript)
      self._publish_voice_event(
        wake_word=False,
        transcript=transcript,
        latency=result.latency,
        error=result.error,
      )
      return

  def _publish_voice_event(
      self,
      *,
      wake_word: bool,
      transcript: str,
      latency: float,
      error: Optional[str] = None,
    ) -> None:
    msg = messaging.new_message('voiceCommand', valid=True)
    vc = msg.voiceCommand
    vc.timestamp = int(time.time() * 1e9)
    vc.wakeWord = wake_word
    vc.transcript = transcript
    vc.language = "auto"
    vc.confidence = 0.0  # SenseVoice CLI does not expose confidence yet
    vc.latencyMs = float(latency * 1000.0)
    vc.error = error or ""
    self.pm.send('voiceCommand', msg)

  def _activate_overlay(self) -> None:
    self.params.put_bool(PARAM_OVERLAY_ACTIVE, True)
    self.params.put(PARAM_OVERLAY_TEXT, "HELLO PILOT – Listening…")

  def _deactivate_overlay(self) -> None:
    self.params.put_bool(PARAM_OVERLAY_ACTIVE, False)
    self.params.put(PARAM_OVERLAY_TEXT, "")

  def _check_timeouts(self) -> None:
    if self.listening and (time.monotonic() - self.last_wake_mono) > LISTENING_TIMEOUT_S:
      cloudlog.info("Voice listening timeout expired")
      self.listening = False
      self.pending_command_jobs.clear()
      self._deactivate_overlay()

  def _update_voice_health(self) -> None:
    now = time.monotonic()
    healthy = (now - self.last_audio_ts) < 1.0
    if healthy != self._last_health_state:
      self.params.put_bool_nonblocking(PARAM_VOICE_HEALTH, healthy)
      self._last_health_state = healthy


def main() -> None:
  # Run on little cores (A55) - voice recognition, support function
  config_realtime_process(LITTLE_CORES, 5)
  daemon = VoicedDaemon()
  daemon.run()


if __name__ == "__main__":
  main()
