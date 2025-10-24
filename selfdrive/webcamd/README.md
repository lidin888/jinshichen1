# webcamd

USB webcam + microphone daemon for RK3588 deployments.

Features:
- Scans `/dev/video*` to autodetect common USB 2.0 webcams (Logitech, generic UVC, etc.).
- Attempts multiple pixel formats (NV12/MJPG/YUYV/H264) and resolutions, falling back as needed.
- Uses RK3588 RGA hardware (via `openpilot.common.rga_pool`) to accelerate BGR→NV12 conversion whenever available, falling back to software automatically.
- Publishes driver-facing NV12 frames through VisionIPC (`VISION_STREAM_DRIVER`).
- Streams 16 kHz mono PCM audio via the `voiceAudioChunk` cereal service for the voice stack (recorded alongside standard logs).
- Tracks health through Params (`WebcamDriverReady`, `WebcamMicReady`) so higher layers can auto-disable features if the USB device drops.

Configuration knobs:
- `WEBCAM_DEVICE` / `WEBCAM_DRIVER_DEVICE`: preferred `/dev/videoX`.
- `WEBCAM_WIDTH` / `WEBCAM_HEIGHT` / `WEBCAM_FPS`: desired video settings.
- `WEBCAM_AUDIO_RATE`, `WEBCAM_AUDIO_DEVICE`, `WEBCAM_AUDIO_PACKET_TIME`: audio capture tuning.
- `USE_WEBCAM=1` in the environment enables `webcamd` (and `voiced`) via `system/manager/process_config.py`.
