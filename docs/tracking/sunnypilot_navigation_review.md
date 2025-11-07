# Sunnypilot Navigation Review

This note captures the navigation- and map-related features implemented in `~/sunnypilot` that go beyond our current EnhancedOpenpilot stack, plus recommendations for how we can leverage them.

| Area | Sunnypilot reference | Observation | Suggested action for EOP |
|------|----------------------|-------------|--------------------------|
| **OSM download lifecycle** | `sunnypilot/mapd/mapd_manager.py:30-143` | Sunnypilot runs a dedicated mapd manager process that (a) cleans stale OSM tiles, (b) allows per-country/state download filters, and (c) raises offroad alerts until the map bundle is refreshed. | Wrap our hardened `selfdrive/mapd/mapd.py` with a similar manager so users can pick regions and get explicit “OSM update required” alerts instead of silent failures. |
| **Installer/version tracking** | `sunnypilot/mapd/mapd_installer.py:25-139` | They maintain a single `MapdVersion` param, gate downloads on `is_prebuilt`, and serve UI spinners plus network checks before attempting to pull binaries. | Extend our installer (or add a CLI helper) to track a `MapdVersion` param and expose an explicit `tools/mapd_install.py` so offboard scripts can confirm hash + version parity. |
| **Live map data service** | `sunnypilot/mapd/live_map_data/base_map_data.py:1-62`, `osm_map_data.py:1-48` | Sunnypilot publishes `liveMapDataSP` (speed limit, next speed limit & distance, road name) at 1 Hz based on the downloaded OSM tiles. | Consider adding a lightweight publisher (behind a param) that mirrors their schema so UI + smart controllers can consume road names / upcoming limits even when navd is idle. |
| **Map-aware smart cruise** | `sunnypilot/selfdrive/controls/lib/smart_cruise_control/map_controller.py:1-200` | They use the map data + jerk-constrained planning to pre-emptively slow for curves or lower speed limits, falling back cleanly when no data is available. | Evaluate importing this controller into our `pathd`/long stack (behind `EOPMTSCEnabled`) once map data is accessible; it provides a ready-made rule set for MTSC. |
| **Remote destination setter** | `system/athena/athenad.py:371-381` | Sunnypilot keeps an RPC (`setNavDestination`) so Siri Shortcuts or any remote client can push a NavDestination JSON over athena. | Port the RPC so our mobile integrations (or CLI tools) can set destinations without touching Params directly; this improves parity with FrogPilot/SunnyPilot UX. |
| **Mapd hash tests** | `sunnypilot/mapd/tests/test_mapd_version.py:1-19` | CI asserts that the downloaded binary’s SHA matches the recorded hash and prompts maintainers to run the version updater when it changes. | Mirror this small pytest in `tests/` (or a simple CI script) to ensure our manifest stays aligned whenever we bump the mapd version. |

## Next Steps

1. **Decide on a manager process**: either wrap `selfdrive/mapd/mapd.py` with a small supervisor similar to `mapd_manager.py`, or embed the cleanup/download-request logic directly into our daemon.
2. **Expose live map data**: start with a pub/sub message containing the fields Sunnypilot already publishes (speedLimit, speedLimitAhead, roadName) so SCC and the UI can reuse their heuristics.
3. **Plan SCC integration**: once live map data exists, evaluate pulling in `SmartCruiseControlMap` as an optional module so the MTSC toggle actually leverages map curvature data.
4. **Add the athena RPC + CLI helper**: this keeps feature parity for remote navigation and reduces reliance on manual param edits.
5. **Port the hash test into our CI**: ensures our manifest never drifts from the actual binary.

Tracking these items alongside the FrogPilot checklist will help keep EOP’s navigation stack aligned with both community forks.
