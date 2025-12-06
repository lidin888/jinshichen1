# Platform Registry (Platform-Aware HAL Configuration)

Centralize SoC-specific defaults (core pools, camera/audio nodes, accelerator IDs) behind a registry so daemons stay portable as new platforms (e.g., RK3688) are added.

## Structure
- `common/platform/registry.py` — selects the current platform (env override), returns a platform config object.
- `common/platform/core_pools.py` — shared core-pool resolver for env overrides.
- `common/platform/rk3588/config.py` — RK3588 defaults (today’s platform).
- Future: add `common/platform/<new_soc>/config.py` without changing daemons.

## What belongs in the registry
- **Core pools**: default big/little/all core lists; env overrides via `select_platform_core_pool(...)`.
- **Camera defaults**: V4L2 node hints (road/driver/adjacent), pixel formats, exposure presets.
- **Audio defaults**: ALSA/I2S sink names (e.g., MAX98357/I2S0), mic capture hints, fallback policies.
- **Accelerator IDs**: AXCL/Hailo device names, model allocation hints (tie into inference allocation).
- **Platform IDs**: dongle prefix and any platform-specific params or paths.

## Usage (daemons)
- Import registry helpers instead of hard-coding RK3588 values.
- Use registry defaults as baselines; keep existing env/Param overrides intact.

Example (Python):
```python
from common.platform.registry import get_platform

p = get_platform()
audio_device = p.audio.default_sink  # ALSA/I2S hint for soundd
core_pool = p.cores.voice_pool()     # core list for voiced (env-aware)
```

Example (C++ via env):
- Daemons accept comma-separated env overrides; registry provides the default values per platform.

Audio override:
- `AUDIO_DEVICE` forces the sink in `soundd` (registry defaults used when unset).
Webcam audio hint:
- `WEBCAM_AUDIO_DEVICE` overrides the registry-provided capture hint; defaults come from platform config.

## Current status
- Helpers: `common/realtime.py` (core pools), `common/platform/core_pools.py`.
- Registry: `common/platform/registry.py`, `common/platform/rk3588/config.py`.
- Docs: `docs/CORE_POOLS.md` (affinity overrides), this file (registry overview).
- In progress: daemons pulling registry defaults (webcamd camera/audio hints, soundd sink hints).
- Pending: migrate remaining RK3588-specific defaults (accelerator alloc/model IDs, camera formats) and add the next platform stub.

## Next steps
1. Implement `registry.py` + `rk3588/config.py` with current RK3588 defaults.
2. Migrate one daemon (webcamd/camerad + soundd audio hints) to pull defaults from the registry.
3. Add a stub for the next platform (rk3688) to keep changes localized.
