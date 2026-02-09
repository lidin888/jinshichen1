# Bluetooth ADAS Server - Implementation Checklist

## Overview

**Architecture**: Bluetooth SERVER (not client)
**Hardware**: RK3588S2 (no microphone)
**Role**: Accept connections from mobile devices
**Use Cases**:
- ELM327 OBD-II emulation (share vehicle diagnostics to mobile)
- Navigation command receiver (turn left/right from HERE app)
- ADAS telemetry streaming (share vehicle state to mobile apps)

---

## Phase 1: Core SPP Server (Week 1)

### Day 1-2: BlueZ Service Registration

- [ ] Create `spp_server.h`
  - [ ] SPPServer class with Qt D-Bus integration
  - [ ] BlueZ ProfileManager1 interface
  - [ ] NewConnection signal handler
  - [ ] RFCOMM socket management

- [ ] Create `spp_server.cc`
  - [ ] Register SPP profile with BlueZ
  - [ ] Set device name: "EnhancedOpenPilot OBD"
  - [ ] Set device class: `0x1F00` (Computer/Vehicle)
  - [ ] Advertise SPP service UUID: `00001101-0000-1000-8000-00805f9b34fb`
  - [ ] Handle incoming connection requests

- [ ] Test: Phone can discover "EnhancedOpenPilot OBD"

---

### Day 3-4: Connection Handler

- [ ] Create `spp_connection_handler.h`
  - [ ] SPPConnectionHandler class
  - [ ] Client connection tracking
  - [ ] QSocketNotifier for async I/O
  - [ ] Per-client send/receive methods

- [ ] Create `spp_connection_handler.cc`
  - [ ] Accept connections (file descriptor from BlueZ)
  - [ ] Map device address → RFCOMM socket
  - [ ] Async read using QSocketNotifier
  - [ ] Send data to specific client
  - [ ] Broadcast to all clients
  - [ ] Handle disconnects gracefully

- [ ] Test: Phone can connect and send/receive data

---

### Day 5: ELM327 Emulator

- [ ] Create `elm327_emulator.h`
  - [ ] ELM327Emulator class
  - [ ] AT command parser
  - [ ] OBD-II PID handler
  - [ ] Cereal integration

- [ ] Create `elm327_emulator.cc`
  - [ ] AT commands: ATZ, ATI, ATSP, ATE, ATL, ATH, ATST
  - [ ] OBD Mode 01 PIDs:
    - [ ] 010D (speed) → cereal carState.vEgo
    - [ ] 010C (RPM) → cereal carState.engineRpm
    - [ ] 0105 (coolant) → cereal carState.coolantTemp
    - [ ] 0111 (throttle) → cereal carState.gas
  - [ ] Format responses: `41 0D XX` + prompt `>`

- [ ] Test: Torque app can connect and read PIDs

---

## Phase 2: Cereal Integration (Week 2)

### Day 6-7: Message Schema

- [ ] Update `cereal/log.capnp`
  - [ ] Add OBDRequest message
  - [ ] Add OBDResponse message
  - [ ] Add NavigationCommand message

- [ ] Rebuild: `scons -u -j$(nproc)`

- [ ] Integrate ELM327 with cereal
  - [ ] Subscribe to carState
  - [ ] Extract vehicle data
  - [ ] Convert to OBD format

---

### Day 8-9: Navigation Commands

- [ ] Create `navigation_handler.h/cc`
  - [ ] Parse: `CMD:TURN_LEFT`, `CMD:TURN_RIGHT`, etc.
  - [ ] Publish NavigationCommand to cereal
  - [ ] Send acknowledgment to mobile

- [ ] Test: HERE app sends commands → cereal receives

---

### Day 10: D-Bus Permissions

- [ ] Create `/etc/dbus-1/system.d/org.enhancedopenpilot.bluetooth.conf`
- [ ] Create `/etc/polkit-1/rules.d/50-enhancedopenpilot-bluetooth.rules`
- [ ] Test as non-root user

---

## Phase 3: UI for Server Mode (Week 3)

### Current UI Issues (CLIENT Mode)

