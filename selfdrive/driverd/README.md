# driverd

Driver monitoring daemon for the RK3588 port. Consumes the driver-facing
`webcamd` stream, runs RKNN-based face detection, and publishes a unified
`driverStateV2` message combining both raw neural network outputs and processed
attention tracking state.

## Architecture

Unlike upstream openpilot which splits driver monitoring across two processes
(`dmonitoringmodeld` → `dmonitoringd`), this implementation **unifies both**:

```
driverd.py (single process)
├─> RKNN face/eye detection (raw NN outputs)
├─> AttentionTracker (attention scoring + events)
└─> Publishes unified driverStateV2 (raw + processed)
```

This eliminates the redundant `driverMonitoringState` message and simplifies
the architecture while maintaining full compatibility with the openpilot alert
and control systems.

## Features

### Attention Monitoring
- **60s warning**: No face detected → `promptDriverUnresponsive` event
- **120s critical**: Continued unresponsiveness → `driverUnresponsive` event + 60 km/h speed cap
- **Steering interaction**: Resets attention timer (cancels alerts)
- **Force deceleration**: `awarenessStatus = -0.1` triggers gradual braking via controlsd

### Message Contents

`driverStateV2` includes:
- **Raw NN outputs**: `faceProb`, `eyeProb`, `faceOrientation`, etc.
- **Processed tracking**:
  - `faceDetected` (bool)
  - `isDistracted` (bool)
  - `awarenessStatus`: `1.0` (OK) → `0.5` (warning) → `-0.1` (critical)
  - `events[]`: List of driver monitoring events for alert system
  - Pose offsets, RHD detection, etc.

## Files

- `driverd.py` – Main daemon: VisionIPC client, preprocessing, RKNN inference, attention tracking, message publishing
- `rknn_runner.py` – RKNN loader/inference wrapper. Drop `driver_monitor.rknn` in `selfdrive/driverd/models/` for automatic loading

## Integration

### Subscribers
1. **selfdrived.py** (state machine)
   - Consumes `driverStateV2.events`
   - Adds events to alert system
   - Creates UI alerts via `selfdriveState`

2. **controlsd.py** (control loop)
   - Reads `driverStateV2.awarenessStatus`
   - Triggers force deceleration when `< 0`

### Event Alerts (selfdrive/selfdrived/events.py)
- `preDriverUnresponsive`: Small warning "Touch Steering Wheel: No Face Detected"
- `promptDriverUnresponsive`: Medium alert "Touch Steering Wheel / Driver Unresponsive" + chime
- `driverUnresponsive`: Full-screen critical "DISENGAGE IMMEDIATELY / Driver Unresponsive" + warning sound

## Implementation Notes

- **RGA acceleration**: Frame resizing uses RK3588 RGA hardware when available, falls back to OpenCV
- **Graceful degradation**: Without RKNN model, publishes low-confidence states to keep pipeline running
- **Speed cap enforcement**: Sets `WebcamDriverSpeedCap` param to 16.6667 m/s (60 km/h) at critical stage
- **Runs on little cores** (A55): Driver monitoring is not control-critical

## Model Deployment

1. Convert model on x86_64: `python3 tools/rknn/convert_models.py`
2. Copy `driver_monitor.rknn` to `selfdrive/driverd/models/`
3. Restart driverd - will auto-detect and load model
