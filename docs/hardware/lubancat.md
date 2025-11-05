# Lubancat Reference Guide

The Lubancat RK3588 toolchains provide authoritative examples for camera capture, hardware accelerators, and RKNN workflows. This guide consolidates the most relevant patterns so contributors no longer need to cross-reference multiple markdown files.

## Repository Map

```
~/lubancat/
├── embed_qt_develop_tutorial_code/    # Qt + V4L2 / GStreamer samples
├── lubancat_ai_manual_code/           # RKNN, RGA, MPP reference implementations
└── lubancat_rk_code_storage/          # Miscellaneous board support examples
```

## Camera & Video Capture Patterns

- **V4L2 USB capture** (`embed_qt_develop_tutorial_code/v4l2Cam/v4l2cam.cpp`) shows the low-level ioctl sequence mirrored by our `USBCamera` wrapper in `selfdrive/leftd` and `selfdrive/rightd`.
- **GStreamer AHD pipelines** demonstrate reliable analog-to-digital capture strings; adapt them when we need to script gst-launch pipelines for debugging.
- **Qt multi-camera UI samples** illustrate frame compositing strategies for potential future overlays.

## Accelerator & Preprocessing References

- **RGA hardware resize** (`lubancat_ai_manual_code/dev_env/rknpu2/3rdparty/rga/`) provides the canonical `wrapbuffer_virtualaddr` + `imcheck` + `imresize` pattern used by our shared RGA pool.
- **MPP encoder demos** clarify how to wire DMA-BUF fds through the hardware H.265 encoder; align our loggerd integrations with these samples.
- **Memory allocators (MMZ)** examples inform the planned msgq memory-pool work.

## Recommended Workflow

1. Prototype with Lubancat samples directly on the RK3588 dev board.
2. Port successful snippets into `openpilot.common` or daemon-specific helpers.
3. Document deltas back here so new contributors see the rationale for each import.

This document supersedes `LUBANCAT_IMPROVEMENTS.md` and `LUBANCAT_REFERENCE_PATTERNS.md`.
