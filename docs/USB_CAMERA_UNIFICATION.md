# USB Camera Pipeline Unification Plan

This document tracks the refactor to move every USB-based video daemon (webcamd,
leftd, rightd, future MS2108 converters) onto the same capture/processing stack
that already powers the RK3588 CSI cameras. The goal is to kill all OpenCV
VideoCapture usage, share LubanCat’s zero-copy V4L2 patterns, and make low-light
features/IR upgrades available everywhere.

## Current State (2025-11-20)

- `selfdrive/webcamd/webcamd.py` now drives `/dev/video*` through the shared
  helper (`common/v4l2/usb.py`), feeds NV12 frames into VisionIPC, and runs the
  `ExposureController` for low-light/headlight handling. It also captures the
  webcam microphone (PyAudio), publishing `voiceAudioChunk` so `voiced` can
  handle wake words and Lane Change Assist confirmations.
- `selfdrive/leftd/leftd.py` and `selfdrive/rightd/rightd.py` have been ported
  to the same helper/exposure controller (with OpenCV as a fallback), so blind
  spot streams share the exact capture logic.
- LubanCat’s V4L2 example (`~/lubancat/embed_qt_develop_tutorial_code/v4l2Cam`)
  still informs the control presets. CSI camerad keeps its DMA-BUF path, while
  USB daemons reuse the centralized helper.

## Target Architecture

1. **Shared USB V4L2 module** – `common/v4l2/usb.py`
   - Wrap LubanCat’s ioctl sequence: open, set format/FPS, queue MMAP (or
     DMA-BUF when supported), dequeue/queue buffers.
   - Expose helpers for `read_frame_nv12()` and `get_frame_dmabuf()` so callers
     can plug into the existing RGA pipeline.
   - Include the control setters from the LubanCat example (`setExposure`,
     `setAutoExposure`, `setGain`, etc.) so day/night presets and low-light
     tuning live in one place.

2. **Common daemon base** – e.g. `selfdrive/webcamd/usb_daemon_base.py`
   - Handles Params, health flags, restart timers, Ratekeeper, VisionIPC buffer
     creation, frame id persistence, and low-light telemetry.
   - Consumes the shared USB V4L2 module, pushes NV12 frames through
     `openpilot.common.hwaccel.RGABackend`, and publishes through the requested
     Vision stream.

3. **Process-specific glue**
   - `webcamd`, `leftd`, `rightd` (and future MS2108 adapters) become thin
     wrappers that configure device path/resolution/FPS + stream type, then plug
     their analytics (driver monitoring, blind-spot detection) on top of the
     shared base class.
   - Low-light auto exposure is driven by the shared controller so every USB
     input can adjust gain/exposure in sync.

4. **Metadata & IR readiness**
   - Once the V4L2 capture is centralized, we can run the companion `UVCH`
     metadata nodes alongside the main stream for GPS/time overlays and future
     IR-control bits.
   - Swapping to IR-ready webcams only requires updating device-specific
     parameters (exposure ranges, LED GPIO toggles) while keeping the capture
     stack identical.

## Tasks

1. Extract USB V4L2 helper (ioctls + controls) from LubanCat example /
   `selfdrive/camerad/v4l2.py`.
2. Refactor `selfdrive/webcamd/webcamd.py` to use the helper and remove OpenCV.
3. Convert `leftd`/`rightd` to the shared base, unifying VisionIPC & health
   reporting.
4. Hook low-light telemetry into the new shared module (avg luma, “lowLight”
   flag) and publish through `webcamState` + side-camera states.
5. Add regression tests / lint coverage to ensure the shared capture stack stays
   aligned with camerad’s RGA pipeline.

## Voice / `voiced` re-enablement plan

The LubanCat SenseVoice example (`~/lubancat/lubancat_ai_manual_code/example/
sense-voice/cpp/main.cc`) already demonstrates a full RKNN speech pipeline (CMVN
load, vocab parsing, audio preprocessing). To bring voice commands back online
while the USB camera refactor is underway:

1. **Audio capture inside webcamd**
  - Add a PyAudio/ALSA ring-buffer thread that opens the webcam’s ALSA node
    (`hw:*`), records 16 kHz mono, and publishes `voiceAudioChunk` just like
    the original plan in `docs/subsystems/voice_command_pipeline.md`.
  - Keep the thread pinned to LITTLE cores (<10 % CPU) so driver monitoring is
    unaffected.
  - Target wake phrases **“Hi Pilot”** and **“Hello Pilot”** exactly (per
    current UX) when feeding the wake-word detector so the LITTLE-core loop
    only fires on those greetings.
  - For confirmations, the flow stays CPU-light: wake with **“Hi/Hello Pilot”**,
    then say the neutral **“Pilot OK / OK Pilot”** or, when prompted (e.g.,
    `preLaneChange`), skip the wake word and respond directly. Successful
    matches publish a generic `voiceCommand` intent (default `voice_ok`) any
    module can consume; for LCA the direction is inferred from the active
    blinker.

2. **Restore `voiced` process**
   - `selfdrive/voiced/voiced.py` is live again (wake-word + transcription +
     LCA confirmations) and runs whenever `USE_WEBCAM=1`.
   - Wake-word detection stays on an A55 core; transcription can use
     `faster-whisper` tiny INT8 today or the AXCL path below.

3. **AXCL transcription (SenseVoice)**
   - Convert the LubanCat SenseVoice ONNX into AXCL format (follow
     `sensevoice.h`, `process.cc`, etc.) and add a wrapper under
     `selfdrive/modeld/vision/`.
   - Optionally split encoder/decoder to keep CPU fallback seamless; long term,
     move to full AXCL to eliminate A76 usage.

Tracking these voice items alongside the USB camera work ensures webcamd +
voiced migrate to the shared capture base without losing wake-word or Thai ASR
coverage.

Tracking this here ensures every code drop keeps marching toward the same
architecture and hardware behavior across driver monitoring and blind-spot
daemons.
