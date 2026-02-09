# Navigation & Mapd Comprehensive Check Plan

This plan tracks the remaining work needed to take the FrogPilot‑derived navigation (`navd`) and map daemon (`mapd`) all the way to production readiness in EnhancedOpenPilot. Every item below maps directly to a proven FrogPilot pattern so we stay aligned with upstream behaviour and avoid inventing new plumbing.

## Proven Baseline

| Component | FrogPilot Reference | Current EP Source | Proven Behaviour |
|-----------|--------------------|--------------------|------------------|
| `navd` | `FrogAi/FrogPilot/selfdrive/navd/navd.py` | `selfdrive/navd/navd.py` | Mapbox routing ➜ `navInstruction`, `navRoute`, `navigationData` (no navmodel). |
| `mapd` wrapper | `FrogAi/FrogPilot/selfdrive/mapd/mapd.py` + `pfeiferj/openpilot-mapd` binary | `selfdrive/mapd/mapd.py` | Downloads signed `mapd` binary, manages updates, feeds MTSC. |
| MapLibre UI | FrogPilot MapLibre overlay (`selfdrive/ui/qt/maps/*`) | `selfdrive/ui/qt/maps/*` | Renders `navRoute` geometry + Mapbox attribution. |
| NOO overlays | FrogPilot NOO (rule-based) inside `pathd` | `selfdrive/pathd/noo.py`, `pathd.py` | Severity-based nudges + stalk/torque gates identical to FrogPilot. |

## Step-by-Step Comprehensive Checks

| Step | Description | Proven Pattern Alignment | Owners / Files | Status |
|------|-------------|--------------------------|----------------|--------|
| 1. NOO offset generator | Replace the fixed severity offsets in `nav_lane_change_offset` with FrogPilot’s distance-based ramp (0–120 m) and bolt on the same planner gating used in FrogPilot’s `Navigation Nudge` helper. | Copy FrogPilot ramp logic (`immediate/near/far` curves) + gating order (signal → torque → blind spot). | `selfdrive/pathd/intent.py`, `selfdrive/pathd/pathd.py`, `selfdrive/pathd/noo.py`. | 🟡 in progress (offset + gating merged; UI prompts still pending) |
| 2. Convoy/NOO shared gating | Ensure convoy shares the same lane-change gating helper so behaviour matches FrogPilot’s “turn-stalk required” path. | Use FrogPilot’s shared gating (NOO + LaneChangeAssistant) as template; no bespoke heuristics. | `selfdrive/pathd/blindspot.py`, `selfdrive/pathd/convoy.py`. | 🟡 in progress |
| 3. Mapd binary hardening | Validate downloads via SHA256 (mirroring FrogPilot’s version manifest), add exponential backoff + alert param before reattempting. | Manifest mirrored from FrogPilot `mapd_version_v2.json`; backoff/events match their wrappers. | `selfdrive/mapd/mapd.py`, `/data/media/0/osm/mapd_version`. | 🟢 done |
| 4. MapLibre renderer hookup | Vendor FrogPilot `selfdrive/ui/qt/maps` widgets, feed `navRoute` to renderer, surface Mapbox attribution. | Direct lift from FrogPilot MapLibre scene graph. No bespoke UI. | `selfdrive/ui/qt/maps/*`, `selfdrive/ui/ui.pro`. | 🟢 done |
| 5. Replay/HIL validation | Re-run FrogPilot’s `navigation-replay` scripts (route-based) with EP navd/mapd enabled to confirm behaviour parity. | Use FrogPilot regression routes (e.g., LA-405, SF-101) and match nav prompts vs. reference logs. See `docs/how-to/navd_mapd_validation.md`. | `tools/replay/`, `release/qa/NOO/`. | 🟡 in progress (playbook published, awaiting executions) |

Legend: 🟢 done, 🟡 in progress, ▶️ planned, ⭕ blocked, ❌ n/a

## Deliverables Checklist

1. **NOO Enhancements**
   - [ ] Distance-based lane-change ramp derived from FrogPilot helper.
   - [ ] Planner gating toggled via shared helper (signal → torque → blind-spot).
   - [ ] UI cues (HUD text + camera previews) confirm to FrogPilot design.

2. **Mapd Hardening**
   - [x] SHA256 verification + manifest parity with FrogPilot.
   - [x] Exponential backoff & cloudlog alert before retry loops.
   - [x] MapLibre overlay shows navRoute geometry and attribution.

3. **Validation**
   - [ ] Replay logs compare nav prompts & offsets vs. FrogPilot baseline. (Follow `docs/how-to/navd_mapd_validation.md`.)
   - [ ] HIL run on EnhancedOpenPilot device with mapd online (same doc, HIL section).
   - [ ] Tracking docs updated with “production ready” status once all tests pass.

Keep this file updated as each subtask lands; it is the single source of truth for the navd/mapd comprehensive readiness check.
