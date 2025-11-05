# Platform Status & Backlog

This page replaces the separate backlog, implementation status, and audit documents. It captures what is shipping today, what still needs attention, and which legacy plans have been retired.

## Active Focus Areas

- **RGA integration** – Shared buffer pool landed; real DMA-heap allocations and modeld integration remain (see `docs/optimizations/rga.md`).
- **msgq zero-copy** – Runtime design defined, but bindings and buffer pools are pending (see `docs/optimizations/msgq.md`).
- **AX-M1 accelerator** – Blind-spot inference runs on AXCL; driver monitoring and soak testing outstanding (see `docs/hardware/ax_m1.md`).
- **Modeld preprocessing** – Replace the OpenCL path with shared RGA preprocessing so RK3588 uses DMA-BUF zero-copy end-to-end.
- **WebRTC bandwidth modes** – Loggerd exposes conservative/aggressive/premium profiles. Validate encoder resize once RGA-to-MPP bridge is ready.

## Recently Completed

- DMA-BUF migration across VisionIPC and camera capture.
- CPU affinity and scheduler policy tuned for RK3588 big.LITTLE topology.
- DEC/RED controller integration (`docs/eop/` package) with full documentation.
- AXCL runtime wrapper and model conversion scripts published under `tools/axcl/`.

## Outstanding Risks

| Area | Risk | Mitigation |
|------|------|------------|
| RGA DMA-BUF | Fake `/tmp` fallback breaks zero-copy claims | Implement proper `DMA_HEAP_IOCTL_ALLOC` call |
| msgq bindings | Zero-copy API not exposed to Python | Land C++ wrapper + pybindings before flipping defaults |
| Legacy docs | Archived plans caused search noise | `docs/legacy/` removed; resurrect only when scoped |
| Hardware regressions | Lack of long-running soak tests | Add replay + livestream regression plan before release |
| AXCL YOLOv5 support | Detector raises `NotImplementedError` while configs allow YOLOv5 | Implement post-processing or disallow selection |
| RGA deprecation | `selfdrive/camerad/rga_resize.py` still importable | Remove or hard-error to enforce `RGAPool` use |

## Retired / Archived Plans

- Legacy multi-camera fusion plans under `docs/legacy/` (PyQt UI migration, phased porting timelines) have been removed. Reintroduce them only with fresh scope.
- The old backlog checklists (`BACKLOG_STATUS.md`, `IMPLEMENTATION_STATUS.md`, `IMPLEMENTATION_VERIFICATION.md`, `COMPREHENSIVE_OPTIMIZATION_AUDIT.md`) are superseded by the focused trackers linked above.

## Next Updates

1. Close the open items listed in the RGA and msgq tracker docs.
2. Record commands and datasets used for validation (`./tools/op.sh replay`, bench runs) once the integrations land.
3. Trim any remaining references to removed documents in scripts or READMEs (`rg "BACKLOG_STATUS"` to confirm).
4. Revisit this status page after the next milestone build to keep contributors aligned.

## Active Task Tracker

| Task | Location | Notes |
|------|----------|-------|
| Migrate modeld preprocessing to RGA | `selfdrive/modeld/modeld.py` | Replace `DrivingModelFrame.prepare` with shared `RGAPool` pipeline |
| Finish AXCL YOLOv5 post-processing | `selfdrive/modeld/vision/yolo_axcl.py` | Remove `NotImplementedError` for yolov5-seg or gate configs |
| Add PP-LiteSeg ground segmentation | `selfdrive/stereod/stereod.py` | Publish segmentation mask and set `hasSegmentation=True` |
| Restore RK3588 regression suites | `selfdrive/test/test_onroad.py`, `selfdrive/test/test_updated.py`, `selfdrive/sensord/tests/test_sensord.py` | Remove skip markers and adapt to RK3588 |
| Clear location/nav calibration TODOs | `selfdrive/locationd/*`, `selfdrive/navd/navd.py` | Port upstream fixes for height spread & waypoint state |
| Address planner TODOs | `selfdrive/controls/lib/longitudinal_planner.py`, `selfdrive/pathd/pathd.py` | Implement VehicleModel lateral accel, intersection handling |
| Retire deprecated RGA module | `selfdrive/camerad/rga_resize.py` | Delete file or replace with assert to prevent legacy use |
