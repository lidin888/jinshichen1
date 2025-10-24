#!/usr/bin/env python3
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from queue import Empty, Full, Queue
from typing import Callable, Optional

from .pipeline import VoiceCaptureJob
from .transcriber import SenseVoiceTranscriber

logger = logging.getLogger(__name__)


@dataclass
class VoiceCommandResult:
  job: VoiceCaptureJob
  text: Optional[str]
  error: Optional[str]
  latency: float


class TranscriptionWorker:
  def __init__(
      self,
      transcriber: SenseVoiceTranscriber,
      on_result: Optional[Callable[[VoiceCommandResult], None]] = None,
  ) -> None:
    self.transcriber = transcriber
    self.on_result = on_result or (lambda result: None)
    self.queue: Queue[Optional[VoiceCaptureJob]] = Queue(maxsize=8)
    self._stop_event = threading.Event()
    self._thread = threading.Thread(target=self._worker_loop, name="voice-transcriber", daemon=True)

  def start(self) -> None:
    self._thread.start()

  def stop(self) -> None:
    self._stop_event.set()
    try:
      self.queue.put(None, timeout=0.1)
    except (Full, Exception):
      pass
    self._thread.join(timeout=2.0)

  def submit(self, job: VoiceCaptureJob) -> None:
    try:
      self.queue.put_nowait(job)
    except Exception:
      logger.warning("Transcription queue full; dropping segment (%.2fs)", job.duration)

  def _worker_loop(self) -> None:
    while not self._stop_event.is_set():
      try:
        job = self.queue.get(timeout=0.5)
      except Empty:
        continue
      if job is None:
        self.queue.task_done()
        break

      start = time.monotonic()
      text: Optional[str] = None
      error: Optional[str] = None
      try:
        text = self.transcriber.transcribe(job)
      except Exception as err:  # pragma: no cover - defensive
        logger.exception("Unexpected transcription failure")
        error = str(err)
      latency = time.monotonic() - start

      result = VoiceCommandResult(
        job=job,
        text=text,
        error=error,
        latency=latency,
      )
      self.on_result(result)
      self.queue.task_done()
