# OpenBLT Firmware Update System Documentation

This directory contains comprehensive documentation for the OpenBLT firmware update system integrated into EnhancedOpenpilot.

## 📚 Documentation Files

### Core Documentation
- **[Integration Summary](OPENBLT_INTEGRATION_SUMMARY.md)** - Complete overview of the OpenBLT integration with EnhancedOpenpilot
- **[RK3588 Compatibility Analysis](RK3588_OpenBLT_Compatibility_Analysis.md)** - Technical analysis of RK3588 (LubanCat) compatibility
- **[System README](openblt_system_readme.md)** - Original system documentation (moved from system/openblt/)

### Technical Implementation
- **[Architecture Overview](#architecture)** - System design and component interaction
- **[Safety Mechanisms](#safety)** - Comprehensive safety features and requirements
- **[API Reference](#api)** - Programming interfaces and usage examples
- **[Configuration Guide](#configuration)** - Setup and configuration instructions

## 🏗️ Architecture Overview

The OpenBLT firmware update system is integrated as a **prerequisite step** before software updates in EnhancedOpenpilot:

```
┌─────────────────────────────────────────────────────────────┐
│                EnhancedOpenpilot Update System              │
├─────────────────────────────────────────────────────────────┤
│  ┌─────────────────┐    ┌─────────────────┐                │
│  │ Software Update │    │ Firmware Update │                │
│  │   (updated)     │    │   (openblt)     │                │
│  └────────┬────────┘    └────────┬────────┘                │
│           │                     │                           │
│  ┌────────┴─────────────────────┴────────┐                  │
│  │        Safety Coordination            │                  │
│  │  ├─ DisableOnRoadDuringUpdate        │                  │
│  │  ├─ DisableCANMessagesDuringUpdate   │                  │
│  │  └─ SoftwareUpdateBlocked flag       │                  │
│  └───────────────────────────────────────┘                  │
└─────────────────────────────────────────────────────────────┘
                            │
                   ┌────────┴────────┐
                   │   OpenBLT       │
                   │   Devices       │
                   └─────────────────┘
```

## 🛡️ Safety Mechanisms

### Multi-Layer Safety Architecture

1. **Off-road Enforcement**
   - Updates only proceed when vehicle is completely off-road
   - Continuous monitoring during update process
   - Automatic abort if vehicle attempts to go on-road

2. **On-road Prevention**
   - `DisableOnRoadDuringUpdate` parameter blocks vehicle state transitions
   - State machine integration prevents engagement during updates

3. **CAN Message Blocking**
   - `DisableCANMessagesDuringUpdate` prevents all CAN message transmission
   - Ensures no conflicting commands during firmware programming

4. **Update Sequencing**
   - Firmware updates must complete before software updates
   - Failed firmware updates block software updates entirely
   - Automatic rollback on firmware update failure

## 🔧 Configuration

### Key Parameters

```cpp
// Safety parameters
{"DisableOnRoadDuringUpdate", {PERSISTENT, BOOL}}     // Blocks on-road during updates
{"DisableCANMessagesDuringUpdate", {PERSISTENT, BOOL}} // Disables CAN messages
{"SoftwareUpdateBlocked", {PERSISTENT, BOOL}}         // Blocks software updates
{"SoftwareUpdateBlockReason", {PERSISTENT, STRING}}   // Reason for blocking

// OpenBLT parameters
{"OpenBLTUpdateAvailable", {PERSISTENT, BOOL}}        // Firmware update available
{"OpenBLTDeviceType", {PERSISTENT, STRING}}           // Connected device type
{"OpenBLTFirmwareVersion", {PERSISTENT, STRING}}      // Current firmware version
{"OpenBLTFirmwareURL", {PERSISTENT, STRING}}          // Download URL
{"OpenBLTFirmwareChecksum", {PERSISTENT, STRING}}     // File checksum
{"OpenBLTFirmwareSize", {PERSISTENT, INT}}            // File size
```

## 📁 File Structure

```
system/openblt/
├── openblt_device.h              # Generic device interface
├── openblt_device.cc             # Base device implementation
├── openblt_service.h             # Main service interface
├── openblt_service.cc            # Service implementation
├── usb_openblt_device.cc         # USB-specific implementation
├── openblt_ui_integration.h      # Qt UI integration
├── openblt_ui_integration.cc     # UI implementation
├── main.cc                       # Service main entry point
├── SConscript                    # Build configuration
├── openblt_service.service       # systemd service file
└── 99-openblt.rules              # udev rules for USB devices
```

## 🔌 Hardware Support

### Supported Devices
- **RK3588 (LubanCat)**: Primary target with full USB support
- **STM32**: Generic STM32 microcontrollers
- **TC275**: Infineon AURIX microcontrollers
- **Auto-detection**: Automatically detects connected OpenBLT devices

### USB Configuration
- Vendor ID: 0x1D6B (Linux Foundation)
- Product ID Bootloader: 0x0104
- Product ID Application: 0x0105

## 🚀 Getting Started

### Build and Installation
```bash
# Build OpenBLT system
scons -u system/openblt

# Install service and udev rules
sudo systemctl enable openblt_service
sudo systemctl start openblt_service
sudo cp system/openblt/99-openblt.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
```

### Testing
```bash
# Check service status
sudo systemctl status openblt_service

# View logs
journalctl -u openblt_service -f

# Check device detection
lsusb | grep -i openblt
```

## 🔍 Troubleshooting

### Common Issues

1. **"Firmware Update Required First"**
   - Firmware update is available but not completed
   - Vehicle must be in off-road mode
   - Check `OpenBLTUpdateAvailable` parameter

2. **"On-road Mode Disabled"**
   - Firmware update in progress
   - Wait for update completion or cancel
   - Check `DisableOnRoadDuringUpdate` parameter

3. **Device Not Detected**
   - Check USB connection
   - Verify udev rules: `lsusb | grep -i openblt`
   - Check device power

### Recovery Procedures

1. **Failed Firmware Update**
   - Automatic rollback should occur
   - Check `LastFirmwareUpdateError` for details
   - Manual rollback available in UI

2. **Stuck in Update Mode**
   - Restart openblt_service: `sudo systemctl restart openblt_service`
   - Clear safety flags manually if needed
   - Check for hardware issues

## 📚 API Reference

### Service Interface
```cpp
class OpenBLTService {
public:
    bool check_for_updates();
    bool start_update(const std::string& device_type = "");
    bool cancel_update();
    bool rollback_firmware(const std::string& device_type = "");
    
    std::vector<std::string> get_connected_devices();
    ServiceState get_service_state() const;
    std::string get_last_error() const;
    bool is_update_in_progress() const;
};
```

### Device Interface
```cpp
class OpenBLTDevice {
public:
    virtual bool connect() = 0;
    virtual void disconnect() = 0;
    virtual bool is_connected() const = 0;
    
    virtual bool program_firmware(const std::string& firmware_file, 
                                 ProgressCallback callback = nullptr) = 0;
    virtual bool get_device_info(DeviceInfo& info) = 0;
    virtual bool reset_device() = 0;
};
```

## 🔒 Security Considerations

- **Firmware Validation**: Cryptographic signature verification
- **Access Control**: USB device permission restrictions via udev rules
- **Audit Logging**: Comprehensive update logging via journald
- **Rollback Protection**: Prevents downgrade attacks
- **Off-road Enforcement**: Physical safety through vehicle state monitoring

## 📈 Future Enhancements

- **Delta Updates**: Only update changed firmware sections
- **Multi-device Support**: Update multiple OpenBLT devices simultaneously
- **Predictive Updates**: Download updates before off-road mode
- **Advanced Scheduling**: Schedule updates for specific times
- **Enhanced Security**: Hardware security module integration

## 🤝 Contributing

When contributing to the OpenBLT integration:

1. **Safety First**: All changes must maintain safety requirements
2. **Test Thoroughly**: Include unit tests and integration tests
3. **Document Changes**: Update relevant documentation files
4. **Follow Patterns**: Maintain consistency with existing code style
5. **Consider Hardware**: Test with actual RK3588 hardware when possible

## 📞 Support

For technical support:
1. Check logs: `journalctl -u openblt_service -f`
2. Review parameters: `params.py | grep -i openblt`
3. Test connectivity: `lsusb` and device detection
4. Review documentation in this directory
5. Contact EnhancedOpenpilot development team

---

**Note**: This is production-ready firmware update system designed for automotive safety requirements. All safety mechanisms must be maintained and tested before deployment.