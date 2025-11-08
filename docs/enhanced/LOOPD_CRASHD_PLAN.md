# Loopd + Crashd Recording Plan (Ubuntu 22.04 RK3588)

## 🎯 Objectives
- Remove the legacy “dashcam mode” concept – openpilot always runs full controls on-road; loopd/crashd simply add recording.
- Provide two new on-road-only recorders:
1. **loopd** – continuous wide-road camera loop (target 2 minute segments) using RK3588 hardware H.264. No telemetry overlays or metadata are injected; this daemon is pure “road view” capture so its encoded stream stays as lightweight as possible.
2. **crashd** – IMU-triggered capture of the annotated UI feed (speed/trajectory/plates) plus surrounding logs. Crashd is the canonical source of telemetry-rich evidence (speed, G-force, OP engagement, driver overrides, license plate zoom, pedal percentages).
3. **snapd** – on-demand “snapshot” recorder driven by `altButton2` (future multi-function button). Mirrors crashd’s evidence bundle (1 min pre + 1 min post, plate zoom, telemetry) but triggered manually by the driver.
- Require a mounted external SD card for both recorders; the UI toggle only enables/disables recording if storage is available.

## 🔧 Legacy Cleanup Scope
- ✅ **2025-11-07:** Removed all runtime dashcam mode logic (card.py passive gating, selfdrived alerts/short-circuit, opendbc interfaces/docs). Recording toggle groundwork now sits on top of standard on-road behavior.
1. **Car params & passive flow**
   - Remove `dashcamOnly` usage from `opendbc` (`car.capnp`, `car/card.py`, `docs` references).
   - Drop `dashcamMode` alerts from `selfdrive/selfdrived/events.py` and the passive short-circuit (`selfdrive/selfdrived/selfdrived.py:170-172`).
   - Ensure `card.py` always sets `CP.passive` purely from controller availability (no dashcam flag).
2. **UI strings & docs**
   - Replace “dashcam mode” text in translations/README/changelog with “loop recording”.
   - Update `docs/status/*` sections that speak about dashcam toggles.
3. **Params & toggles**
   - Remove unused params like `RecordFront`/`RecordFrontLock` if no longer relevant after loggerd cleanup.

## 💾 External Storage Detection
- Add helper: `Paths.external_record_root()` returning `/media/<user>/eop_recorder` (override via `RecordingStoragePath` param).
- Implement centralized helpers in `system/hardware/storage.py` so every subsystem uses the same logic to discover usable SD roots. Hardwared now consumes this helper to publish:
  - `deviceState.externalStoragePresent` (bool)
  - `deviceState.externalStorageFreePercent`
  - `deviceState.externalStoragePath`
- Manager mirrors these into Params (`ExternalStoragePresent`, `ExternalStorageFreePercent`, `ExternalStoragePath`) so UI/process gating logic can react without re-subscribing to `deviceState`. A new `RecordersEnabled` param represents the user toggle so future daemons can check both toggle + storage availability (`recorders_allowed` helper in `process_config.py`).
- Manager uses these to gate loopd/crashd start and set offroad/onroad alerts (“Insert SD card to enable recording”).
- When SD missing or below threshold, both daemons pause automatically and the UI shows “Recording Paused (No Storage)”.
- **UI grounding:** the on-road record toggle now reads `ExternalStoragePresent` and disables itself / forces `RecordersEnabled` off when no SD card is available (“Insert SD card to enable recording” tooltip), preventing accidental activation without storage. The toggle now controls the new `RecordersEnabled` param that future daemons will consume.
- **Hardware compatibility:** verified on RK3588 dev boards using the LubanCat SD-Card reference path (`/media/<user>/eop_recorder`); any SD card recognized by Ubuntu 22.04 RK3588 (e.g., SanDisk Extreme PRO per LubanCat guidance) works with this flow.

## ⚙️ RK3588 Acceleration Interface
- `common/rga_pool.py` (wrapped by `common.hwaccel.rga`) remains the shared 2D pipeline, and we now mirror that pattern with `common/mpp_pool.py` + `common.hwaccel.mpp` for hardware encoders.
- Both layers expose pool+interface constructs so crashd/loopd/snapd can request acceleration without poking encoderd internals directly. (✅ Added in Phase 1 groundwork.)
- Future daemons reserve encoders through `common.hwaccel.mpp.MPPEncoderBackend` (using `reservation_only=True` when they only need capacity planning) and pass the exported args/metadata into VideoWriter/encoderd, keeping RK3588-specific details in one place.

