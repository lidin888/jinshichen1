#!/usr/bin/env python3
"""
Lightweight voice pipeline: subscribes to `voiceAudioChunk`, detects the wake words
"Hi Pilot" / "Hello Pilot", and publishes `voiceCommand` messages.

This is a CPU-friendly placeholder that relies on `faster-whisper` when available and
falls back to a simple RMS gate otherwise.
"""

import os
import time
from typing import Optional, Tuple

import numpy as np

import cereal.messaging as messaging
from cereal import log
from openpilot.common.swaglog import cloudlog

try:
    from faster_whisper import WhisperModel  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    WhisperModel = None

VoiceCommand = log.VoiceCommand

WAKE_PHRASES = ("hi pilot", "hello pilot")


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
        self.listen_for_lca = os.getenv("VOICE_LISTEN_FOR_LCA", "1") != "0"
        self.lca_timeout = float(os.getenv("VOICE_LCA_TIMEOUT_SEC", "4.0"))
        self.lca_phrases_left = tuple(
            filter(None, os.getenv("VOICE_LCA_LEFT_PHRASES", "go left;change left;left lane").lower().split(';'))
        )
        self.lca_phrases_right = tuple(
            filter(None, os.getenv("VOICE_LCA_RIGHT_PHRASES", "go right;change right;right lane").lower().split(';'))
        )

        self.last_analysis = 0.0
        self.last_wake_ts = 0.0
        self.awaiting_command = False
        self.command_deadline = 0.0
        self.command_buffer = np.zeros(0, dtype=np.float32)
        self.pending_lca = False
        self.pending_direction = log.ControlsState.LaneChangeDirection.none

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
        pcm = np.frombuffer(chunk_msg.chunk, dtype=np.int16).astype(np.float32) / 32768.0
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
        self.pending_lca = False
        self.pending_direction = log.ControlsState.LaneChangeDirection.none

        self._publish_voice_command(
            wake=True,
            transcript=transcript or "wake-word",
            confidence=confidence,
            latency_ms=0.0,
            error="",
        )

    def _start_lca_capture(self, direction: log.ControlsState.LaneChangeDirection) -> None:
        now = time.monotonic()
        self.pending_lca = True
        self.pending_direction = direction
        self.awaiting_command = True
        self.command_deadline = now + self.lca_timeout
        self.command_buffer = np.zeros(0, dtype=np.float32)
        cloudlog.info("voiced: awaiting lane change confirmation (%s)", direction)

    def _match_lca_phrase(self, transcript: str, direction: log.ControlsState.LaneChangeDirection) -> bool:
        text = transcript.lower()
        if direction == log.ControlsState.LaneChangeDirection.left:
            phrases = self.lca_phrases_left
        else:
            phrases = self.lca_phrases_right
        return any(p in text for p in phrases)

    def handle_controls_state(self, controls_state: log.ControlsState) -> None:
        if not self.listen_for_lca:
            return
        state = controls_state.laneChangeState
        direction = controls_state.laneChangeDirection
        if state == log.ControlsState.LaneChangeState.preLaneChange and direction != log.ControlsState.LaneChangeDirection.none:
            if not self.pending_lca:
                self._start_lca_capture(direction)
        elif state in (log.ControlsState.LaneChangeState.off, log.ControlsState.LaneChangeState.laneChangeFinishing):
            self.pending_lca = False
            self.pending_direction = log.ControlsState.LaneChangeDirection.none
            if self.awaiting_command:
                self.awaiting_command = False
                self.command_buffer = np.zeros(0, dtype=np.float32)

    def _process_command_buffer(self) -> None:
        self.awaiting_command = False
        audio = self.command_buffer.copy()
        self.command_buffer = np.zeros(0, dtype=np.float32)

        transcript = ""
        confidence = 0.0
        error = ""
        lca_mode = self.pending_lca
        direction = self.pending_direction

        if audio.size < int(self.sample_rate * 0.5):
            error = "command_too_short"
        elif self.whisper:
            transcript, confidence = self._run_whisper(audio)
            if not transcript:
                error = "no_transcription"
        else:
            error = "whisper_unavailable"

        if lca_mode:
            latency_ms = self.lca_timeout * 1000.0
            success = transcript and self._match_lca_phrase(transcript, direction)
            if success:
                tag = "lca_confirm_left" if direction == log.ControlsState.LaneChangeDirection.left else "lca_confirm_right"
                self._publish_voice_command(False, transcript, confidence, latency_ms, tag)
            else:
                self._publish_voice_command(False, transcript, confidence, latency_ms, error or "lca_failed")
            self.pending_lca = False
            self.pending_direction = log.ControlsState.LaneChangeDirection.none
            return

        latency_ms = self.command_window * 1000.0
        self._publish_voice_command(
            wake=False,
            transcript=transcript,
            confidence=confidence,
            latency_ms=latency_ms,
            error=error,
        )

    def _publish_voice_command(self, wake: bool, transcript: str, confidence: float, latency_ms: float, error: str) -> None:
        msg = messaging.new_message('voiceCommand')
        vc = msg.voiceCommand
        vc.timestamp = int(time.time() * 1e9)
        vc.wakeWord = wake
        vc.transcript = transcript or ""
        vc.language = self.language
        vc.confidence = float(max(confidence, 0.0))
        vc.latencyMs = latency_ms
        vc.error = error or ""
        try:
            self.pm.send('voiceCommand', msg)
        except Exception as e:
            cloudlog.error(f"voiced: failed to publish voiceCommand: {e}")


def main() -> None:
    pipeline = VoicePipeline()
    sm = messaging.SubMaster(['voiceAudioChunk', 'controlsState'])
    cloudlog.info("voiced: starting voice pipeline (wake phrases: %s, LCA=%s)", WAKE_PHRASES, pipeline.listen_for_lca)

    try:
        while True:
            sm.update(1000)
            if sm.updated['voiceAudioChunk']:
                pipeline.handle_chunk(sm['voiceAudioChunk'])
            if sm.updated['controlsState']:
                pipeline.handle_controls_state(sm['controlsState'])
    except KeyboardInterrupt:
        cloudlog.info("voiced: interrupted by user")
    except Exception as e:
        cloudlog.error(f"voiced: fatal error: {e}")
        raise


if __name__ == "__main__":
    main()
