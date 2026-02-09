# Bluetooth for ADAS - Technical Documentation

## Overview

This Bluetooth implementation is specifically designed for **aftermarket ADAS systems** running on **RK3588S2**. The RK3588S2 acts as a **Bluetooth SERVER** emulating an ELM327 OBD-II adapter, accepting connections from mobile phones and navigation devices.

**Architecture**: Classic Bluetooth (BR/EDR) SERVER mode for high-performance, reliable connections.

---

## System Architecture

### RK3588S2 as Bluetooth Server

```
Mobile Phone                    RK3588S2 (EnhancedOpenPilot)
┌──────────────┐               ┌─────────────────────────┐
│ OBD App      │──discover──→  │ SPP Server              │
│ (Torque)     │──pair─────→  │ (ELM327 Emulator)       │
│              │──connect──→  │                         │
│              │               │ ┌─────────────────────┐ │
│              │←──OBD data──  │ │ Vehicle CAN → cereal│ │
│              │               │ │ ADAS data → cereal  │ │
└──────────────┘               │ └─────────────────────┘ │
                               └─────────────────────────┘

HERE Map App                   RK3588S2 (EnhancedOpenPilot)
┌──────────────┐               ┌─────────────────────────┐
│ Navigation   │──discover──→  │ SPP Server              │
│ (HERE WeGo)  │──pair─────→  │ (Navigation Receiver)   │
│              │──connect──→  │                         │
│ Route data →─┼──────────→   │ → cereal → plannerd    │
│ ← Position ──┼←─────────────│ ← locationd ← cereal   │
└──────────────┘               └─────────────────────────┘
```

**Key Point**: Mobile devices discover and connect TO the RK3588S2, not the other way around.

---

## Supported Use Cases

### 1. 📱 Mobile Phone OBD Apps

**Purpose**: Vehicle diagnostics and real-time monitoring

**How it works**:
1. Phone scans for Bluetooth OBD adapters
2. Finds "EnhancedOpenPilot OBD" (RK3588S2 advertising as ELM327)
3. Pairs and connects via SPP
4. Sends OBD-II commands (e.g., "010D" = vehicle speed)
5. RK3588S2 responds with vehicle data from CAN bus

**Services Used**:
- **SPP (Serial Port Profile)**: Bidirectional ELM327 protocol

**Compatible Apps**:
- Torque Pro / Lite
- OBD Car Doctor
- DashCommand
- Car Scanner ELM OBD2
- Any app supporting ELM327 Bluetooth

**Example OBD-II Commands**:
```
Phone → RK3588S2:  "ATZ"      (Reset)
RK3588S2 → Phone:  "ELM327 v1.5"

Phone → RK3588S2:  "010D"     (Vehicle speed)
RK3588S2 → Phone:  "41 0D 50" (80 km/h)

Phone → RK3588S2:  "010C"     (Engine RPM)
RK3588S2 → Phone:  "41 0C 1A F0" (6900 RPM)
```

**Data Source**:
- CAN bus via `selfdrive/car/` interfaces
- ADAS state via `controlsd`, `plannerd`
- All data routed through cereal message bus

---

### 2. 🗺️ Navigation Apps (HERE Map ADAS)

**Purpose**: Advanced navigation and ADAS route guidance

**How it works**:
1. Phone runs HERE WeGo or similar navigation app
2. App discovers "EnhancedOpenPilot Navigation" via Bluetooth
3. Connects via SPP
4. Sends route updates, turn-by-turn guidance, hazard warnings
5. Receives current position from RK3588S2 GPS

**Services Used**:
- **SPP (Serial Port Profile)**: Route data exchange
- **PAN (Personal Area Network)**: Optional internet tethering

**Compatible Apps**:
- HERE WeGo
- Google Maps (with Bluetooth tethering)
- Waze
- TomTom GO

**Data Flow**:
```
Phone → RK3588S2: Route waypoints, turn instructions
RK3588S2 → cereal → plannerd: Integrate with ADAS path planning
locationd → cereal → RK3588S2 → Phone: Current GPS position
```

---

### 3. 🎙️ Voice Control Apps

**Purpose**: Hands-free ADAS commands

**How it works**:
1. Phone connects to "EnhancedOpenPilot Voice" via Bluetooth
2. User speaks: "Turn left ahead", "Increase following distance", "Exit navigation"
3. Phone's voice assistant (Siri/Google) processes speech → text
4. Text command sent to RK3588S2 via SPP
5. RK3588S2 executes ADAS command

**Services Used**:
- **SPP**: Text command transmission (NOT audio streaming)
- **HFP (Hands-Free Profile)**: Optional microphone for phone calls

**Note**: We do NOT stream audio. Voice recognition happens on phone, only text commands sent to RK3588S2.