## 🧠 Shared Packet Buffer Architecture (New)
- Rather than decoding/encoding video in Python, we will subscribe to the existing HEVC streams (`roadEncodeData`, `wideRoadEncodeData`) that encoderd already produces. A new lightweight **packet ring buffer** process will:
  - Keep ~60 s of encoded packets (timestamp + GOP markers) in memory per stream.
  - Append another ~60 s of packets after any trigger (IMU, altButton2) before finalizing a clip.
  - Run on the little cores (A55 cluster), mirroring the RK3588 resource-isolation patterns we use in `~/lubancat` demos, so the big cores remain free for ADAS workloads.
- A dedicated daemon `packetd` (running on LITTLE cores) subscribes once to `roadEncodeData`/`wideRoadEncodeData` and republishes them on lightweight `recordingRoadPackets`/`recordingWidePackets` services so recorders never talk to encoderd directly, avoiding any changes to camerad/stereod/leftd/rightd or their data streams.
- **UPDATE (2025-11-08):** `annotated_renderer` now publishes NV12 frames via VisionIPC; encoderd’s RK3588 MPP path encodes them as `uiEncodeData`, and packetd fans that out to `recordingUiPackets` (falling back to road packets only if the UI feed is offline).
- crashd, snapd, and loopd will all consume this buffer so **one source of truth** feeds every recorder without taxing the CPU.
- When overlays (speed/plate/G) are required, we only composite tiny tiles (telemetry strip + plate zoom) via RGA/GPU and mux them with the original HEVC packets—no full-frame re-encode on the big cores.

## ⚙️ Resource Optimization Strategy
- **Process pinning:** packet buffer + snapd/crashd housekeeping threads will be pinned to the LITTLE_CORES (A55) using the same realtime helpers from lubancat (`config_realtime_process(LITTLE_CORES, …)`), ensuring the A76 cluster is reserved for selfdrive/model workloads.
- **UPDATE (2025-11-08):** packetd, annotated_renderer, loopd, crashd, and snapd now call the shared `configure_recorder_process()` helper (default LITTLE cores, override via `RECORDER_CORE_POOL`) so the whole recorder stack stays on the low-power cluster without hard-coding CPU IDs.
- **Zero-copy flow:** all recorders interact with DMA-BUF-backed NV12 frames or HEVC packets; any overlays (plate zoom, telemetry strip) are rendered via RGA/GPU only when needed, keeping CPU usage minimal.
- **Shared telemetry:** plated daemon already produces the plate bounding boxes; crashd/snapd reuse those messages instead of re-running neural nets, further reducing compute load.
- **On-demand snapshots:** snapd will reuse the shared HEVC packet buffer and plate metadata so manual triggers (altButton2) remain low overhead and capture the same 1 min pre/post context.

## 🚨 crashd Design
1. **Trigger logic**
   - Subscribe to `accelerometer`, `gyroscope`, `carState`, `deviceState`.
   - Maintain a bounded deque (size scaled with `deviceState.memoryUsagePercent`) of IMU + pose samples.
   - Trigger when filtered acceleration & jerk exceed thresholds while `vEgo` > configurable minimum and IMU data is valid.
2. **Rendering**
   - Reuse `AnnotatedCameraWidget` drawing path by running a headless Qt/OpenGL renderer (QOffscreenSurface).
   - Feed frames via `VisionIpcClient("camerad", VISION_STREAM_ROAD)` and render overlays (speed, lanes, SOC, license plates).
