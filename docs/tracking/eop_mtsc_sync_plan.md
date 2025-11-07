# EOP MTSC Alignment Plan

Our `selfdrive/controls/lib/eop_mtsc_controller.py` started as a lightweight Map Turn Speed Controller, but Sunnypilot’s `selfdrive/controls/lib/smart_cruise_control/map_controller.py` has matured with jerk-aware ramps, live OSM feeds, and safety fallbacks. This plan lays out the concrete steps to keep EOP’s MTSC parity with that proven implementation.

## References

| Target | File(s) |
|--------|---------|
| EnhancedOpenpilot controller | `selfdrive/controls/lib/eop_mtsc_controller.py`, `selfdrive/controls/lib/longitudinal_planner.py:224-244` |
| Sunnypilot controller | `~/sunnypilot/selfdrive/controls/lib/smart_cruise_control/map_controller.py` |
| Sunnypilot live map data feed | `~/sunnypilot/sunnypilot/mapd/live_map_data/{base_map_data.py, osm_map_data.py}` |
| MapD manager/installers | `~/sunnypilot/sunnypilot/mapd/mapd_manager.py`, `mapd_installer.py` |

## Step-by-Step Checklist

1. **Data parity**
   - [ ] Mirror Sunnypilot’s `liveMapDataSP` publisher so MTSC gets identical fields (current speed limit, next limit + distance, road name). Source: `base_map_data.py:17-62`.
   - [ ] Ensure `Params("/dev/shm/params")` entries (`MapTargetVelocities`, `LastGPSPosition`) are populated the same way mapd manager does (`mapd_manager.py:102-144`).

2. **Parameter audit**
   - [ ] Verify `EOPMTSCEnabled`, `EOPMTSCTargetLatAccel`, and any tunables match Sunnypilot defaults (jerk, accel, offsets). Compare `eop_mtsc_controller.py:270-310` with `map_controller.py:15-120`.
   - [ ] Expose advanced knobs (jerk, target offset) under developer settings if they exist upstream.

3. **Controller logic diff**
   - [ ] For each section (distance-to-point calculation, target velocity selection, jerk ramp), diff against Sunnypilot and port missing branches (e.g., handling when `tv > v_ego`, resetting targets).
   - [ ] Keep `cloudlog` instrumentation but ensure log levels mirror Sunnypilot’s debugging (only debug spam under a param).

4. **Planner integration**
   - [ ] Confirm `longitudinal_planner.py:224-244` applies MTSC limit exactly like Sunnypilot (min of VTSC/MTSC/cruise). Add unit loggers so we can compare final target speeds between builds.

5. **Testing & validation**
   - [ ] Unit-test the distance/velocity helpers (port Sunnypilot’s calculations into `tests/selfdrive/controls/test_mtsc.py`).
   - [ ] Run the nav replay routes (`docs/how-to/navd_mapd_validation.md`) with MTSC enabled and record target speeds/time stamps to compare vs. Sunnypilot.

Use this checklist whenever MTSC changes land; every box should stay checked so we don’t regress from the Sunnypilot baseline.
