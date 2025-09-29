# RK3588 Turn-Signal Camera Overlay – Feasibility Notes

## Existing Capabilities
- **Default On-road Layout** – `selfdrive/ui/qt/onroad/onroad_home.cc` builds a stacked layout with `AnnotatedCameraWidget` plus HUD overlays. RK3588 UI resolution is already clamped to 1600×600 in `system/ui/lib/application.py`, leaving room for picture-in-picture windows.
- **CAN Blinkers in UI** – `OnroadWindow::updateDpIndicatorStates` reads `carState.leftBlinker/rightBlinker` and the blind-spot flags. The turn indicators are already smoothed and painted, so they can drive overlay visibility without new messaging.
- **Vision Streaming Infrastructure** – Camera widgets consume frames through `VisionIpcClient` using `VisionStreamType` enums. `tools/webcam/camerad_rk3588.py` publishes NV12 frames for the road/wide cameras and emits the matching `FrameData` messages.
- **USB Capture Reference (Lubancat)** – `~/lubancat/embed_qt_develop_tutorial_code/Camera/Camera_Gstreamer/src/camerawidget.cpp` spawns `gst-launch-1.0 v4l2src device=/dev/video1 ! "video/x-raw,format=YUY2,width=1280,height=720,framerate=15/1" ! videoconvert ! fbdevsink`. This confirms the hardware can stream a USB V4L2 camera and provides a ready-made GStreamer pipeline we can adapt (swap `fbdevsink` for VisionIPC publishing).

## Gaps to Fill
- **No Stream Slot for Side Cameras** – VisionIPC only defines road / wide road / driver streams (`msgq_repo/msgq/visionbuf.h`). Add new enum values (e.g. `VISION_STREAM_SIDE_LEFT`, `VISION_STREAM_SIDE_RIGHT`) and propagate them through `visionipc_pyx.pyx`, the generated bindings, Cap’n Proto (`cereal/log.capnp` & `cereal/services.py`), and the Python `SubMaster` subscriptions.
- **Missing USB Capture Daemon** – We need a daemon similar to `rk3588_camerad` that opens a USB V4L2 device (`/dev/video*`), requests NV12, and publishes via `VisionIpcServer`. The lubancat GStreamer command can be embedded with `gi.repository.Gst` or replaced with OpenCV + manual NV12 validation. The daemon should emit a `sideCameraState` `FrameData` topic in sync with the VisionIPC buffers.
- **UI Overlay Widget** – Currently only the main camera widget is rendered. Introduce a small `CameraWidget` (or custom OpenGL quad) attached to the new Vision stream. Position it inside the existing stacked layout as a PIP overlay and toggle its `setVisible` flag when the relevant turn signal is active.

## Integration Plan
1. **VisionIPC & Cap’n Proto**
   - Extend `VisionStreamType` enums, regenerate Python bindings, and add `sideCameraState`/`sideWideCameraState` (if needed) to `cereal/services.py` with the desired frequency.
   - Re-run `scons -u -j$(nproc)` to regenerate Cap’n Proto & C++ headers.

2. **USB Capture Daemon (`sidecamerad`)**
   - Base code on `tools/webcam/camerad_rk3588.py` but enumerate USB devices (optionally configurable via params).
   - Configure pipeline: either wrap the lubancat command (`v4l2src ! videoconvert ! video/x-raw,format=NV12`) using GStreamer API or capture via OpenCV and convert to NV12 using the existing helpers.
   - Publish VisionIPC buffers under the new stream type and send the `FrameData` message with frameId/timestamps. Handle start/stop via `VisionIpcServer` just like `rk3588_camerad`.
   - Register the daemon in `system/manager/process_config.py` (e.g. `PythonProcess("sidecamerad", "tools.webcam.sidecamerad", ...)`) so Manager launches it on RK3588.

3. **On-road UI Overlay**
   - In `OnroadWindow` create child `CameraWidget` instances bound to `VISION_STREAM_SIDE_LEFT/RIGHT` and place them at fixed rectangles (e.g. bottom corners). Size can be ~320×240 to leave HUD room.
   - Reuse `dp_indicator_show_left/right` booleans to control visibility. Optional: apply alpha fade or animation in `paintEvent` for smoother transitions.
   - Ensure overlay respects existing `experimental_btn` and HUD; adjust z-order using the stacked layout.

4. **Optional Optimizations**
   - Pause the capture daemon when no blinkers are active by monitoring a shared param/event to save CPU.
   - If only one USB camera is available, duplicate the feed for both sides or swap device path dynamically based on CAN data.

## Validation Checklist
- Confirm VisionIPC publishes the new streams (use `tools/cabana` or debugging prints).
- Verify `sideCameraState` messages arrive in the UI SubMaster (`selfdrive/ui/ui.cc`).
- Toggle blinkers (bench CAN or actual vehicle) and observe overlay visibility; ensure base frame rate remains ≥20 fps.
- Run `tools/performance/rk3588_monitor.py` while both cameras stream to ensure CPU/GPU headroom remains acceptable.

With these changes the RK3588 unit can show a turn-signal-driven side camera overlay using the USB capture method demonstrated by the lubancat examples.

