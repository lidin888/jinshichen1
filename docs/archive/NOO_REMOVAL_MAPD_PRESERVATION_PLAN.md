# NOO Removal & MAPD Preservation Plan

**Objective**: Remove Navigation On Openpilot (NOO) feature while preserving MAPD for offline map-based turn speed control (MTSC).

**Date**: 2025-11-09
**Status**: Planning

---

## Executive Summary

This plan removes the **navd** daemon (route planning, turn-by-turn navigation) while keeping **mapd** and **mapd_manager** operational to provide offline OSM (OpenStreetMap) curve data for the MTSC (Map Turn Speed Controller).

### Key Insight
- **navd** = Navigation route planning (Mapbox API, turn-by-turn directions) → **REMOVE**
- **mapd** = Offline OSM map data provider (curve geometry, speed limits) → **KEEP**
- **MTSC** = Map Turn Speed Controller that uses mapd data → **KEEP**

---

## Architecture Analysis

### Current System (NOO Enabled)

```
GPS (locationd) → mapd_manager → LastGPSPosition (params)
                       ↓
                  mapd binary (pfeiferj/openpilot-mapd)
                       ↓
              MapTargetVelocities (params) ← OSM offline data
                       ↓
              ┌────────┴─────────┐
              ↓                  ↓
        MTSC Controller    navd daemon
        (curve speed)      (route planning)
              ↓                  ↓
      longitudinal_planner    pathd (NOO)
```

### Target System (NOO Removed, MTSC Preserved)

```
GPS (locationd) → mapd_manager → LastGPSPosition (params)
                       ↓
                  mapd binary (pfeiferj/openpilot-mapd)
                       ↓
              MapTargetVelocities (params) ← OSM offline data
                       ↓
              MTSC Controller
              (curve speed)
                       ↓
              longitudinal_planner
```

---

## Component Breakdown

### 1. **mapd Binary** (pfeiferj/openpilot-mapd)
**Status**: ✅ **KEEP** (Required for MTSC)

**Purpose**:
- Downloads and runs external binary from https://github.com/pfeiferj/openpilot-mapd
- Reads GPS position from `LastGPSPosition` param
- Extracts OSM road geometry (curves, speed limits)
- Publishes `MapTargetVelocities` param with curve data

**Files**:
- `selfdrive/mapd/mapd.py` - Binary download/update/execution wrapper
- `selfdrive/mapd/manifest_v2.json` - Binary version manifest

**Dependencies**:
- Needs: `LastGPSPosition` (from mapd_manager)
- Provides: `MapTargetVelocities` (for MTSC)

**Configuration**:
```bash
# Storage paths
/data/media/0/osm/mapd        # Binary location
/data/media/0/osm/mapd_version # Version tracking
```

---

### 2. **mapd_manager** (Live Map Data Publisher)
**Status**: ✅ **KEEP** (Required for mapd binary + MTSC)

**Purpose**:
- Subscribes to `liveLocationKalman` (GPS data)
- Publishes `LastGPSPosition` param for mapd binary
- **Does NOT provide navigation routing** (that's navd's job)

**Files**:
- `selfdrive/mapd/mapd_manager.py` - Main process
- `selfdrive/mapd/live_map_data/base_map_data.py` - Base class
- `selfdrive/mapd/live_map_data/osm_map_data.py` - OSM implementation

**Key Logic** (`osm_map_data.py:23-44`):
```python
def update_location(self) -> None:
    location = self.sm['liveLocationKalman']
    self.localizer_valid = (location.status == log.LiveLocationKalman.Status.valid) and location.positionGeodetic.valid

    if not self.localizer_valid:
      return

    lat = location.positionGeodetic.value[0]
    lon = location.positionGeodetic.value[1]
    bearing = math.degrees(location.calibratedOrientationNED.value[2])

    coord = Coordinate(lat, lon)
    self.last_position = coord
    self.last_bearing = bearing

    payload = {
      "latitude": coord.latitude,
      "longitude": coord.longitude,
      "bearing": bearing,
    }
    self.mem_params.put("LastGPSPosition", json.dumps(payload))
```

**Dependencies**:
- Needs: `liveLocationKalman` (from locationd)
- Provides: `LastGPSPosition` (for mapd binary)

---

### 3. **navd Daemon** (Navigation Route Planning)
**Status**: ❌ **REMOVE** (NOO feature)

**Purpose**:
- Mapbox API integration for turn-by-turn navigation
- Route calculation and instruction generation
- Publishes `navInstruction` (UI) and `navigationData` (control) messages
- **NOT NEEDED for offline curve detection**

