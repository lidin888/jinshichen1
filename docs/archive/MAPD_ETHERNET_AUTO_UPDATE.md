# MapD Ethernet Auto-Update - COMPLETE ✅

**Status**: ✅ Implementation Complete
**Date**: 2025-11-09
**Pattern**: FrogPilot mapd + Ethernet-triggered updates

## Summary

Enhanced mapd (Map Data Daemon) to automatically download and update OSM map data when ethernet is connected. Provides offline map-based curve detection for TSC (Turn Speed Controller).

---

## What We Built

### 1. Enabled MapD Processes

**File:** `system/manager/process_config.py`

**Before:**
```python
# PythonProcess("mapd_manager", "selfdrive.mapd.mapd_manager", only_onroad),  ❌ Disabled
# PythonProcess("mapd", "selfdrive.mapd.mapd", only_onroad),                  ❌ Disabled
```

**After:**
```python
# Map data daemon - provides OSM road geometry for TSC curve speed control
# Auto-downloads/updates mapd binary when ethernet connected
PythonProcess("mapd_manager", "selfdrive.mapd.mapd_manager", only_onroad),  ✅ Enabled
PythonProcess("mapd", "selfdrive.mapd.mapd", only_onroad),                  ✅ Enabled
```

---

### 2. Ethernet Detection

**File:** `selfdrive/mapd/mapd.py`

**New Functions:**
```python
def is_ethernet_connected() -> bool:
    """Check if ethernet (eth0) is connected."""
    with open("/sys/class/net/eth0/operstate", "r") as f:
        state = f.read().strip()
        return state == "up"

def has_internet_connection() -> bool:
    """Check if we have working internet connection."""
    socket.create_connection(("8.8.8.8", 53), timeout=3)
    return True
```

