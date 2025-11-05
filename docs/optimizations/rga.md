# RGA Optimization Tracker

This page consolidates the previous RGA consolidation, audit, minimal strategy, encoder integration, and deep-dive documents. Use it as the single source of truth for RK3588 RGA work.

## Overview

- Shared `openpilot.common.rga_pool` now hosts all Python-side RGA helpers.
- Camera daemons (`leftd`, `rightd`, `stereod`) consume the shared pool for YOLO preprocessing and NV12 conversion.
- Hardware library lives under `third_party/rga/` and is selected automatically on aarch64 builds.

## Current State

| Area | Status | Notes |
|------|--------|-------|
| Shared buffer pool | ✅ Consolidated | Camera daemons migrated away from bespoke helpers |
| Boundary validation | ✅ Implemented | Alignment checks, format validation, detailed logging |
| Modeld integration | ⏳ Pending | Needs RGA path to replace OpenCL preprocessing |
| Stereo shared buffers | ⏳ Pending | Shared YOLO buffer planned but not merged |
| DMA-BUF allocation | 🔴 Blocked | Existing Python fallback maps regular files; must issue DMA_HEAP ioctl |

## Critical Audit Findings

- **Fake DMA-BUFs**: `_allocate_dmabuf` currently opens `/tmp/rga_buffer` instead of issuing `DMA_HEAP_IOCTL_ALLOC`. RGA rejects those handles. Fix by wiring the real ioctl and mapping the returned fd.
- **Redundant `set_input_array` calls**: `leftd`/`rightd` call `resize_for_yolo()` (which already invokes `set_input_array`) and then call `set_input_array()` again before fetching NV12 buffers. Remove the duplicate to avoid extra copies.
- **Missing boundary checks** for some consumers (`camera.py`, `stereod.py`) were noted in the audit. Ensure every caller either relies on the internal validation or adds local guards.

## Minimal Shared Buffer Strategy

To keep RGA usage lean:

1. **Per-camera shared outputs**
   - `640x640 RGB`: feed stereod + blind-spot detectors
   - `512x256 NV12`: feed modeld
   - Livestream-specific size (720p/480p) when bandwidth mode demands it
2. **Avoid duplicate resizes**
   - Cache shared outputs inside `CameraRGAPool`
   - Expose cheap read-only views (numpy wrappers) for consumers that only read the data
3. **Skip unused work**
   - Stereo cameras do not need livestream resizes in aggressive bandwidth mode (stream disabled)
   - Side cameras can share the same YOLO buffer if frames are processed sequentially

This approach cuts RGA operations from five per frame to roughly three, saving ~40% latency.

## Encoder Integration Plan

Goal: pipe RGA-resized frames straight into the MPP encoder to support dynamic livestream resolutions.

- Extend `system/loggerd/encoder/mpp_encoder.{h,cc}` with optional RGA preprocessing guarded by `#ifdef __aarch64__`.
- Import VisionBuf DMA-BUF fds into RGA (`wrapbuffer_fd_t`) and write results to a cached pool sized by encoder targets.
- Honour the existing `EncoderSettings::target_width/height` fields to decide when to trigger the resize.
- Benchmark savings: 3–5 ms per frame per encoder, plus bandwidth reductions aligned with WebRTC modes.

## Next Steps

1. Implement real DMA-heap allocations and delete the temporary `/tmp/rga_buffer` fallback.
2. Finalise the shared YOLO buffer manager and remove redundant preprocessing in `leftd/rightd/stereod`.
3. Migrate `modeld` preprocessing to the shared pool, deprecating the OpenCL path.
4. Add soak tests that enable all cameras, livestream, and MPP encoders simultaneously to detect leaks or fd exhaustion.

By centralising this tracker we retire:
- `RGA_CONSOLIDATION_SUMMARY.md`
- `RGA_USAGE_AUDIT.md`
- `RGA_MPP_ENCODER_INTEGRATION.md`
- `RGA_OPTIMIZATION_MINIMAL.md`
- `RGA_DEEP_AUDIT_CRITICAL_ISSUES.md`
- The RGA-related findings from `COMPREHENSIVE_OPTIMIZATION_AUDIT.md`