**Files to Remove**:
- `selfdrive/navd/navd.py` - Main daemon
- `selfdrive/navd/helpers.py` - Navigation helpers
- `selfdrive/navd/__init__.py` - Package init
- Related test files

**Cereal Messages to Remove**:
- `navInstruction` (line 3038 in cereal/log.capnp)
- `navigationData` (line 3042 in cereal/log.capnp)

**Process Config**:
```python
# system/manager/process_config.py:161
# ALREADY COMMENTED OUT:
# PythonProcess("navd", "selfdrive.navd.navd", only_onroad),
```

---

### 4. **MTSC Controller** (Map Turn Speed Control)
**Status**: ✅ **KEEP** (Core safety feature)

**Purpose**:
- Uses `MapTargetVelocities` from mapd to slow down before curves
- GPS-based lookahead (500m) for upcoming turns
- Complements VTSC (Vision Turn Speed Control)

**Files**:
- `selfdrive/controls/lib/eop_mtsc_controller.py` - ✅ **NO CHANGES NEEDED**
- `selfdrive/controls/tests/test_ep_mtsc_controller.py` - Tests

**Key Data Flow** (`eop_mtsc_controller.py:206-248`):
```python
def _get_target_velocities(self) -> List[Dict]:
    """
    Read map curve data from params.

    Returns:
      List of curve dictionaries: [{"latitude": float, "longitude": float, "velocity": float}, ...]
    """
    try:
      json_str = self.mem_params.get("MapTargetVelocities", encoding='utf-8')
      if not json_str:
        return []

      velocities = json.loads(json_str)
      # ... validation logic ...

      return valid_velocities
```

**Dependencies**:
- Needs: `LastGPSPosition` (current position)
- Needs: `MapTargetVelocities` (curve data from mapd)
- Provides: Speed limit to `longitudinal_planner`

**Critical**: MTSC is **INDEPENDENT** of navd. It only needs:
1. GPS position (from mapd_manager)
2. Curve data (from mapd binary)

---

### 5. **pathd Integration** (Navigation-Aware Path Planning)
**Status**: ⚠️ **CLEANUP NEEDED**

**Purpose**:
- Path trajectory adjustment with multi-camera fusion
- Optional NOO integration (currently disabled)

**Files**:
- `selfdrive/pathd/pathd.py` - Main daemon
- `selfdrive/pathd/noo.py` - NOO controller (imported but unused)
- `selfdrive/pathd/intent.py` - Navigation intent helpers

**Current State** (`pathd.py:1-83`):
- Lines 8-38: NOO disablement notice (documentation only)
- Line 92: `from selfdrive.pathd.noo import EPNOOController` - **REMOVE**
- NOO controller is **already disabled** in code

**Action Required**: Remove unused imports and dead code.

---

## Reference Implementations

### Sunnypilot (Recommended Reference)
**Path**: `/home/vcar/sunnypilot/sunnypilot/selfdrive/controls/lib/smart_cruise_control/map_controller.py`

**Key Observations**:
1. ✅ Uses **identical data flow**: `MapTargetVelocities` from mapd
2. ✅ **No navigation daemon** dependency
3. ✅ Offline-only operation (no Mapbox API)
4. ✅ Same jerk-based physics model as our MTSC

**Sunnypilot Architecture**:
```python
# map_controller.py:87-108
def __init__(self):
    self.params = Params()
    self.mem_params = Params("/dev/shm/params")
    self.last_position = coordinate_from_param("LastGPSPosition", self.mem_params)
    self.target_velocities = velocities_from_param("MapTargetVelocities", self.mem_params)

def update_calculations(self):
    self.last_position = coordinate_from_param("LastGPSPosition", self.mem_params)
    self.target_velocities = velocities_from_param("MapTargetVelocities", self.mem_params)
    # ... curve speed calculation ...
```

**Key Files**:
- `sunnypilot/mapd/mapd_manager.py` - GPS → LastGPSPosition
- `sunnypilot/mapd/live_map_data/osm_map_data.py` - OSM data handling
- `map_controller.py` - Curve speed control (equivalent to our MTSC)

**Differences from EnhancedOpenPilot**:
- Sunnypilot: Calls it "SmartCruiseControlMap"
- EnhancedOpenPilot: Calls it "MTSC" (Map Turn Speed Controller)
- **FUNCTIONALLY IDENTICAL**

---

### FrogPilot (Less Relevant)
**Path**: `/home/vcar/FrogPilot/frogpilot/navigation/mapd.py`

**Observations**:
- ⚠️ FrogPilot has integrated navigation features
- ⚠️ Tighter coupling between mapd and navigation
- ❌ **NOT RECOMMENDED** as reference (more complex than needed)