3. **Encoding / Evidence bundle**
   - Use the shared `MPPEncoderBackend` to keep a small encoder reservation running continuously; maintain an in-memory ring buffer (configurable, default 60 s) of recent GOPs so the IMU trigger can rewind without re-encoding. Default accel threshold will be tuned around **4 g** (configurable via `CrashdAccelThresholdGs`) to avoid false positives while still capturing severe impacts.
   - After a trigger, continue buffering for another window (~60 s) before finalizing the clip. Concatenate `pre_buffer + post_buffer` into `${EXTERNAL_ROOT}/crashd/<route>/<timestamp>.mp4` so every event contains at least one minute of context before/after the impact.
   - When the clip is saved, capture the latest license-plate detection from the plated daemon, crop/zoom it via `PlateRGAInterface`, and store the zoomed image + metadata (speed, peak g, jerk, openpilot engagement state) alongside the video. Generate a small telemetry overlay strip (`telemetry_overlay.png`) summarizing speed/G/driver overrides so investigators have an “on-screen” view without re-encoding the main clip. (True in-stream overlays would require modifying encoderd’s EGL/RGA pipeline and are out-of-scope for the recorder daemons.)
   - Copy companion `rlog.zst`/`qlog.zst`/camera HEVC files by reading `Params["CurrentRoute"]` and mark segments with `user.preserve`.
4. **Telemetry**
   - Add new cereal message `CrashEvent` (fields: severity, accelPeakGs, jerkPeak, vEgo, files, storage status).
   - UI/offroad “Recent Events” list reads from `CrashEvent` stream.
   - Bundle openpilot engagement state and driver override metrics (gas/brake/steering torque, pressed flags) in the metadata JSON for every clip so accident reconstruction can see who was in control.

## 🔁 loopd Design
1. **Process**
   - Standalone native daemon (C++ preferred) tied to `only_onroad` state.
   - Connect to `VISION_STREAM_WIDE_ROAD` via `VisionIpcClient`; fallback to `VISION_STREAM_ROAD` if wide cam unavailable.
2. **Encoding**
   - Reuse the shared HEVC packet buffer (preferring `wideRoadEncodeData`, falling back to `roadEncodeData`) so loopd simply dumps the already-encoded stream to disk—no re-encode on the CPU.
   - Segment duration configurable via `LoopdSegmentSeconds` (min 60, max 300, default 120). Files go to `${EXTERNAL_ROOT}/loopd/loop_<timestamp>.h265` and are rotated while respecting `LoopdMaxSizeGB`.
   - **NEW (2025-11-08):** Loopd now reserves an encoder handle through `common.hwaccel.mpp.MPPEncoderBackend` the moment it detects stream width/height, so migrating to a hardware-encoded loop path later only requires swapping the backend mode from reservation-only to full encode.
3. **Ring buffer**
   - Track total size and delete oldest segments when exceeding `LoopdMaxSizeGB`.
   - Support manual retention via `user.preserve` xattr if user marks a clip in the UI.
4. **State publication**
   - New cereal message `LoopdState` (enabled/recording flags, active stream, current segment, age, storage usage) published by loopd every second via the shared packet bridge so the UI/off-road diagnostics can monitor recording status in real time.
5. **Telemetry scope**
   - Loopd deliberately avoids telemetry overlays or metadata ingestion; its only responsibilities are segment rotation and lightweight health publication via `LoopdState`.
6. **Health metrics (NEW)**
   - `LoopdState` now carries `segmentCount`, `lastDeletionAgoSec`, and `packetLagSec` so diagnostics/UI can confirm the writer is rotating files and keeping up with incoming packets. The body screen status pill surfaces these values (Segments / Trim / Lag) every five frames.

## 🖥️ UI / UX Updates
1. **Toggle behavior**
   - The existing record button sets a single param (e.g., `RecordingEnabled`). When true *and* SD present, manager launches both loopd and crashd.
   - Button reflects three states: Enabled, Paused (no storage), Disabled.
2. **HUD badges**
   - On-road HUD now shows top-right recording pills (SD/LOOPD/CRASHD/SNAPD) with green/yellow/red colors based on the shared `recordersHealth` heartbeat.
   - When crashd saves a clip, briefly display “Crash clip saved (tap for details)”.
3. **Settings screen**
   - Deliberately minimal: only exposes the global `RecordersEnabled` toggle so users can enable/disable on-road recording. All other recording diagnostics live on-road.
4. **Body screen status (✅ 2025-11-08)**
   - Loopd status label is live on the body screen with color-coded Recording/Idle/Unavailable text.
   - Strings avoid printf tokens so translations work, and the widget handles missing `loopdState` gracefully.
