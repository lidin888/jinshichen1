# Webcam Driver Monitoring Integration Plan

## Goal
Run the upstream `dmonitoringmodeld` (driver pose & attention model) on frames produced by `selfdrive/webcamd/webcamd.py`, while keeping the LKAS/LLMD flow identical to upstream openpilot.

## Key References (upstream openpilot)
- `selfdrive/modeld/dmonitoringmodeld.py` – loads the TinyGrad driver-monitoring network, connects to `VisionStreamType.VISION_STREAM_DRIVER`, publishes `driverStateV2`.
- `common/transformations/model.py` – defines `DM_INPUT_SIZE = (1440, 960)` and calibration intrinsics that the model expects.
- `selfdrive/modeld/models/commonmodel.{h,pyx}` – `MonitoringModelFrame` handles the OpenCL conversion from raw NV12 frames to the 1440×960 model input.
- `selfdrive/monitoring/dmonitoringd.py` & `helpers.py` – convert the model output into `driverMonitoringState` events/alerts.

## Differences When Using `webcamd`
1. **Input resolution / orientation**  
   USB webcams typically output 640×480, 960×540, 1280×720, or 1920×1080 NV12/MJPG/YUYV. Upstream code assumes the camera is the AR0231 (1928×1208) feeder with known fisheye intrinsics. We must generate the correct transformation to map from the webcam space into the 1440×960 driver model input.

2. **Lens model / intrinsics**  
   For most consumer webcams we treat the lens as a simple pinhole camera. We should:
   - Estimate focal length & principal point (via `cv2.calibrateCamera` or defaults based on FOV).
   - Construct an intrinsic matrix `K_usb` and derive the warp `W = dmonitoringmodel_intrinsics @ inv(K_usb)`.
   - Feed that warp into `MonitoringModelFrame.prepare` instead of the stock `_os_fisheye`/`_ar_ox_fisheye` pair.

3. **Format conversion**  
   We already use RK3588 RGA in `webcamd` to emit NV12 frames. To keep `MonitoringModelFrame` happy we need the raw NV12 frame **before** resizing – preferably at the camera’s native resolution. When resizing to 1440×960 we should stay in NV12 space and avoid extra BGR conversions.

4. **Recording & Replay**  
   `webcamd` already publishes `driverCameraState` VisionIPC buffers; loggerd includes them via the dedicated `driverEncode*` services. No extra work is needed for replay beyond ensuring `driverStateV2`, `driverMonitoringState`, and the new `voiceAudioChunk`/`voiceCommand` streams are logged (already done by marking them `should_log` in `cereal/services.py`).

## Proposed Implementation Steps
1. **Instrument intrinsic detection**
   - Extend `webcamd` to probe the chosen resolution & FOV, compute an approximate horizontal FOV via `v4l2-ctl` queries or user configuration (`WEBCAM_FOV_DEG` env var), and store a pinhole intrinsic (`f = 0.5 * width / tan(FOV/2)`).
   - Publish the intrinsics through Params (e.g., `WebcamDriverIntrinsics` JSON) so `driverd` can consume them.

2. **RKNN driver monitoring process (`selfdrive/driverd`)**
   - Port the logic from `dmonitoringmodeld.py` into a new `driverd` module, replacing the AR0231-specific transform with a pinhole warp generated from the webcam intrinsics above.
   - Drop the converted RKNN model under `selfdrive/driverd/models/driver_monitor.rknn` and use the RKNN runtime for inference.
   - Publish `driverStateV2` exactly like upstream; expose wheel-on-right probability and 512-dim feature vector for `dmonitoringd`.

3. **Hook into monitoring pipeline**
   - Launch `driverd` alongside `webcamd` when `USE_WEBCAM` is set.
   - Keep `selfdrive/monitoring/dmonitoringd.py` untouched so downstream alert logic works without modification.

4. **Calibration & tuning**
   - Provide a calibration UI (reuse `driver_camera_dialog.py`) to allow users to center the face.
   - Store learned offsets in Params (`DriverPoseOffset`, etc.) just like the upstream process.

5. **Fallback / Safety**
   - If the intrinsic estimation fails, default to a conservative transform (center crop + scale to 1440×960).
   - Log warnings and disable driver monitoring gracefully instead of crashing.

## Mic / Voice Alignment
`voiced` already encapsulates the microphone capture and voice-command transcription. To stay close to upstream micd:
- Reuse `system/micd.calculate_spl` / `apply_a_weighting` inside the audio pipeline so sound-pressure stats remain available.
- Continue publishing `rawAudioData` segments for logging.
This keeps the UI’s sound-level meter functional while sharing the same audio stream for voice commands, allowing older `micd` consumers to be disabled safely.

## Health Signaling
- `driverd` updates `WebcamDriverHealthy` based on face-detection confidence so the UI/teleop stack can distinguish camera outages from audio outages.
- `voiced` updates `WebcamVoiceHealthy` whenever fresh `voiceAudioChunk` data arrives; if the stream stalls the flag drops, allowing downstream code to alert or fall back.

## Summary
By reusing the upstream TinyGrad driver-monitoring model with a webcam-specific warp and leaving the higher-level monitoring stack unchanged, we get full feature parity (drowsiness alerts, right-hand-drive detection, etc.) while supporting commodity USB 2.0 webcams. The remaining work is largely in parameterising the camera intrinsics and wiring the model runner alongside the existing `voiced` audio infrastructure.