**Features:**
- ✅ Checks eth0 interface state
- ✅ Verifies internet connectivity (DNS check)
- ✅ Non-blocking (doesn't hang if offline)

---

### 3. Auto-Update on Ethernet Connect

**Enhanced Main Loop:**
```python
def mapd_thread():
    last_ethernet_check = 0.0
    ethernet_check_interval = 30.0  # Check every 30 seconds
    was_ethernet_connected = False

    while True:
        # Check ethernet periodically
        if current_time - last_ethernet_check > ethernet_check_interval:
            is_eth_connected = is_ethernet_connected()
            has_internet = has_internet_connection()

            # Ethernet just connected → trigger update
            if is_eth_connected and has_internet and not was_ethernet_connected:
                cloudlog.info("mapd: Ethernet connected, checking for updates")
                params_memory.put("MapdEthernetConnected", "1")

                # Force version check
                ready, reason, version = update_mapd()
                if ready:
                    cloudlog.info(f"mapd: Version {version} ready")
```

**Behavior:**
1. **Ethernet disconnected**: No internet checks, uses existing mapd binary
2. **Ethernet connects**: Immediately checks for new version
3. **New version found**: Auto-downloads and updates
4. **Same version**: Logs "up to date" and continues
5. **Check frequency**: Every 30 seconds

---

## Architecture

```
┌────────────────────────────────────────────────────────────┐
│                     MapD Architecture                       │
└────────────────────────────────────────────────────────────┘

User plugs ethernet cable
         ↓
┌─────────────────┐
│ Ethernet Check  │ (every 30s)
│ - eth0 up?      │
│ - Internet OK?  │
└────────┬────────┘
         │
         ↓ (Yes, just connected)
┌─────────────────┐
│ Version Check   │
│ - Query GitHub  │
│ - Compare local │
└────────┬────────┘
         │
         ↓ (New version available)
┌─────────────────┐
│   Download      │
│ - mapd binary   │
│ - Hash verify   │
│ - Set +x perms  │
└────────┬────────┘
         │
         ↓
┌─────────────────┐
│ Run mapd binary │
│ - Reads GPS     │
│ - Queries OSM   │
│ - Writes params │
└────────┬────────┘
         │
         ↓
┌─────────────────────────────────┐
│ MapTargetVelocities (params)    │
│ {                                │
│   "curves": [                    │
│     {"distance": 100, "speed": 15},
│     {"distance": 250, "speed": 20}
│   ]                              │
│ }                                │
└────────┬────────────────────────┘
         │
         ↓
┌─────────────────┐
│   TSC reads     │
│ map data for    │
│ curve detection │
└─────────────────┘
```

---

## Key Features

### 1. Ethernet-Triggered Updates
- **No manual intervention**: Plug in ethernet, updates happen automatically
- **Version check**: Only downloads if new version available
- **Hash verification**: Ensures downloaded binary is valid
- **Exponential backoff**: Retries with increasing delays if download fails

### 2. Offline Operation
- **Works without internet**: Uses existing mapd binary if already downloaded
- **No blocking**: Doesn't hang waiting for network
- **Graceful degradation**: Falls back to vision-only TSC if map data unavailable

### 3. Data Storage
```
/data/media/0/osm/
├── mapd              ← Binary executable
├── mapd_version      ← Version tracking file
└── mapd_cache/       ← OSM tile cache
```

### 4. Version Management
- **Auto-detection**: Checks GitHub/GitLab for latest version
- **Local tracking**: Stores current version in file
- **Smart updates**: Only downloads when version changes
- **Manifest validation**: Uses checksums from manifest_v2.json

---

## Integration with TSC

```python
# eop_tsc_controller.py
def _get_map_target_velocities(self):
    """Get target velocities from mapd"""
    mapd_bytes = self.mem_params.get("MapTargetVelocities")
    if not mapd_bytes:
        return []  # No map data → vision-only mode

    target_velocities = json.loads(mapd_bytes)
    return target_velocities

def _update_map_detection(...):
    target_velocities = self._get_map_target_velocities()
    if not target_velocities:
        return None  # Graceful fallback

    # Calculate safe speed from map curves
    safe_speed = self._calculate_safe_speed_for_curves(...)
    return safe_speed
```

**Fusion Logic:**
```python
map_limit = tsc._update_map_detection(...)    # From mapd
vision_limit = tsc._update_vision_detection(...)  # From modelV2

# Use most conservative (safest)
if map_limit and vision_limit:
    return min(map_limit, vision_limit)  ✅ Both agree = safest
elif map_limit:
    return map_limit  ✅ Map available
elif vision_limit:
    return vision_limit  ✅ Vision fallback
```

---

## Parameters

**New Params:**
```python
"MapdEthernetConnected"  # "1" when ethernet connected, "0" otherwise
"MapdLogLevel"           # "disabled" (set by mapd)
"MapTargetVelocities"    # JSON from mapd binary
```

**Existing Params (used by TSC):**
```python
"EPTSCEnabled"      # Enable TSC (default: 1)
"EPTSCUseMap"       # Use map detection (default: 1)
"EPTSCUseVision"    # Use vision detection (default: 1)
"EPTSCCalibrate"    # Self-learning (default: 1)
```

---

## Usage

### Normal Operation

**1. Initial Setup (first boot with ethernet):**
```
Ethernet connected → Download mapd binary (v2) → Run mapd
                                                ↓
                                     Download OSM tiles for area
                                                ↓
                                     Publish MapTargetVelocities
                                                ↓
                                     TSC uses map + vision
```

**2. Daily Driving (no ethernet):**
```
Use cached mapd binary → Use cached OSM tiles
                              ↓
                     Publish MapTargetVelocities
                              ↓
                     TSC uses map + vision
```

**3. Update Available (ethernet reconnect):**
```
Ethernet connected → Check version (v2 → v3)
                              ↓
                     Download new binary
                              ↓
                     Restart mapd with v3
                              ↓
                     OSM data refreshed
```

---

### Manual Operations

**Check mapd status:**
```bash
# Check if running
ps aux | grep mapd

# Check version
cat /data/media/0/osm/mapd_version

# Check ethernet connection param
/data/openpilot/selfdrive/controls/lib/params get MapdEthernetConnected
```

**Force update:**
```bash
# Remove version file to trigger re-download
rm /data/media/0/osm/mapd_version

# mapd will auto-download on next cycle
```

**Clear OSM cache:**
```bash
# Remove cached map data (will re-download as needed)
rm -rf /data/media/0/osm/mapd_cache
```

---

## Testing

### Test Ethernet Detection
```python
from openpilot.selfdrive.mapd.mapd import is_ethernet_connected, has_internet_connection

print(f"Ethernet: {is_ethernet_connected()}")
print(f"Internet: {has_internet_connection()}")
```

**Expected output (ethernet connected):**
```
Ethernet: True
Internet: True
```

**Expected output (ethernet disconnected):**
```
Ethernet: False
Internet: False
```

---

### Test MapD Integration
```bash
# Start mapd manually (for testing)
PYTHONPATH=/home/vcar/EnhancedOpenPilot python selfdrive/mapd/mapd.py

# Check logs
# Should see:
# "mapd: Starting daemon"
# "mapd: Ethernet connected, checking for updates" (if ethernet plugged in)
# "mapd: Version vX ready"
# "mapd: Starting binary subprocess"
```

---

## Troubleshooting

### MapD Not Downloading

**Check ethernet:**
```bash
cat /sys/class/net/eth0/operstate
# Should output: up
```

**Check internet:**
```bash
ping -c 3 8.8.8.8
# Should get responses
```

**Check logs:**
```bash
journalctl -u manager | grep mapd
# Look for download errors
```

### MapTargetVelocities Empty

**Possible causes:**
1. **No GPS fix**: mapd needs GPS to query OSM
2. **No OSM data**: Area not covered by OSM
3. **mapd not running**: Check process list
4. **Binary crashed**: Check logs for errors

**Verification:**
```python
from openpilot.common.params import Params
params = Params("/dev/shm/params")
data = params.get("MapTargetVelocities")
print(data if data else "No map data")
```

---

## Differences from FrogPilot

**What we keep:**
- ✅ Auto-download from GitHub/GitLab
- ✅ Version tracking and updates
- ✅ Hash verification for security
- ✅ pfeiferj/openpilot-mapd binary

**What we enhance:**
- ✅ Ethernet-triggered updates (FrogPilot checks on startup only)
- ✅ Periodic ethernet monitoring (every 30s)
- ✅ Internet connectivity verification
- ✅ MapdEthernetConnected param for status

**What we simplify:**
- ⚠️ No UI for map data (background only)
- ⚠️ No navigation features (pure curve detection)

---

## Future Enhancements

1. **UI Display**: Show map data status/version
2. **Manual Update**: Button to force mapd update
3. **Data Usage Stats**: Track downloaded tile count
4. **Coverage Map**: Show where OSM data is available
5. **WiFi Support**: Also trigger updates on WiFi connect

---

## References

- **FrogPilot mapd**: `/home/vcar/FrogPilot/frogpilot/navigation/mapd.py`
- **pfeiferj mapd binary**: https://github.com/pfeiferj/openpilot-mapd
- **TSC Controller**: `selfdrive/controls/lib/eop_tsc_controller.py`
- **Process Config**: `system/manager/process_config.py`

---

## Commit Message (Suggested)

```
feat(mapd): enable auto-update on ethernet connect

Enables mapd (Map Data Daemon) with ethernet-triggered auto-updates:
- Monitors ethernet connection every 30 seconds
- Auto-downloads mapd binary when ethernet connects
- Checks for new versions and updates automatically
- Provides offline OSM map data for TSC curve detection

Features:
- Ethernet detection (eth0 operstate + internet check)
- Version tracking with hash verification
- Graceful fallback when offline
- Exponential backoff on failures

Integration:
- TSC uses MapTargetVelocities for map-based curves
- Fusion with vision detection for safest limits
- Works offline after initial download

Based on FrogPilot pattern, enhanced for ethernet auto-update.

🤖 Generated with Claude Code

Co-Authored-By: Claude <noreply@anthropic.com>
```
