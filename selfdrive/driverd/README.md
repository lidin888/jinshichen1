# driverd

Driver monitoring daemon for the RK3588 port. It consumes the driver-facing
`webcamd` stream, resizes frames to the legacy 1440×960 input format, and runs
an RKNN model (once provided) to populate `driverStateV2`. Until a converted
model is available, the RKNN wrapper falls back to a no-op implementation so the
rest of the pipeline keeps running.

## Files
- `driverd.py` – VisionIPC client + pre-processing + message publisher.
- `rknn_runner.py` – RKNN loader/inference stub. Drop your converted
  `driver_monitor.rknn` in `selfdrive/driverd/models/` and the runner will try to
  load it automatically.

## Notes
- Output stays fully compatible with upstream openpilot (`driverStateV2`), so
  `dmonitoringd` and the alert logic continue working unchanged.
- Frame resizing uses the RK3588 RGA hardware when available and falls back to
  OpenCV on error.
- Logging will warn if the RKNN runtime is not installed or the model file is
  missing; in that case the publisher emits low-confidence driver states.
