# Safety Integration

This directory contains safety-related integration code for EnhancedOpenPilot.

## TC275 FreeRTOS Safety Module

EnhancedOpenPilot integrates with an external TC275 FreeRTOS safety module located at `~/tc275_freertos/`.

### Architecture

The safety architecture follows a layered approach:

1. **TC275 FreeRTOS (External Hardware)**
   - Runs on dedicated TC275 MCU
   - Implements ISO 26262 ASIL-D safety logic
   - Publishes safety messages via CAN/socketd
   - Independent watchdog and fail-safe mechanisms

2. **Panda Firmware**
   - CAN message validation
   - Hardware-level safety checks
   - Acts as trusted gateway between TC275 and openpilot

3. **controlsd Integration**
   - Subscribes to TC275 safety messages (safetyStatus, safetyHealth, safetyDecisions)
   - Implements safety-aware control loops
   - Respects TC275 safety boundaries
   - Runs on BIG cores (ASIL-D priority)

### Safety Messages (cereal)

TC275 FreeRTOS publishes these messages via socketd:
- `safetyStatus`: Current safety state and ASIL levels
- `safetyHealth`: System health metrics (CPU, temp, watchdog)
- `safetyDecisions`: Real-time safety decisions (brake, throttle limits)

These are consumed by:
- `controlsd.py`: Main control loop (respects safety limits)
- `ui/`: Driver interface (displays safety status)

### Safety-Critical Daemon Allocation (BIG Cores)

The following safety-critical daemons run on RK3588 BIG cores (A76 @ 2.256 GHz):

| Daemon | Cores | ASIL | Purpose |
|--------|-------|------|---------|
| controlsd | 4-7 | D | Main control loop with TC275 integration |
| card | 4-7 | C | Vehicle interface |
| modeld | 4-7 | B | Vision model inference |
| stereod | 6-7 | B | Stereo depth + object detection |
| voxeld | 4 | B | Unknown obstacle tracking |
| trackd | 4 | B | Multi-object tracking |

Non-safety daemons (gridd, groundd, sensord, locationd) run on LITTLE cores (0-3) to free BIG cores for safety.

### Development Notes

- **DO NOT** add passive monitoring daemons that just read TC275 messages
- Safety logic belongs in TC275 FreeRTOS (~/tc275_freertos/)
- openpilot integration is in controlsd.py (respects safety boundaries)
- Use `scripts/verify_big_core_allocation.sh` to verify core affinity

### References

- TC275 FreeRTOS: `~/tc275_freertos/`
- Safety integration: `selfdrive/controls/controlsd.py`
- Core allocation: `BIG_CORE_ALLOCATION_STATUS.md`
- Safety documentation: `ADAS_SAFETY_BIG_CORE_PRIORITY.md`
