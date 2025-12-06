# Voice Command Pipeline Plan (RK3588)

## Objectives
- Deliver an on-device voice command stack that supports Thai and English on LubanCat RK3588 hardware.
- Use the new `webcamd` daemon for synchronized driver video/audio capture, while minimizing CPU load.
- Trigger language model commands only after hearing the wake phrase **“HELLO PILOT”**; capture 5–10 s windows for transcription.
- Provide a migration path for both Whisper-class CPU models and RKNN-based speech recognizers (e.g. SenseVoice).

## Existing Building Blocks
- **Camera/Mic Daemon:** `selfdrive/webcamd/webcamd.py` handles VisionIPC publishing and PyAudio capture on RK3588 (`WEBCAM_*` env vars). Process launched by `system/manager/process_config.py` when `USE_WEBCAM` is set.
- **RK3588 Hardware Hooks:** `system/hardware/rk3588/hardware.py` advertises webcam capability and sets up CPU/GPU/NPU governors for predictable performance.
- **Audio Dependencies:** `pyproject.toml` already lists `pyaudio`; `system/webrtc/device/audio.py` shows chunked capture patterns that run well on LubanCat.
- **Reference Wake/ASR Samples:** LubanCat SenseVoice RKNN demo (`~/lubancat/lubancat_ai_manual_code/example/sense-voice/cpp`) includes end-to-end C++ code (`main.cc`) for multilingual speech; supports RKNN runtime and audio pre/post-processing tuned for RK3588.

## Pipeline Overview
1. **Continuous Audio Capture**
   - Extend `webcamd` with a 10 s mono ring buffer (16 kHz) feeding both wake-word detection and deferred transcription.
   - Expose health via Params (`WebcamMicReady`) so downstream modules can auto-disable if USB mic drops.

2. **Wake Word Detection (“HELLO PILOT”)**
   - Run a lightweight detector in the `webcamd` audio thread (≤5 ms per 20 ms frame).
   - Implementation options:
     - `openwakeword` (ONNX, INT8) compiled with NEON for RK3588.
     - Mycroft Precise model trained on target environments and converted to TensorFlow Lite.
   - Maintain a circular buffer with timestamps; once the wake phrase fires, copy the previous 2 s + next 5–10 s of audio into a job queue.

3. **Speech Chunk Assembly**
   - Apply WebRTC VAD or energy gating to stop recording early when silence falls, keeping latency low.
   - Store chunks (raw PCM) and metadata (start/end timestamps, RMS levels) for the transcription worker.

4. **Transcription Worker (Two Paths)**
   - **Path A – CPU Whisper (Recommended for Thai/English parity):**
     - Embed `faster-whisper` (CTranslate2 backend) with `tiny` or `tiny.en`; set `compute_type=int8` to keep RAM (~180 MB) and latency (~2× realtime) manageable on A76 cores.
     - Alternative: `whisper.cpp` + `ggml` (q5_1). Compile with NEON flags (`-mfpu=neon-fp-armv8`), run using the 4× A76 cores. Thai coverage matches original Whisper multilingual models.
   - **Path B – RKNN SenseVoice (Leverage NPU):**
     - Convert Alibaba SenseVoice or other RKNN-friendly models using LubanCat sample (`sensevoice.h`, `process.cc`).
     - Supports auto language detection (args language `auto`) and runs on the RK3588 NPU, freeing CPU resources.
     - Need to confirm Thai accuracy; existing tokens file contains multilingual vocab, but add evaluation before production.
   - Wrap the worker behind a simple subprocess RPC (e.g., ZeroMQ or messaging service) so we can swap engines without touching `webcamd`.

5. **Command Dispatch**
   - Normalize transcription output (punctuation removal, lowercasing) and compare to canonical commands (“go left”, “turn left”, etc.), including Thai equivalents.
   - Publish result on a new cereal service `voiceCommand` with fields: `text`, `language`, `confidence`, `wakeWordTs`, `audioDuration`.
   - `driverd`/LLMD logic subscribes to this service and maps commands to control intents.