**Example Commands**:
```
User: "Navigate to home"
Phone → RK3588S2: "CMD:NAV_HOME"
RK3588S2: Activates route planner

User: "Set cruise speed 80"
Phone → RK3588S2: "CMD:CRUISE_80"
RK3588S2: Sets ACC target speed
```

---

### 4. 📊 ADAS Monitoring Apps

**Purpose**: Real-time ADAS telemetry and configuration

**How it works**:
1. Custom mobile app connects to "EnhancedOpenPilot Data"
2. Receives live ADAS data: lane position, detected objects, planned path
3. Sends configuration: enable/disable features, adjust parameters
4. Logs trips and events

**Services Used**:
- **SPP**: Bidirectional data streaming
- **OBEX**: Optional log file transfer

**Data Examples**:
```
RK3588S2 → Phone:
{
  "speed": 75,
  "lane_position": -0.12,
  "lead_distance": 45.3,
  "steering_angle": 2.5,
  "engaged": true
}

Phone → RK3588S2:
{
  "set_op_long_enabled": true,
  "set_following_distance": 2.5
}
```

---

## Why Classic Bluetooth (BR/EDR)?

**Performance Requirements**:
- **High throughput**: 2-3 Mbps (vs 1 Mbps for BLE)
- **Low latency**: ~40ms (vs ~100ms for BLE)
- **Reliable connections**: Better for continuous data streams
- **Compatibility**: All phones support Classic BT

**BLE is NOT suitable for**:
- Real-time OBD-II data (latency too high)
- Route guidance updates (throughput too low)
- ADAS telemetry streaming (unreliable)

**BLE is only used for** (separate service):
- Low-power sensors (tire pressure, temperature)
- Handled by `system/bluetoothd/` services

---

## Device Discovery & Pairing

### How Phones Discover RK3588S2

**Bluetooth Device Class**: `0x1F00` (Computer/Vehicle)

**Advertised Services**:
- SPP: Serial Port Profile (ELM327)
- PAN: Personal Area Networking (optional)
- HFP: Hands-Free Profile (optional)

**Device Name**: Configurable via UI
- Default: "EnhancedOpenPilot OBD"
- Alternative: "EnhancedOpenPilot ADAS"

### Pairing Security

**SSP (Secure Simple Pairing)**:
- Modern pairing with ECDH key exchange
- Numeric comparison or "Just Works" mode
- Encrypted connections (AES-CCM)

**PIN Code Fallback**:
- For legacy devices
- Default PIN: "1234" (configurable)

**Auto-Trust**:
- Once paired, device is trusted
- Auto-reconnect on next boot
- No re-pairing required

---

## Multi-Device Support

**Simultaneous Connections**:
- ✅ Phone 1 (OBD app) + Phone 2 (Navigation) simultaneously
- ✅ Up to 7 devices connected (BlueZ limit)
- ✅ Each device gets independent SPP channel

**No Connection Priority Needed**:
- All connections accepted
- Data routing handled per-device
- No conflicts (different RFCOMM channels)

---

## Security

### Connection Security

- **Encryption**: All SPP data encrypted (AES-CCM)
- **Authentication**: Mutual authentication during pairing
- **Authorization**: Only paired devices can connect
- **No public access**: Discoverable only when user enables

### Data Privacy

- **Local processing**: No cloud services required
- **User control**: Enable/disable Bluetooth anytime
- **Audit logs**: All connections logged to cereal

---

## Integration with EnhancedOpenPilot

### Message Bus Integration

**Cereal Messages** (to be added to `cereal/log.capnp`):

```capnp
struct OBDRequest {
  mode @0 :UInt8;        # 01 = current, 02 = freeze frame
  pid @1 :UInt8;         # Parameter ID (0D = speed, 0C = RPM)
  clientAddress @2 :Text;
}

struct OBDResponse {
  data @0 :Data;         # Raw OBD response bytes
  timestamp @1 :UInt64;
}

struct NavigationCommand {
  type @0 :Text;         # "route", "turn", "hazard"
  data @1 :Text;         # JSON data
  source @2 :Text;       # Device address
}

struct VoiceCommand {
  command @0 :Text;      # Parsed text command
  confidence @1 :Float32;
  source @2 :Text;
}
```

### Data Sources

**Vehicle Data** (`selfdrive/car/`):
- Speed, RPM, throttle, brake
- Coolant temp, fuel level
- Diagnostic trouble codes (DTCs)

**ADAS Data** (`controlsd`, `plannerd`):
- Engagement state
- Lane position
- Lead vehicle distance
- Planned trajectory

**Sensor Data** (`locationd`, `sensord`):
- GPS position, heading
- IMU data (acceleration, gyro)
- Camera detections

---

## Performance Optimizations

### Connection Management

- **Keep-alive**: Maintain connections during driving
- **Auto-reconnect**: Paired devices reconnect on boot
- **Graceful disconnect**: Proper cleanup on power-off

### Data Efficiency

