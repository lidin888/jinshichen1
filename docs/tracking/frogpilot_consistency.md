# FrogPilot Consistency Checklist

This document snapshots how EnhancedOpenpilot’s navigation stack compares to its FrogPilot origins. Each row explains the reference file(s), our current implementation, and any deltas or follow-ups required to stay 1:1 with the proven behaviour.

| Area | FrogPilot reference | EnhancedOpenpilot source | Status / Notes |
|------|---------------------|--------------------------|----------------|
| `navd` (Navigation Daemon) | `selfdrive/navd/navd.py` | `selfdrive/navd/navd.py` | ✅ Functional parity. We removed FrogPilot-only toggles (`frogpilotPlan`, API tokens) but the route computation (Mapbox params, stop-sign extraction) is otherwise identical. Keep watching for upstream FrogPilot changes (e.g., waypoint payload schema) since this file is vendor-copied. |
| `mapd` wrapper | `frogpilot/navigation/mapd.py` + `FrogPilot-Resources` manifest | `selfdrive/mapd/mapd.py`, `selfdrive/mapd/manifest_v2.json` | ✅ Hardening aligned with FrogPilot: we read the same version JSON, enforce SHA256 from the manifest, and add exponential retry/backoff events. Main delta is logging (`cloudlog`) instead of stdout. |
| MapLibre UI | `selfdrive/ui/qt/maps/*`, `assets/navigation/*` | `selfdrive/ui/qt/maps/*`, `selfdrive/assets/navigation/*`, `selfdrive/ui/qt/onroad/onroad_home.cc` | ✅ Port complete. The map panel loads the same layers (nav polyline, instructions, ETA, markers). We dropped FrogPilot-only favorites/home/work overlays and the map-style picker, so future merges should revisit those optional layers if desired. |
| NOO/Convoy gating | `selfdrive/pathd/noo.py`, `frogpilot/controls/lib/desire_helper.py` | `selfdrive/pathd/intent.py`, `selfdrive/pathd/lane_change.py`, `selfdrive/pathd/pathd.py`, `selfdrive/pathd/convoy.py` | ✅ Distance-based lane-change ramp + shared gating helper mirror FrogPilot’s logic (signal → torque → blind-spot). Remaining delta is UI surfacing (camera previews/alerts) which still needs work. |
| Replay / HIL validation | Goat Hill & SF-101 regression routes + bench HIL doc | `docs/how-to/navd_mapd_validation.md` | 🟡 Playbook written, but the runs still need to be executed and logged in `release/qa/NOO/`. |

## Action Items

1. **Monitor FrogPilot updates** to `navd.py` and `frogpilot/navigation/mapd.py`. If they change waypoint payloads, ETA formatting, or hash manifests, re-sync our copies.
2. **UI Parity**: implement the remaining nav hints (camera previews/icons) so the on-road HUD fully matches FrogPilot’s lane-change prompts.
3. **Execute the replay/HIL loop** described in the validation doc and record the outcomes. This is the last open requirement before we can claim production parity.

Use this checklist whenever nav-related PRs land; every change should keep the “Status” column at ✅ or justify the divergence explicitly.