6. **Fallback & Safety**
   - If the wake word repeatedly fails (>N misses), temporarily bypass transcriptions and alert the UI.
   - Expose toggles in Params (`VoiceCommandsEnabled`, `VoiceWakewordOnly`) so users can disable the feature.

## RK3588-Specific Considerations
- **CPU Scheduling:** Pin the wake-word detector to an A55 cluster, transcription worker to A76 (`taskset` in process launcher). Keep NPU free unless SenseVoice is active.
- **Thermals:** Monitor via `HARDWARE.get_thermal_config()` to throttle transcription frequency if temps exceed 80 °C.
- **Memory Footprint:** `webcamd` already uses NV12 conversion on the fly (no additional buffers). Ensure audio ring buffer stays under ~200 kB.
- **Binary Deployments:** Store model binaries under `selfdrive/modeld/models/voice/` with SHA256 checksums; gate downloads via Params to avoid flash bloat.

## Implementation Roadmap
1. **Audio Handling Enhancements**
   - ✅ Add ring buffer + PCM publisher (`voiceAudioChunk`) to `selfdrive/webcamd/webcamd.py`.
   - ✅ Integrate WebRTC VAD in `selfdrive/voiced/pipeline.py` for speech segmentation.
   - ✅ Embed the legacy `micd` sound-pressure metrics inside `selfdrive/voiced/mic_analyzer.py`, publishing `rawAudioData` and `soundPressure` at the original cadence.
   - ✅ Surface health via Params (`WebcamVoiceHealthy`, `WebcamDriverHealthy`) so the UI can distinguish audio vs. camera failures.

2. **Wake-Word Module**
   - Prototype openwakeword + custom “HELLO PILOT” profile using LubanCat microphone recordings.
   - Embed inference loop inside `webcamd` · ensure <10 % CPU on one A55 core.

3. **Transcription Worker**
   - **Phase 1:** Stand up `faster-whisper` tiny INT8 worker; benchmark 5 s clips (expect <3 s latency).
   - **Phase 2:** Port SenseVoice RKNN demo into a minimal Python binding (via `ctypes` or C++ helper). Compare accuracy on Thai/English mixed commands.

4. **Messaging & Control Glue**
   - Define new cereal schema for `voiceCommand`.
   - Add consumer in LLMD/driver stack to translate recognized phrases into lane-change/turn intents.

5. **Testing & Evaluation**
   - Automated unit tests for wake-word false positives/negatives using audio fixtures.
   - Benchmarks on RK3588 for latency + thermals; log RTF (real-time factor) like LubanCat `main.cc` sample does.
   - Field trials with in-car Thai/English command playlists.

6. **Documentation & UX**
   - Add UI toggle describing microphone usage (update translations in `selfdrive/ui/translations`).
   - Document wake-word usage and privacy controls in user guide.

## References
- `selfdrive/webcamd/webcamd.py` – USB webcam/mic daemon with RGA-accelerated NV12 conversion and `voiceAudioChunk` publication.
- `selfdrive/voiced/voiced.py` – wake-word gate, command capture, transcription dispatch, `voiceCommand` publishing, and micd-compatible sound-pressure metrics.
- `selfdrive/driverd/driverd.py` – RKNN-based driver monitoring scaffold producing `driverStateV2` from the same webcam feed.
- `system/manager/process_config.py` – enables `webcamd`/`voiced` on RK3588 when `USE_WEBCAM` is set.
- `pyproject.toml` – includes `pyaudio` and `webrtcvad` dependencies for capture/VAD.
- `system/webrtc/device/audio.py` – existing chunked capture pattern used as reference.
- `~/lubancat/lubancat_ai_manual_code/example/sense-voice/cpp/main.cc` – RKNN SenseVoice ASR sample with audio preprocessing and multilingual vocab.