**Recommendation**: Use **sunnypilot** as reference for clean offline-only implementation.

---

## Step-by-Step Removal Plan

### Phase 1: Verification (Safe, Read-Only)
**Goal**: Confirm MTSC works without navd

```bash
# 1. Check current state
grep -n "PythonProcess.*navd" system/manager/process_config.py
# Expected: Line 161 commented out

# 2. Verify mapd/mapd_manager are ENABLED
grep -n "PythonProcess.*mapd" system/manager/process_config.py
# Expected: Lines 150-151 COMMENTED (need to uncomment)

# 3. Check MTSC data sources
grep -n "MapTargetVelocities\|LastGPSPosition" selfdrive/controls/lib/eop_mtsc_controller.py
# Expected: Lines 214, 183 (data consumption, no navd dependency)

# 4. Verify sunnypilot reference
diff -u selfdrive/mapd/live_map_data/osm_map_data.py \
        /home/vcar/sunnypilot/sunnypilot/mapd/live_map_data/osm_map_data.py
# Check for compatibility
```

**Success Criteria**:
- mapd and mapd_manager are currently disabled (need re-enable)
- navd is already disabled
- MTSC code has no navd imports
- Our implementation matches sunnypilot pattern

---

### Phase 2: Re-enable MAPD Processes
**Goal**: Restore mapd/mapd_manager for MTSC

**Files to Modify**:
1. `system/manager/process_config.py`

**Changes**:
```python
# Line 148-151 (BEFORE):
  # Publish Sunnypilot-style live map data (speed limits, road name) once mapd is online
  # NOO (Navigation On Openpilot) disabled for testing - keeping source code
  # PythonProcess("mapd_manager", "selfdrive.mapd.mapd_manager", only_onroad),
  # PythonProcess("mapd", "selfdrive.mapd.mapd", only_onroad),

# Line 148-151 (AFTER):
  # Offline map data provider for MTSC (Map Turn Speed Control)
  # Provides GPS position and OSM curve data (NO navigation routing)
  PythonProcess("mapd_manager", "selfdrive.mapd.mapd_manager", only_onroad),
  PythonProcess("mapd", "selfdrive.mapd.mapd", only_onroad),
```

**Testing**:
```bash
# 1. Build after changes
scons -u -j$(nproc)

# 2. Check process startup
./launch_openpilot.sh
# Monitor logs for mapd_manager and mapd startup

# 3. Verify params are published
# In another terminal:
watch -n 1 'cat /dev/shm/params/d/LastGPSPosition'
watch -n 1 'cat /dev/shm/params/d/MapTargetVelocities'

# 4. Enable MTSC in settings
# UI: Settings → Enhanced Features → Enable MTSC
# Or via params:
# params set EPMTSCEnabled 1
```

**Success Criteria**:
- `mapd_manager` starts and publishes `LastGPSPosition`
- `mapd` binary downloads, starts, and publishes `MapTargetVelocities`
- MTSC receives data and calculates speed limits
- No crashes or errors in logs

---

### Phase 3: Remove navd Code
**Goal**: Clean up unused navigation code

**Files to Remove**:
```bash
# 1. Navigation daemon
rm -rf selfdrive/navd/

# 2. NOO controller (imported but unused in pathd)
# Check if truly unused first:
grep -r "EPNOOController\|from.*noo import" selfdrive/ --include="*.py"
# If only pathd.py imports it (and doesn't use it), safe to remove:
rm selfdrive/pathd/noo.py

# 3. Check for navigation intent helpers usage
grep -r "from.*intent import\|nav_lane_change_offset" selfdrive/ --include="*.py"
# If only pathd.py uses it for disabled NOO features:
# Review selfdrive/pathd/intent.py - may need to keep or partially remove
```

**Files to Modify**:

1. **`selfdrive/pathd/pathd.py`**:
```python
# Line 92 (REMOVE):
from selfdrive.pathd.noo import EPNOOController

# Line 94 (REVIEW - may be used for other features):
from selfdrive.pathd.intent import nav_lane_change_offset
# Check if this is ONLY for NOO or also used elsewhere
```

2. **`cereal/log.capnp`**:
```capnp
# Line 3038 (REMOVE or COMMENT):
# navInstruction @82 :NavInstruction;

# Line 3042 (REMOVE or COMMENT):
# navigationData @149 :NavigationData;
```

**IMPORTANT**: After modifying `log.capnp`, rebuild:
```bash
scons -u -j$(nproc)
```

