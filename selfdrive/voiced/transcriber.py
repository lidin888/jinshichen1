#!/usr/bin/env python3
"""
Thin Python wrapper around the LubanCat SenseVoice RKNN demo.

The demo binary is installed by running:
  cd ~/lubancat/lubancat_ai_manual_code/example/sense-voice/cpp
  ./build-linux.sh -t rk3588

This module shells out to that executable, supplies an in-memory WAV file,
and parses the "Output:" line to recover the transcription.
"""
from __future__ import annotations

import logging
import os
import subprocess
import tempfile
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .pipeline import VoiceCaptureJob

logger = logging.getLogger(__name__)


@dataclass
class SenseVoiceConfig:
  binary_path: Path
  model_path: Path
  tokens_path: Path
  language: str = os.getenv("SENSEVOICE_LANGUAGE", "auto")
  use_itn: bool = bool(int(os.getenv("SENSEVOICE_USE_ITN", "0")))
  timeout_s: float = float(os.getenv("SENSEVOICE_TIMEOUT", "25"))

  @staticmethod
  def default_root() -> Path:
    return Path.home() / "lubancat" / "lubancat_ai_manual_code" / "example" / "sense-voice" / "cpp"

  @classmethod
  def detect(cls) -> Optional["SenseVoiceConfig"]:
    root = Path(os.getenv("SENSEVOICE_ROOT", cls.default_root())).expanduser()
    install_dir = root / "install" / "rk3588_linux"
    binary_path = Path(os.getenv("SENSEVOICE_BIN", install_dir / "sensevoice_demo")).expanduser()
    model_path = Path(os.getenv("SENSEVOICE_MODEL", install_dir / "model" / "model.rknn")).expanduser()
    tokens_path = Path(os.getenv("SENSEVOICE_TOKENS", install_dir / "model" / "tokens.txt")).expanduser()

    if not binary_path.is_file():
      return None
    if not model_path.is_file() or not tokens_path.is_file():
      logger.warning("SenseVoice models not found next to %s", binary_path)
      return None

    return cls(
      binary_path=binary_path,
      model_path=model_path,
      tokens_path=tokens_path,
    )


class SenseVoiceTranscriber:
  def __init__(self, config: Optional[SenseVoiceConfig] = None) -> None:
    self.config = config or SenseVoiceConfig.detect()
    if self.config is None:
      logger.warning("SenseVoice binary/model not detected; transcription disabled")

  def is_available(self) -> bool:
    return self.config is not None

  def transcribe(self, job: VoiceCaptureJob) -> Optional[str]:
    if self.config is None:
      return None

    with tempfile.TemporaryDirectory(prefix="sensevoice_") as tmpdir:
      wav_path = Path(tmpdir) / "clip.wav"
      self._write_wav(job, wav_path)

      env = os.environ.copy()
      lib_dir = self.config.binary_path.parent / "lib"
      if lib_dir.is_dir():
        env["LD_LIBRARY_PATH"] = f"{lib_dir}:{env.get('LD_LIBRARY_PATH', '')}"

      cmd = [
        str(self.config.binary_path),
        "-m", str(self.config.model_path),
        "--tokens", str(self.config.tokens_path),
        "--audio_path", str(wav_path),
        "--language", self.config.language,
        "--use-itn", "1" if self.config.use_itn else "0",
      ]

      start = time.monotonic()
      try:
        proc = subprocess.run(
          cmd,
          capture_output=True,
          text=True,
          timeout=self.config.timeout_s,
          env=env,
        )
      except subprocess.SubprocessError as err:
        logger.exception("SenseVoice invocation failed: %s", err)
        return None

      latency = time.monotonic() - start

      if proc.returncode != 0:
        logger.error("SenseVoice returned %d\nstdout: %s\nstderr: %s", proc.returncode, proc.stdout, proc.stderr)
        return None

      transcript = self._parse_output(proc.stdout)
      logger.info("SenseVoice transcription (%.2fs, %.2fs audio): %s", latency, job.duration, transcript)
      return transcript

  @staticmethod
  def _write_wav(job: VoiceCaptureJob, path: Path) -> None:
    with wave.open(str(path), "wb") as wf:
      wf.setnchannels(job.channels)
      wf.setsampwidth(job.sample_width)
      wf.setframerate(job.sample_rate)
      wf.writeframes(job.audio_pcm)

  @staticmethod
  def _parse_output(output: str) -> str:
    # Demo prints "Output: <text>" on one line.
    for line in output.splitlines():
      if "Output:" in line:
        return line.split("Output:", 1)[1].strip()
    return output.strip()
