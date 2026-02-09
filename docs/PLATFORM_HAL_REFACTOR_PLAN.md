# Platform HAL Refactor Plan (Single Source, Portable)

**Goal:** Make hardware/platform dependencies live in one place so adding new SoCs (e.g., RK3688, Qualcomm) doesn’t require touching every daemon. Keep daemons platform-agnostic and rely on a registry + platform adapters.

---

## Target Structure
- `common/platform/registry.py` — platform selector (`EP_PLATFORM`, default rk3588) returning a config object.
- `common/platform/<soc>/config.py` — per-SoC defaults (core pools, camera/audio nodes, accelerator IDs/models, dongle prefix).
- `common/platform/model_paths.py` — platform-aware model path resolver (with env overrides).
- `common/platform/accel.py` — platform gate for RGA/MPP and future accelerators (e.g., Qualcomm backends).
- `common/hardware/<soc>/camera/*` — SoC camera HAL (V4L2/USB/exposure).
- Shared acceleration (RGA/MPP) stays in `common/` but access goes through `platform/accel`.

---

## Current Status (rk3588)
- Registry: `EP_PLATFORM` selects rk3588 (rk3688 stub exists).
- Core pools: platform/env-driven; daemons updated (voiced/loggerd/uploader/encoderd/camerad).
- Camera: daemons (`webcamd`, `camerad`, `leftd`, `rightd`) import the shared RK3588 camera HAL.
- Audio: `soundd`/`webcamd` use platform hints with env overrides.
- Model paths: capabilities and AX-M1 test use `model_paths`; pp_liteseg demos use `/data/models`.
- Accel gate: `platform/accel.py` restricts RGA/MPP to RK3x platforms; consumers in inference/hwaccel updated.
- Branding: `EP_PLATFORM` only; EnhancedOpenPilot naming in active docs/translations.

---

## Remaining Gaps / Next Steps
1) **Model path adoption**: route remaining model loaders/downloaders (scripts, model managers) through `common/platform/model_paths.py`.
2) **Accel adapters**: if a new SoC uses different accelerators, add backends to `platform/accel.py` and hook consumers (RGA/MPP alternatives, Qualcomm, etc.).
3) **Camera defaults**: ensure all daemons pull camera node/format defaults via registry (env/param overrides stay).
4) **Tooling/docs cleanup**: continue normalizing paths to `/data/models` and registry defaults; leave archives unchanged unless needed.
5) **Platform configs**: flesh out rk3688 config when hardware is defined; add new `<soc>/config.py` without daemon changes.

---

## Guidance for Daemons
- Do **not** import SoC-specific modules directly; use:
  - `common/platform/registry.get_platform()` for defaults (camera/audio/model IDs/core pools).
  - `common/platform/model_paths.py` for model files (with env overrides).
  - `common/platform/accel.py` for RGA/MPP access.
- Keep env/Param overrides intact; registry provides defaults only.

---

## Definition of Done
- All active daemons and loaders use registry/model_paths/accel adapters.
- No hardcoded SoC paths or core IDs in daemons.
- Platform selection via `EP_PLATFORM` only.
- New platform addition limited to `<soc>/config.py` (plus optional accel/camera HAL) without daemon edits.
