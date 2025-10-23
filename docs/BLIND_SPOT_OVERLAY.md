# Blind-Spot Camera Overlay

This note documents the RK3588 blind-spot camera pipeline after the overlay was unified into a single widget that swaps between the left and right streams based on the active turn signal.

## Overview

```
┌─────────────────────────────────────────────┐
│            On-road View (1024×600)          │
│ ┌────────────┐                    ┌───────┐ │
│ │ CameraOver-│                    │       │ │
│ │ lay (left) │   Main Road Feed   │       │ │
│ │ 250×150    │    (full frame)    │       │ │
│ └────────────┘                    └───────┘ │
└─────────────────────────────────────────────┘
```

### Key behaviours

- USB capture daemons (`selfdrive/controls/leftd.py`, `rightd.py`) publish NV12 frames to `VISION_STREAM_REAR_LEFT` / `VISION_STREAM_REAR_RIGHT`.
- The overlay (`selfdrive/ui/pyqt5/widgets/camera/camera_overlay.py`) starts VisionIPC threads for both streams and exposes `set_active_side('left'|'right'|None)`.
- `OnroadView` listens to `carState` updates and flips the overlay to the left or right position when the corresponding blinker is active. If both blinkers are on, it leaves the previous side visible.

## Integration points

1. **VisionIPC enums** – new rear stream types are declared in `msgq_repo/msgq/visionipc/visionbuf.h` and `visionipc_pyx.pyx`.
2. **Cereal services** – `cereal/services.py` and `cereal/log.capnp` expose `rearLeftCameraState` / `rearRightCameraState` for logging.
3. **Process manager** – `system/manager/process_config.py` keeps `leftd` and `rightd` running on-road only.
4. **UI** – `selfdrive/ui/pyqt5/views/onroad_view.py` owns the overlay lifecycle; the widget itself lives in `selfdrive/ui/pyqt5/widgets/camera/camera_overlay.py`.

## Hardware notes

- Default devices: `/dev/video2` (left), `/dev/video3` (right)
- Expected format: YUYV 1280×720 @ 15 fps
- Overlay output is rendered at 250×150 with smooth scaling

## Testing checklist

1. Confirm cameras appear (`ls /dev/video*`).
2. Run `python3 -m selfdrive.controls.leftd` to ensure capture succeeds.
3. From the UI, toggle turn signals and verify the overlay moves to the correct corner and hides when inactive.
4. Monitor `journalctl -u comma -f` for FPS or error logs from the overlay/daemons.