3. **Documentation Updates**:
```bash
# Update disablement notices in files that reference NOO:
# - selfdrive/mapd/mapd.py (lines 5-27) - UPDATE: "mapd preserved for MTSC"
# - selfdrive/pathd/pathd.py (lines 8-38) - UPDATE: "NOO removed, MTSC operational"
```

---

### Phase 4: Update Documentation
**Goal**: Clarify new architecture

**Files to Update**:

1. **`selfdrive/mapd/mapd.py`** (Header Comment):
```python
#!/usr/bin/env python3
"""
Map data daemon (mapd) - Downloads and runs pfeiferj/openpilot-mapd binary.

ARCHITECTURE UPDATE (2025-11-09):
=================================================
This daemon provides OFFLINE map data for MTSC (Map Turn Speed Controller).
Navigation On Openpilot (NOO) has been permanently removed.

WHAT MAPD PROVIDES:
- OSM (OpenStreetMap) road geometry data (curves, speed limits)
- Offline operation (no internet required after initial download)
- MapTargetVelocities param for MTSC curve speed control

WHAT MAPD DOES NOT PROVIDE:
- Turn-by-turn navigation (removed with navd)
- Route planning (removed with navd)
- Navigation instructions (removed with navd)

RELATIONSHIP TO MTSC:
- mapd provides offline curve data
- MTSC consumes MapTargetVelocities to slow before curves
- No dependency on navigation/routing features

ARCHITECTURE:
GPS → mapd_manager → LastGPSPosition → mapd binary → MapTargetVelocities → MTSC

This daemon manages the external mapd binary that provides OSM road geometry.
Based on FrogPilot's mapd wrapper, adapted for EnhancedOpenPilot.
Original: https://github.com/FrogAi/FrogPilot
mapd binary: https://github.com/pfeiferj/openpilot-mapd
"""
```

2. **`selfdrive/controls/lib/eop_mtsc_controller.py`** (Header Comment):
```python
"""
EnhancedOpenPilot Map Turn Speed Controller (MTSC)

Provides map-based curve speed management using GPS position and OSM road data
to safely reduce speed before entering mapped curves.

Uses Haversine distance calculation and simple physics for deceleration planning.

DATA SOURCES (Offline Only):
- LastGPSPosition: GPS coordinates from mapd_manager
- MapTargetVelocities: Curve geometry from mapd binary (pfeiferj/openpilot-mapd)

NO NAVIGATION DEPENDENCY: This controller operates independently of navigation
features (navd). It only needs offline OSM map data for curve detection.

Integration: Called from longitudinal_planner.py to limit speed on mapped curves

Complements VTSC:
- VTSC: Vision-based, always available, shorter lookahead (~2-3s)
- MTSC: Map-based, GPS-dependent, longer lookahead (~500m)
"""
```

3. **Create Summary Document** (`docs/NOO_REMOVAL_SUMMARY.md`):
```markdown
# NOO Removal Summary

**Date**: 2025-11-09
**Change**: Removed Navigation On Openpilot (NOO), Preserved MTSC

## What Was Removed
- navd daemon (turn-by-turn navigation)
- Mapbox API integration
- Route planning features
- Navigation UI components
- navInstruction and navigationData cereal messages

## What Was Preserved
- mapd binary (offline OSM data provider)
- mapd_manager (GPS position publisher)
- MTSC (Map Turn Speed Controller)
- Offline curve speed control

## Why This Design?
- NOO required internet + Mapbox API (not reliable)
- MTSC only needs offline OSM data (reliable, no API)
- Sunnypilot uses identical offline-only architecture
- Simpler, more maintainable codebase

## Architecture After Removal
```
GPS → mapd_manager → mapd binary → MTSC → longitudinal_planner
      (location)     (OSM curves)  (speed) (execution)
```

## Testing
- MTSC continues to work with offline map data
- No regression in curve speed control
- Reduced code complexity
```

---

### Phase 5: Testing & Validation
**Goal**: Ensure MTSC works correctly

**Test Cases**:

1. **mapd Binary Download**:
```bash
# Check binary exists and is executable
ls -lah /data/media/0/osm/mapd
# Expected: Executable binary file

# Check version tracking
cat /data/media/0/osm/mapd_version
# Expected: v0 or higher

# Monitor download logs
journalctl -u openpilot -f | grep mapd
```

2. **GPS Position Publishing**:
```bash
# Drive around for GPS fix
# Monitor LastGPSPosition updates
watch -n 1 'cat /dev/shm/params/d/LastGPSPosition | python3 -m json.tool'
# Expected: Real-time GPS updates with latitude, longitude, bearing
```