- **Adaptive rate**: OBD responses only when requested (not streaming)
- **Compression**: Optional for telemetry data
- **Buffering**: Handle temporary connection drops

### Power Management

- **Discoverable timeout**: Auto-disable after 5 minutes
- **Idle disconnect**: Close unused connections after 10 minutes
- **Wake-on-connect**: Support incoming connections during sleep

---

## Troubleshooting

### Phone Cannot Discover RK3588S2

**Check**:
1. Bluetooth powered on: Settings → Network → Bluetooth
2. Discoverable mode enabled
3. No existing pairing (remove old pairing from phone)
4. BlueZ service running: `systemctl status bluetooth`

**Fix**:
```bash
# Restart BlueZ
sudo systemctl restart bluetooth

# Check adapter status
bluetoothctl show

# Enable discoverable
bluetoothctl discoverable on
```

### Pairing Fails

**Common causes**:
1. Wrong PIN code
2. Phone out of range
3. Bluetooth interference
4. D-Bus permissions issue

**Fix**:
```bash
# Remove old pairing
bluetoothctl remove <device_address>

# Check logs
journalctl -u bluetooth -f
```

### Connection Drops

**Check**:
1. Signal strength (RSSI > -70 dBm)
2. RF interference (WiFi, microwave)
3. Too many devices connected (max 7)
4. BlueZ memory issues

**Fix**:
```bash
# Disconnect unused devices
bluetoothctl disconnect <address>

# Monitor connections
watch -n1 'bluetoothctl devices | grep Connected'
```

### OBD App Cannot Connect

**Check**:
1. SPP service registered with BlueZ
2. RFCOMM channel available
3. App using correct protocol (ELM327)
4. Firewall not blocking

**Fix**:
```bash
# Check SPP service
sdptool browse local

# List RFCOMM channels
ls -la /dev/rfcomm*

# Check SPP server logs
journalctl -f | grep spp_server
```

---

## Hardware Requirements

### RK3588S2 Bluetooth

**Built-in Bluetooth**:
- Integrated Bluetooth 5.0/5.2
- Classic BR/EDR + BLE dual-mode
- USB-connected RTL8822CE (if using external module)

**Antenna**:
- Internal PCB antenna (sufficient for in-vehicle use)
- External antenna connector (optional for better range)

**Range**:
- Class 1: Up to 100m (open field)
- Class 2: Up to 10m (typical in-vehicle)

---

## API Reference

### SPPServer Class

```cpp
class SPPServer : public QObject {
  Q_OBJECT
public:
  // Register SPP service with BlueZ
  bool registerService(const QString &name, const QString &description);

  // Set discoverable mode
  void setDiscoverable(bool enabled, uint32_t timeout = 0);

  // Accept incoming connection
  void acceptConnection(int fd, const QString &address);

  // Send data to specific client
  void sendData(const QString &address, const QByteArray &data);

  // Broadcast to all clients
  void broadcastData(const QByteArray &data);

signals:
  void connectionReceived(const QString &address);
  void dataReceived(const QByteArray &data, const QString &address);
  void connectionClosed(const QString &address);
};
```

### ELM327Emulator Class

```cpp
class ELM327Emulator : public QObject {
  Q_OBJECT
public:
  // Process incoming OBD command
  QByteArray processCommand(const QString &cmd);

  // Get data from cereal message bus
  QVariant getCerealValue(const QString &signal);

  // AT command handlers
  QByteArray handleReset();
  QByteArray handleProtocol(const QString &protocol);
  QByteArray handleEcho(bool enabled);

  // OBD-II PID handlers
  QByteArray handleMode01(uint8_t pid);  // Current data
  QByteArray handleMode02(uint8_t pid);  // Freeze frame
  QByteArray handleMode03();             // DTCs
};
```

---

## Future Enhancements

### Potential Features (Not Implemented)

- [ ] Wireless firmware updates via OBEX
- [ ] Remote diagnostics and debugging
- [ ] Fleet management integration
- [ ] Cloud sync for logs and config
- [ ] Multi-language support

### NOT Planned (Entertainment Features)

- ❌ Audio streaming (A2DP)
- ❌ Media controls (AVRCP)
- ❌ Headset support
- ❌ Music playback
- ❌ Bluetooth speakers

---

## References

- **BlueZ Documentation**: http://www.bluez.org/
- **Bluetooth Core Spec**: https://www.bluetooth.com/specifications/specs/
- **SPP Profile**: Serial Port Profile specification
- **ELM327 Protocol**: https://www.elmelectronics.com/wp-content/uploads/2017/01/ELM327DS.pdf
- **Qt DBus**: https://doc.qt.io/qt-5/qtdbus-index.html

---

**Document Version**: 2.0
**Last Updated**: 2026-01-26
**Architecture**: SERVER MODE (Bluetooth Server)
**Hardware**: RK3588S2
