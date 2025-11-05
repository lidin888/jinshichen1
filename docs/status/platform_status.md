# Platform Status & Backlog

This page replaces the separate backlog, implementation status, and audit documents. It captures what is shipping today, what still needs attention, and which legacy plans have been retired.

## Active Focus Areas

- **RGA integration** – Shared buffer pool landed; real DMA-heap allocations and modeld integration remain (see `docs/optimizations/rga.md`).
- **msgq zero-copy** – Runtime design defined, but bindings and buffer pools are pending (see `docs/optimizations/msgq.md`).
- **AX-M1 accelerator** – Blind-spot inference runs on AXCL; driver monitoring and soak testing outstanding (see `docs/hardware/ax_m1.md`).
- **Modeld preprocessing** – Replace the OpenCL path with shared RGA preprocessing so RK3588 uses DMA-BUF zero-copy end-to-end.
- **WebRTC bandwidth modes** – Loggerd exposes conservative/aggressive/premium profiles. Validate encoder resize once RGA-to-MPP bridge is ready.
- **Perception fail-safe plan** – Track stereod/leftd/rightd/webcamd resiliency work in `docs/status/perception_fail_safe_plan.md`.

## Recently Completed

- DMA-BUF migration across VisionIPC and camera capture.
- CPU affinity and scheduler policy tuned for RK3588 big.LITTLE topology.
- DEC/RED controller integration (`docs/eop/` package) with full documentation.
- AXCL runtime wrapper and model conversion scripts published under `tools/axcl/`.
- AXCL detector hardened to reject unsupported YOLOv5 configs.
- Stereod now publishes PP-LiteSeg segmentation flags when the model is provisioned.
- RK3588 regression suites re-enabled in CI harness (`msgq` symlink + test skips removed).
- Calibration height spread checks and waypoint handling parity with upstream applied.

## Outstanding Risks

| Area | Risk | Mitigation |
|------|------|------------|
| RGA DMA-BUF | DMA-heap allocator in place; validate across kernels | Exercise allocator on-target and monitor for compatibility issues |
| msgq bindings | Zero-copy API not exposed to Python | Land C++ wrapper + pybindings before flipping defaults |
| Legacy docs | Archived plans caused search noise | `docs/legacy/` removed; resurrect only when scoped |
| Hardware regressions | Lack of long-running soak tests | Add replay + livestream regression plan before release |
| AXCL YOLOv5 support | Detector raises `NotImplementedError` while configs allow YOLOv5 | Implement post-processing or disallow selection |
| RGA deprecation | Legacy helper removed | Shared pool is the only entry point |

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
| Clear location/nav calibration TODOs | `selfdrive/locationd/*`, `selfdrive/navd/navd.py` | Port upstream fixes for height spread & waypoint state |
| Address planner TODOs | `selfdrive/controls/lib/longitudinal_planner.py`, `selfdrive/pathd/pathd.py` | Implement VehicleModel lateral accel, intersection handling |
| TrackD occlusion overhaul | `selfdrive/trackd/TRACKD_OVERLAP_OCCLUSION.md` | Implement schema updates, confidence tracking, occlusion flags, and validation scenarios |