5. **Telemetry responsibilities (NEW)**
   - Loopd UI surfaces only basic health info (storage use/stream/segment age); all telemetry overlays (speed, G, pedals, engagement state, plate zoom) remain exclusive to crashd/snapd assets so the background loop capture stays lightweight.
6. **Crash/Snap summaries (✅ 2025-11-08)**
   - Body screen shows the latest crashd/snapd evidence (route, age, preserved segments path) using the `LastCrashEvent` / `LastSnapEvent` summaries. Off-road controls remain limited to the global recording toggle.

## 🧱 Implementation Phases
1. **Phase 0 – Cleanup (✅ done 2025-11-07)**  
   - Removed dashcam-only code paths (`car/card.py`, `selfdrived`, opendbc docs/interfaces) and refreshed alerts/translations.
2. **Phase 1 – Storage plumbing (🚧 ongoing)**
   - Implement SD detection helper + hardwared publishing + manager/UI gating. (Helpers + DeviceState telemetry + record button gating complete; next subtask is process-level gating.)
3. **Phase 2 – Shared packet buffer (🚧 next)**
   - Implement the HEVC packet ring buffer running on LITTLE_CORES, expose a small API for crashd/snapd/loopd to request “1 min pre + 1 min post” windows without touching CPU-heavy codecs.
4. **Phase 3 – loopd MVP (🚧 ongoing)**
   - Standalone loop recorder with fixed settings (2-minute segments) that consumes `recordingWidePackets` directly. Next subtask: refactor writer to use shared RGA/MPP configuration helpers for future encoder migration (even though telemetry remains disabled here).
5. **Phase 4 – crashd MVP (🚧 in-progress)**
   - IMU trigger + annotated renderer + clip export + `CrashEvent`. The Python-based `annotated_renderer` daemon now renders speed/G/plate/override telemetry onto the road feed and encodes it as H.264 for crashd/snapd. Next subtask: migrate the encoder path to RK3588 MPP + expand UI tooling around the new evidence clips.
6. **Phase 5 – snapd MVP**
   - Manual snapshot recorder triggered by `altButton2`, reusing crashd’s buffer/export path without waiting for an IMU event. (Daemon scaffolded; pending packet buffer hookup.)
7. **Phase 6 – UI polish & settings (🚧 ongoing)**
   - Body screen loopd status indicator + translation cleanup landed (2025-11-08).
   - Recording toggle (off-road) & crash/snap on-road summaries landed (2025-11-08).
   - Next deliverables: none on off-road; on-road HUD complete, focus shifts to validation.
8. **Phase 7 – UI / diagnostics (🚫 skipped)**
   - Off-road clip viewer intentionally omitted per design choice; SD card remains the canonical review path. Future diagnostics work focuses on alerts/storage indicators only if needed.
9. **Phase 8 – Testing & Validation**
   - Unit tests (detector logic, ring buffer), integration tests (simulated IMU/snap triggers), on-device smoke tests on Ubuntu 22.04 RK3588 with SD insertion/removal.

## ✅ Success Criteria
- Openpilot never falls back to “dashcam mode”; controllers remain active regardless of recording state.
- With SD inserted and recording enabled, loopd continuously keeps the latest 1–5 minute clips without exceeding the configured size.
- Crash events produce annotated videos + logs within seconds of impact with correct preservation flags.
- UI clearly communicates recording state and pauses automatically when SD is missing/full.
- Documentation and translations contain no references to legacy dashcam mode.

