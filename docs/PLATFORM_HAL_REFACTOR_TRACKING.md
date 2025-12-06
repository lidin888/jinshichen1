# Platform HAL Refactor - Tracking

**Start Date**: 2024-12-06  
**Status**: 🟡 In Progress  
**Owner**: Platform/Hardware Team

---

## Goals
- Single source of platform defaults (core pools, camera/audio nodes, accelerators, model paths) via registry.
- All daemons/platform consumers use registry/model_paths/accel wrappers; no SoC hard-codes in daemons.
- New platform addition does not require daemon edits.

---

## Phase Summary
| Phase | Description | Status |
|-------|-------------|--------|
| 1 | Registry + platform configs (rk3588 default, rk3688 stub) | ✅ |
| 2 | Camera HAL unification (active daemons on shared HAL) | ✅ |
| 3 | Accel gating (RGA/MPP via platform/accel) | ✅ |
| 4 | Model path adoption across loaders/tools | 🟡 |
| 5 | Tooling/doc normalization | 🟡 |
| 6 | New platform onboarding workflow | ⚪ |

Legend: ✅ Complete | 🟡 In Progress | ⚪ Not Started

---

## Completed
- Registry: `EP_PLATFORM`, rk3588 config, rk3688 stub.
- Core pools: platform/env driven; voiced/loggerd/uploader/encoderd/camerad migrated.
- Camera: `webcamd`, `camerad`, `leftd`, `rightd` use `common.hardware.rk3588.camera.*` HAL.
- Audio: `webcamd`/`soundd` use platform defaults with overrides.
- Accel gating: `common/platform/accel.py` restricts RGA/MPP to RK3x; inference/hwaccel consumers updated.
- Model paths: capabilities + AX-M1 test use `common/platform/model_paths.py`; pp_liteseg demos use `/data/models`.
- Tooling: AXCL converters use `/data/models` deployment; branding/platform env cleaned (`EP_PLATFORM` only).

---

## In Progress / To Do
- Model loaders/scripts: route remaining loaders/converters (rknn/axcl tooling, model managers) through `common/platform/model_paths.py` instead of hardcoded paths.
- Tooling/doc cleanup: continue normalizing `/home/vcar/...` paths in active scripts (archives optional).
- Platform configs: flesh out rk3688 config when hardware defined; add others as needed.
- Guidance: add a short “platform integration” snippet to developer docs pointing to registry/model_paths/accel.

---

## Next Actions
1) Update remaining model loaders/scripts to use `model_paths` (e.g., rknn conversion scripts that still hardcode paths).  
2) Add developer doc snippet referencing registry/model_paths/accel adapters.  
3) Prepare rk3688 config once specs are known; add allocator selection when a new platform arrives.  
