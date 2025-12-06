# Core Pool Selection (RK3588 and future platforms)

Platform-aware CPU pinning is centralized in `common/realtime.py` and `common/platform/core_pools.py`. Core clusters are auto-detected from sysfs; env vars override defaults without hard-coding core IDs.

## Env overrides (current daemons)
- `VOICE_CORE_POOL` — `voiced` (default: `little`)
- `LOGGERD_CORE_POOL` — `loggerd` (default: `0,1,2,3`)
- `ENCODER_CORE_POOL` — `encoderd` (default: `3`)
- `CAMERAD_CORE_POOL` — `camerad` (default: `6`)
- `UPLOADER_CORE_POOL` — `loggerd/uploader` (default: `little`)
- `RECORDER_CORE_POOL` — recorder helpers in `common/realtime.configure_recorder_process` (default: `little`)

Accepted values:
- `little` | `big` | `all`
- Comma-separated core list, e.g., `0,1,2`

## Helpers
- `select_core_pool(env_var, default)` (Python) — maps env → detected cluster or explicit list.
- `select_platform_core_pool(env_var, default)` (Python) — platform wrapper for future SoCs.
- C++ processes accept comma-separated env lists and fall back to platform defaults.

## Rationale
- Keep affinity portable across RK3588 and upcoming RK3688 without editing every daemon.
- Reduce risk of regressions when core numbering or cluster layout changes.