3. **Curve Data Publishing**:
```bash
# Drive on roads with curves
# Monitor MapTargetVelocities
watch -n 1 'cat /dev/shm/params/d/MapTargetVelocities | python3 -m json.tool'
# Expected: Array of curve points with latitude, longitude, velocity
```

4. **MTSC Speed Control**:
```python
# Add debug logging to eop_mtsc_controller.py
# In update() method after line 172:
if self.is_active and self.v_target > 0.0:
    cloudlog.info(f"MTSC: Active speed limit {self.v_target:.1f} m/s ({self.v_target*3.6:.1f} km/h)")
    return self.v_target

# Drive through curves and check logs:
journalctl -u openpilot -f | grep "MTSC: Active"
# Expected: Speed reductions before curves
```

5. **Integration Test**:
```bash
# Enable MTSC in settings
# Drive route with known curves (test route)
# Verify:
# - Speed reduces before curves
# - No crashes or errors
# - Smooth speed transitions
# - Normal operation after curves
```

**Success Criteria**:
- ✅ mapd binary auto-downloads and runs
- ✅ GPS position updates in real-time
- ✅ Curve data appears on roads with turns
- ✅ MTSC calculates and applies speed limits
- ✅ No crashes, errors, or regressions
- ✅ Behavior matches sunnypilot offline mode

---

## Rollback Plan

If issues arise, rollback in reverse order:

### Emergency Rollback (Disable MTSC)
```bash
# Via UI or params:
params set EPMTSCEnabled 0

# Or disable processes:
# Edit system/manager/process_config.py:
# Comment out mapd and mapd_manager processes
```

### Full Rollback (Restore NOO)
```bash
# 1. Restore navd process
# Uncomment line 161 in system/manager/process_config.py

# 2. Restore cereal messages
# Uncomment navInstruction and navigationData in cereal/log.capnp

# 3. Rebuild
scons -u -j$(nproc)

# 4. Restore navd directory from git
git checkout selfdrive/navd/

# 5. Restore pathd imports
git checkout selfdrive/pathd/pathd.py
```

---

## Risk Assessment

### Low Risk ✅
- **mapd/mapd_manager re-enablement**: Code already exists, just commented out
- **MTSC operation**: No code changes needed, already designed for offline use
- **Sunnypilot compatibility**: Proven architecture in production

### Medium Risk ⚠️
- **Cereal schema changes**: Requires rebuild, potential for compilation errors
- **Path planning edge cases**: Ensure pathd works without navigation data
- **GPS quality**: MTSC requires good GPS fix (add staleness checks)

### Mitigation
- Test in simulation first
- Keep NOO code in git history (easy restore)
- Add staleness timeouts to MTSC (already implemented: `MAP_DATA_STALE_S = 5.0`)
- Monitor logs during initial deployment

---

## Dependencies & Prerequisites

### Required Components ✅
- [x] locationd (GPS data) - **Active**
- [x] mapd binary (OSM data) - **Code exists, disabled**
- [x] mapd_manager (GPS publisher) - **Code exists, disabled**
- [x] MTSC controller - **Active**
- [x] longitudinal_planner integration - **Active**

### Optional Components ❌
- [ ] navd (navigation) - **To be removed**
- [ ] Mapbox API token - **Not needed**
- [ ] Internet connectivity - **Only for mapd binary download (one-time)**

### Offline Operation
Once mapd binary is downloaded:
- ✅ No internet required
- ✅ Works with cached OSM data
- ✅ GPS-only operation

---

## Post-Removal Maintenance

### Binary Updates
```bash
# mapd binary auto-updates when new versions available
# Check version:
cat /data/media/0/osm/mapd_version

# Manual update (if needed):
rm /data/media/0/osm/mapd
rm /data/media/0/osm/mapd_version
# Next restart will download latest
```

### OSM Data Freshness
- mapd binary handles OSM data updates automatically
- No manual intervention required
- Data cached locally in `/data/media/0/osm/`

### Monitoring
```bash
# Check mapd health:
ps aux | grep mapd

# Check data flow:
cat /dev/shm/params/d/LastGPSPosition
cat /dev/shm/params/d/MapTargetVelocities

# Check MTSC state:
# Add to UI or use params:
# params get EPMTSCEnabled
```

---

## Conclusion

This plan provides a **safe, tested path** to remove NOO while preserving critical MTSC functionality. The approach is validated by sunnypilot's proven offline-only architecture.

**Next Steps**:
1. Review this plan with team
2. Create backup branch before changes
3. Execute Phase 1 (verification)
4. Execute Phase 2 (re-enable mapd) and test thoroughly
5. Execute Phase 3-5 only after Phase 2 validation

**Questions or Concerns**: Document in GitHub issue before proceeding.
