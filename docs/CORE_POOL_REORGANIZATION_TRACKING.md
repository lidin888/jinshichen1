# Core Pool Reorganization - Implementation Tracking

**Start Date**: 2024-12-06  
**Target Completion**: 2 weeks  
**Status**: 🟡 Phase 2 in progress

---

## Overview

Track migration of CPU affinity/pinning to platform-aware helpers so future SoCs (e.g., RK3688) can change core layouts without touching every daemon. Pattern follows `HAL_REORGANIZATION_TRACKING.md`.

**Goal**: Centralize core pool selection, remove hard-coded core IDs, and document env overrides per daemon.

---

## Phase Summary

| Phase | Description | Duration | Status |
|-------|-------------|----------|--------|
| **Phase 1** | Platform core pool helpers | Week 1 | ✅ Complete |
| **Phase 2** | Daemon migration to helpers | Week 1-2 | 🟡 In progress |
| **Phase 3** | Docs & validation | Week 2 | ⚪ Not Started |

Legend: ✅ Complete | 🟡 In Progress | ⚪ Not Started

---

## Phase 1: Platform Core Pool Helpers

**Status**: ✅ Complete

### Tasks
- [x] Add `resolve_core_pool` / `select_core_pool` in `common/realtime.py`
- [x] Add platform wrapper `common/platform/core_pools.py`
- [x] Document usage in `common/hardware/rk3588/README.md`

### Validation
- [x] Pools resolve big/little/all from sysfs on RK3588
- [x] Custom lists (e.g., `0,1,2`) accepted

---

## Phase 2: Daemon Migration

**Status**: 🟡 In progress

### Completed
- [x] `voiced` → `select_core_pool` (`VOICE_CORE_POOL`)
- [x] `uploader` → env pool (`UPLOADER_CORE_POOL`)
- [x] `loggerd` → env pool (`LOGGERD_CORE_POOL`)
- [x] `encoderd` → env pool (`ENCODER_CORE_POOL`)
- [x] `camerad` → env pool (`CAMERAD_CORE_POOL`)

### To Do
- [ ] Audit remaining processes for hard-coded `sched_setaffinity` or `util::set_core_affinity`
- [ ] Migrate any stragglers to `select_core_pool` (Python) or env-driven lists (C++)

### Validation
- [ ] Boot with defaults (no env overrides) and confirm processes start on detected pools
- [ ] Override pools via env on RK3588 and confirm affinity applied
- [ ] Verify no regression in timing-sensitive daemons (camerad/encoderd)

---

## Phase 3: Docs & Testing

**Status**: ⚪ Not Started

### Tasks
- [x] Add a short “Core Pools” doc (`docs/CORE_POOLS.md`)
- [x] Document env overrides per daemon
- [ ] Optional: add a debug script to print affinities at startup

### Validation Criteria
- [ ] Documentation lists all core-pool envs and defaults
- [ ] Affinity audit shows no hard-coded core IDs remain

---

## Next Steps

1. Audit for remaining hard-coded affinities and migrate to helpers.  
2. Add doc snippet listing core-pool envs (`VOICE_CORE_POOL`, `LOGGERD_CORE_POOL`, `ENCODER_CORE_POOL`, `CAMERAD_CORE_POOL`, `UPLOADER_CORE_POOL`, etc.).  
3. (Optional) Add a small diagnostic to log selected cores at daemon start for on-device checks.