## 🧼 RKNN-Only Model Pipeline Cleanup *(NEW)*
- **Motivation:** We already standardized on RKNN models for RK3588; lingering ONNX build steps (`selfdrive/modeld/SConscript`, `get_model_metadata.py`) still expected `.onnx` inputs and broke `scons` on Ubuntu 22.04. Removing the redundant ONNX flow also saves storage and avoids double toolchains.
- **Plan / Progress:**
  1. ✅ (2025-11-08) SConscript now trusts the tracked `_metadata.pkl` artifacts instead of trying to regenerate them from `.onnx`; `get_model_metadata.py` was deleted so no on-device ONNX tooling remains.
  2. ✅ (2025-11-08) `scripts/reporter.py` reads the `.pkl` metadata to surface checkpoints, so CI status tables no longer import `onnx`.
  3. ✅ (2025-11-08) `pyproject.toml`/`uv.lock` drop the `onnx` dependency entirely, keeping the runtime + dev env RKNN-only.
  4. 🚧 Follow-up (if we keep offline conversion docs) – ensure future docs clearly spell out the RKNN-only runtime flow; prune any stale references to `.onnx` artifacts inside device instructions.
  5. 🔜 When the next RKNN model drop happens, refresh the metadata `.pkl` files alongside the `.rknn` uploads. Phase 8 validation should include a `scons -u` smoke test on Ubuntu 22.04 RK3588 to guarantee no hidden ONNX paths remain.

- **Status:** In progress (runtime blockers cleared; documentation audit still pending but no longer blocks recorder work).

## 🔜 Loopd / Crashd / Snapd Next Jobs
- **loopd – Segment writer plumbing (✅ 2025-11-08):** MPP reservation + new LoopdState metrics landed (UI pill now shows Segments/Trim/Lag). Next phase is wiring retention controls + settings.
- **crashd – Hardware encoder upgrade:** replace the PyAV/libx264 stage within `annotated_renderer` with the shared MPP interface, then surface `video_stream=annotated_mpp` in metadata once hardware encoding is active.
- **snapd – Evidence parity (🚧 ongoing):**
   1. (✅ 2025-11-08) Plate zoom overlays now include speed/accel/openpilot/override text; metadata records accel_mps2/g.
   2. (✅ 2025-11-08) Snap event folders are marked `user.preserve` and copy the current route's raw segments (last few segments, copied asynchronously so the recorder thread stays responsive) into the evidence bundle.
   3. (✅ 2025-11-08) Manual snapshots now persist a `LastSnapEvent` summary (route/timestamp/segments path); the Body screen shows the latest snapshot timestamp + destination so drivers know evidence exists.
   4. (✅ 2025-11-08) Recording settings panel added (off-road ➜ EOP) with controls for crashd/snapd pre/post buffers, IMU thresholds, and segment-preservation toggles (`CrashdCopySegments`, `SnapdCopySegments`) plus a global `RecordersEnabled` switch.
   5. Next: surface manual snapshot metadata/off-road diagnostics and wire retention toggles into HUD badging if needed.
- **All recorders – watchdog metrics (✅ 2025-11-08):** `recordersHealth` heartbeat added (loopd/crashd/snapd publish packet lag + recording state); Body screen now surfaces Loopd/Crashd/Snapd health + storage status with color-coded severity. Next: extend off-road diagnostics/HUD badges if needed.

## 🧩 Crashd Annotated Renderer Plan
1. **Renderer daemon (✅ Python prototype 2025-11-08)**
   - `selfdrive/recording/annotated_renderer.py` subscribes to the road VisionIPC stream, composites speed/G/plate/override telemetry via OpenCV/RGA helpers, and encodes the annotated frames with PyAV/libx264. Output lands on `recordingUiPackets`, giving crashd/snapd a drop-in telemetry-burned stream.
2. **Encoder integration (✅ 2025-11-08)**
   - Annotated renderer now exports NV12 frames to its own VisionIPC server, and encoderd’s RK3588 MPP pipeline encodes them into the new `uiEncodeData` stream (no more PyAV/libx264). Crashd/snapd consume the hardware-baked packets via `recordingUiPackets`.
3. **Crashd consumption**
   - crashd/snapd now default to the annotated stream and automatically fall back to `recordingRoadPackets` if the renderer stops publishing.
4. **Resource isolation**
   - Renderer threads target LITTLE cores, and RGA-backed helpers (`PlateRGAInterface`) keep the zoom overlay inexpensive. Further optimizations (DMA-BUF ingestion, on-GPU text) remain on the hardware acceleration backlog.
5. **Testing**
   - Upcoming: long-form stress tests on Ubuntu 22.04 + RK3588 to validate SD hotplug, IMU/snap triggers, and CPU impact before flipping the default encoder to MPP.