**What's Wrong**:
- ❌ UI shows "Scan for devices" (we don't scan)
- ❌ Categorizes external OBD adapters (we ARE the adapter)
- ❌ "Pair" button connects TO devices (devices connect TO us)

**What's Needed**:
- ✅ Show discoverable status
- ✅ List paired devices (who can connect)
- ✅ List connected devices (who is connected now)
- ✅ Disconnect button per client

### Day 11-12: Update BluetoothManager

- [ ] Update `bluetooth_manager.h`
  - [ ] Remove: `scanForDevices()`, `connectDevice()`
  - [ ] Add: `setDiscoverable(bool)`
  - [ ] Add: `getConnectedClients()`
  - [ ] Add: `disconnectClient(address)`

- [ ] Update `bluetooth_manager.cc`
  - [ ] Remove device scanning code
  - [ ] Implement discoverable toggle
  - [ ] Track connected clients
  - [ ] Emit `clientConnected(address)` signal

### Day 13-14: Update Bluetooth UI

- [ ] Update `bluetooth.h/cc`
  - [ ] Remove: Device category display
  - [ ] Add: Discoverable toggle button
  - [ ] Add: Connected clients list
  - [ ] Add: Disconnect button per client
  - [ ] Show: Device name, TX/RX activity

---

## Phase 4: Auto-Start Service (Week 4)

### Day 15-16: Systemd Service

- [ ] Create `/etc/systemd/system/enhancedopenpilot-bluetooth.service`
- [ ] Enable auto-start
- [ ] Test boot sequence
- [ ] Verify auto-discoverable

---

## Build Configuration

### Files to Create (Week 1-2)
```
selfdrive/ui/qt/network/
├── spp_server.h                    ❌ To be created
├── spp_server.cc                   ❌ To be created
├── spp_connection_handler.h        ❌ To be created
├── spp_connection_handler.cc       ❌ To be created
├── elm327_emulator.h               ❌ To be created
├── elm327_emulator.cc              ❌ To be created
├── navigation_handler.h            ❌ To be created
└── navigation_handler.cc           ❌ To be created
```

### Files to Update (Week 3)
```
selfdrive/ui/qt/network/
├── bluetooth_manager.h             ⚠️ Remove CLIENT code
├── bluetooth_manager.cc            ⚠️ Remove scanning logic
└── BLUETOOTH_CHECKLIST.md          ✅ Updated (this file)

selfdrive/ui/qt/widgets/
├── bluetooth.h                     ⚠️ Update UI for SERVER mode
└── bluetooth.cc                    ⚠️ Remove device categories

BLUETOOTH_IMPLEMENTATION_SUMMARY.md ✅ Updated (server architecture)
selfdrive/ui/qt/network/BLUETOOTH_ADAS.md ✅ Updated (server use cases)
```

### Files to Remove
```
❌ selfdrive/ui/qt/network/BLUETOOTH_ARCHITECTURE.md (deleted - wrong architecture)
❌ selfdrive/ui/qt/network/BLUETOOTH_GAPS.md (deleted - wrong gap analysis)
```

### Update SConscript (Week 1)
```python
widgets_src = [
    # Existing
    "qt/widgets/bluetooth.cc",
    "qt/network/bluetooth_manager.cc",
    # Add new server files
    "qt/network/spp_server.cc",
    "qt/network/spp_connection_handler.cc",
    "qt/network/elm327_emulator.cc",
    "qt/network/navigation_handler.cc",
]
```

---

## Testing Plan

### Week 1: SPP Server
- [ ] Phone discovers "EnhancedOpenPilot OBD"
- [ ] Phone pairs successfully
- [ ] Phone connects via SPP
- [ ] Send "ATZ\r" → receive "ELM327 v1.5\r\r>"

### Week 2: OBD Emulation
- [ ] Torque app connects
- [ ] Dashboard shows speed (matches actual)
- [ ] Dashboard shows RPM (matches actual)
- [ ] No errors in app

### Week 3: Navigation
- [ ] HERE app sends "CMD:TURN_LEFT"
- [ ] cereal receives NavigationCommand
- [ ] plannerd integrates command

### Week 4: Production
- [ ] Reboot RK3588S2 → auto-discoverable
- [ ] Phone auto-reconnects
- [ ] Multi-device (2+ phones connected)
- [ ] No crashes, no memory leaks

---

## Current Status

### Completed (UI Layer - WRONG ARCHITECTURE)
- ✅ BluetoothManager class (CLIENT mode)
- ✅ Device scanning and categorization
- ✅ Pairing workflow
- ✅ UI integration

### Required (Server Implementation)
- ❌ SPP server registration
- ❌ Connection handler
- ❌ ELM327 emulator
- ❌ Navigation command handler
- ❌ Cereal integration
- ❌ UI update for server mode

---

**Checklist Version**: 2.0
**Last Updated**: 2026-01-26
**Architecture**: SERVER MODE
**Status**: Planning Complete → Ready for Week 1 Implementation
