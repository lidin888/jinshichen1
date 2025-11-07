# Navd / Mapd Validation Playbook

This playbook captures the replay + HIL workflow we use to sign-off navigation changes. It mirrors FrogPilot’s proven loop (LA‑405 and SF‑101 regression routes plus on-device HIL) so the results are comparable to their Navigation On Openpilot coverage.

> See `docs/tracking/navd_mapd_comprehensive_check.md` for the program-level checklist that references this procedure.

## Prerequisites

- `MAPBOX_TOKEN` or `Params().put("MapboxSecretKey", …)` populated. See FrogPilot’s nav setup doc or `docs/how-to/replay-a-drive.md` for param editing tips.
- Latest EnhancedOpenpilot build with the MapLibre UI (`selfdrive/ui/qt/maps/*`) and hardened mapd (`selfdrive/mapd/mapd.py`).
- Replay workspace (desktop/Linux) with the `data/` cache large enough for full routes (~8‑10 GB per test).
- Nav-heavy route artifacts. We reuse FrogPilot’s regression drives:
  - **LA‑405** (dense interchanges, speed-limit transitions)
  - **SF‑101** (urban + freeway split)
  - Any fork/merge route your team already vetted upstream

Store the route segments in `~/data/baked/` or export with `tools/lib/route_uploader.py` so replay does not re-download.

## Replay Validation Loop

1. **Launch the replay harness**

   ```bash
   cd tools/replay
   ./replay 'ROUTE_ID' --dcam --ecam --qlog
   ```

   - Run each nav-heavy route twice:
     1. Stock baseline (previous tag / before change)
     2. Current branch
   - Use the same `--qlog` flag so `selfdrive/ui/ui` attaches to the replayed data stream instead of live sensors.

2. **Checklist during replay**

   | Signal | Expected behaviour | How to verify |
   |--------|-------------------|---------------|
   | `navInstruction` | Updates every 100 ms; `maneuverDistance` follows replay | `tools/replay/replay --print navInstruction` or `cereal/logreader.py` |
   | `navRoute` | Re-publish entire route when `NavDestination` param changes | Map overlay draws the blue polyline; `route_rcv_frame` increments |
   | MapLibre UI | ETA card, instruction widget, and route polyline match FrogPilot screenshots | On-road window shows the right panel with instructions, ETA, and nav text |
   | `enhancedTrajectory` metadata | `noo*` and `convoy*` flags match gating outcomes | `tools/lib/logreader.py` + `jq` or `tools/replay/ui.py` metadata pane |
   | Speed-limit + STOP handling | Approach markers trigger UI prompts at the same points as the FrogPilot baseline | Compare timestamps in the two replays |

3. **Diff vs. FrogPilot**

   - Save the baseline qlogs (`./replay … --qlog-dir`) for each route.
   - Run `tools/compare_logs.py baseline new --signals navInstruction navRoute enhancedTrajectory` to ensure fields only change where expected.
   - File regression notes in `release/qa/NOO/ROUTE_ID.md`.

4. **Replay sign-off**

   - If any signal mismatches FrogPilot’s run (missing ETA, navLayer not drawn, etc.), fix before moving on.
   - Update `docs/tracking/navd_mapd_comprehensive_check.md` with the replay date.

## Hardware-in-the-Loop (HIL) Bench

HIL verifies that navd/mapd behave on-device with the MapLibre overlay active.

1. **Bench setup**
   - Boot an EON/comma three with EnhancedOpenpilot.
   - Copy the same build you replayed (`./launch_openpilot.sh`).
   - Push the Mapbox token to `/data/params/d/MapboxSecretKey`.
   - (Optional) Inject a `NavDestination` via `selfdrive/navd/set_destination.py '<Google URL>'`.

2. **Start navd/mapd**
   ```bash
   ./launch_openpilot.sh
   ```
   - Watch `journalctl -f` for `mapd: Starting binary subprocess` and `mapd: Successfully downloaded version …`.
   - Confirm the SHA check passed: absence of `mapd.hash_mismatch` events.

3. **Run bench route**
   - Feed CAN via cabana/replay (`tools/replay/replay … --bridge`) or attach to a CAN simulator.
   - Verify:
     - Map overlay auto-opens when navRoute arrives.
     - ETA + instruction widgets match the replay.
     - `Params().get("NavDestination")` clears when you steer away (reroute test).

4. **Log & archive**
   - Copy `/data/logs/boot/0/qlog.bz2` for the session.
   - Note firmware version, route, and result in `release/qa/NOO/HIL.md`.

Following this loop for both replay and HIL closes the final item in `docs/tracking/navd_mapd_comprehensive_check.md` and keeps navd/mapd coverage aligned with FrogPilot’s field-proven workflow.
