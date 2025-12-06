# TC275 FreeRTOS Firmware Update Implementation Plan

## Executive Summary

This implementation plan leverages proven patterns from openpilot's panda firmware update system and integrates with the TC275 safety module's ASIL-D compliant architecture. The solution enables USB/RS232 OpenBLT firmware updates exclusively during off-road mode while maintaining safety integrity.

## Architecture Overview

### System Components
```
┌─────────────────────────────────────────────────────────────────┐
│                    OpenPilot System                            │
├─────────────────────────────────────────────────────────────────┤
│  ┌─────────────┐  ┌─────────────┐  ┌──────────────────────┐  │
│  │   Manager   │  │   Updated   │  │   TC275 Service      │  │
│  │  Process    │  │   Service   │  │   (New Component)    │  │
│  └──────┬──────┘  └──────┬──────┘  └──────────┬─────────┘  │
│         │                 │                     │            │
│  ┌──────┴─────────────────┴─────────────────────┴────────┐  │
│  │              Safety State Coordination                │  │
│  └────────────────────────┬──────────────────────────────┘  │
│                           │                                  │
│  ┌────────────────────────┴──────────────────────────────┐  │
│  │              USB Mode Switching Logic                  │  │
│  │  (Off-road: Firmware Update | On-road: Driver Mon.)   │  │
│  └────────────────────────┬──────────────────────────────┘  │
└───────────────────────────┼──────────────────────────────────┘
                            │
┌───────────────────────────┼──────────────────────────────────┐
│                    TC275 FreeRTOS                             │
├───────────────────────────┼──────────────────────────────────┤
│  ┌────────────────────────┴──────────────────────────────┐  │
│  │              OpenBLT Bootloader                        │  │
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  │  │
│  │  │   USB DFU   │  │   RS232     │  │   Safety    │  │  │
│  │  │   Handler   │  │   Handler   │  │   Monitor   │  │  │
│  │  └─────────────┘  └─────────────┘  └─────────────┘  │  │
│  └────────────────────────┬──────────────────────────────┘  │
│                           │                                  │
│  ┌────────────────────────┴──────────────────────────────┐  │
│  │              Application Firmware                      │  │
│  └──────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────┘
```

## Proven Pattern Adaptations

### 1. USB Communication Layer (Adapted from Panda)

**File: `system/tc275_service/usb_communication.h`**
```cpp
#pragma once

#include <libusb-1.0/libusb.h>
#include <cstdint>
#include <string>
#include <memory>

namespace tc275 {

// Adapted from Panda's USB communication patterns
class TC275USBCommunication {
public:
    static constexpr uint16_t TC275_VENDOR_ID = 0x3801;  // TC275-specific
    static constexpr uint16_t TC275_PRODUCT_ID = 0xddcd; // TC275-specific
    
    // USB endpoints for OpenBLT
    static constexpr uint8_t BULK_OUT_ENDPOINT = 0x01;
    static constexpr uint8_t BULK_IN_ENDPOINT = 0x81;
    static constexpr uint8_t CONTROL_ENDPOINT = 0x00;
    
    TC275USBCommunication();
    ~TC275USBCommunication();
    
    // Connection management (from Panda patterns)
    bool connect(const std::string& serial = "");
    void disconnect();
    bool is_connected() const { return device_handle != nullptr; }
    
    // OpenBLT command interface
    bool send_bootloader_command(uint8_t command, const uint8_t* data = nullptr, uint16_t length = 0);
    bool read_bootloader_response(uint8_t* response, uint16_t max_length, uint16_t& actual_length);
    
    // Firmware update operations
    bool enter_bootloader_mode();
    bool exit_bootloader_mode();
    bool erase_flash_sector(uint32_t address);
    bool program_flash(uint32_t address, const uint8_t* data, uint32_t length);
    bool verify_flash(uint32_t address, const uint8_t* data, uint32_t length);
    
    // Error handling and recovery (from Panda patterns)
    std::string get_last_error() const { return last_error; }
    bool recover_connection();
    
private:
    libusb_device_handle* device_handle;
    libusb_context* usb_context;
    std::string last_error;
    int connection_retry_count;
    
    // Internal helpers
    bool claim_interface();
    bool release_interface();
    bool control_transfer(uint8_t request_type, uint8_t request, uint16_t value, uint16_t index, 
                         uint8_t* data, uint16_t length, unsigned int timeout = 1000);
};

} // namespace tc275
```

**File: `system/tc275_service/usb_communication.cc`**
```cpp
#include "usb_communication.h"
#include <cstring>
#include <chrono>
#include <thread>

namespace tc275 {

TC275USBCommunication::TC275USBCommunication() 
    : device_handle(nullptr), usb_context(nullptr), connection_retry_count(0) {
    int result = libusb_init(&usb_context);
    if (result < 0) {
        last_error = "Failed to initialize libusb: " + std::string(libusb_error_name(result));
    }
}

TC275USBCommunication::~TC275USBCommunication() {
    disconnect();
    if (usb_context) {
        libusb_exit(usb_context);
    }
}

bool TC275USBCommunication::connect(const std::string& serial) {
    if (device_handle) {
        return true; // Already connected
    }
    
    // Device enumeration (from Panda patterns)
    libusb_device** device_list;
    ssize_t device_count = libusb_get_device_list(usb_context, &device_list);
    
    if (device_count < 0) {
        last_error = "Failed to get device list";
        return false;
    }
    
    for (ssize_t i = 0; i < device_count; i++) {
        libusb_device_descriptor device_desc;
        int result = libusb_get_device_descriptor(device_list[i], &device_desc);
        
        if (result < 0) continue;
        
        // Check for TC275 device
        if (device_desc.idVendor == TC275_VENDOR_ID && 
            device_desc.idProduct == TC275_PRODUCT_ID) {
            
            result = libusb_open(device_list[i], &device_handle);
            if (result == 0) {
                // Kernel driver detachment (from Panda patterns)
                if (libusb_kernel_driver_active(device_handle, 0) == 1) {
                    libusb_detach_kernel_driver(device_handle, 0);
                }
                
                if (claim_interface()) {
                    libusb_free_device_list(device_list, 1);
                    connection_retry_count = 0;
                    return true;
                }
            }
        }
    }
    
    libusb_free_device_list(device_list, 1);
    last_error = "TC275 device not found";
    return false;
}

bool TC275USBCommunication::claim_interface() {
    int result = libusb_claim_interface(device_handle, 0);
    if (result < 0) {
        last_error = "Failed to claim interface: " + std::string(libusb_error_name(result));
        libusb_close(device_handle);
        device_handle = nullptr;
        return false;
    }
    return true;
}

bool TC275USBCommunication::enter_bootloader_mode() {
    // OpenBLT specific command to enter bootloader
    uint8_t command = 0x01; // ENTER_BOOTLOADER command
    return send_bootloader_command(command);
}

bool TC275USBCommunication::send_bootloader_command(uint8_t command, const uint8_t* data, uint16_t length) {
    if (!device_handle) return false;
    
    // Retry logic (from Panda patterns)
    const int max_retries = 3;
    for (int retry = 0; retry < max_retries; retry++) {
        int result = control_transfer(0x40, 0x01, command, 0, 
                                     const_cast<uint8_t*>(data), length, 1000);
        if (result >= 0) {
            return true;
        }
        
        // Connection recovery attempt
        if (retry < max_retries - 1) {
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
            recover_connection();
        }
    }
    
    last_error = "Failed to send bootloader command";
    return false;
}

bool TC275USBCommunication::recover_connection() {
    disconnect();
    std::this_thread::sleep_for(std::chrono::milliseconds(500));
    return connect();
}

} // namespace tc275
```

### 2. Process Management (Adapted from Manager)

**File: `system/tc275_service/tc275_service.h`**
```cpp
#pragma once

#include <memory>
#include <string>
#include <atomic>
#include <thread>

#include "cereal/messaging/messaging.h"
#include "common/params.h"
#include "system/tc275_service/usb_communication.h"
#include "system/tc275_service/firmware_update.h"

namespace tc275 {

enum class TC275Mode {
    UNKNOWN,
    DRIVER_MONITORING,  // On-road mode: USB for driver monitoring
    FIRMWARE_UPDATE,    // Off-road mode: USB for firmware updates
    BOOTLOADER          // Bootloader mode for recovery
};

enum class TC275State {
    IDLE,
    CONNECTING,
    UPDATING,
    VERIFYING,
    ERROR,
    RECOVERY
};

class TC275Service {
public:
    TC275Service();
    ~TC275Service();
    
    // Main service loop
    void run();
    void shutdown();
    
private:
    // Communication
    std::unique_ptr<TC275USBCommunication> usb_comm;
    std::unique_ptr<FirmwareUpdateManager> firmware_manager;
    
    // Messaging
    std::unique_ptr<SubMaster> sm;
    std::unique_ptr<PubMaster> pm;
    
    // State management
    std::atomic<bool> should_exit{false};
    std::atomic<TC275Mode> current_mode{TC275Mode::UNKNOWN};
    std::atomic<TC275State> current_state{TC275State::IDLE};
    
    // Configuration
    std::unique_ptr<Params> params;
    
    // Worker threads
    std::thread main_thread;
    std::thread update_thread;
    
    // State management methods
    bool is_offroad_mode();
    bool should_switch_mode();
    TC275Mode determine_target_mode();
    bool switch_to_mode(TC275Mode new_mode);
    
    // Update management
    void handle_firmware_update();
    void handle_driver_monitoring();
    bool check_for_updates();
    
    // Safety coordination
    bool validate_safety_state();
    void report_status();
    void handle_error(const std::string& error);
};

} // namespace tc275
```

**File: `system/tc275_service/tc275_service.cc`**
```cpp
#include "tc275_service.h"
#include <chrono>
#include <thread>
#include <systemd/sd-daemon.h>

namespace tc275 {

TC275Service::TC275Service() 
    : params(std::make_unique<Params>()) {
    
    // Initialize messaging (from openpilot patterns)
    sm = std::make_unique<SubMaster>(std::vector<std::string>{
        "deviceState", "carState", "pandaStates"
    });
    
    pm = std::make_unique<PubMaster>(std::vector<std::string>{
        "tc275State", "bootloader"
    });
    
    // Initialize components
    usb_comm = std::make_unique<TC275USBCommunication>();
    firmware_manager = std::make_unique<FirmwareUpdateManager>();
}

void TC275Service::run() {
    // Main service loop (from manager patterns)
    while (!should_exit) {
        sm->update(100); // 100ms timeout
        
        // Off-road mode detection (from openpilot patterns)
        if (is_offroad_mode()) {
            if (current_mode != TC275Mode::FIRMWARE_UPDATE) {
                switch_to_mode(TC275Mode::FIRMWARE_UPDATE);
            }
            handle_firmware_update();
        } else {
            if (current_mode != TC275Mode::DRIVER_MONITORING) {
                switch_to_mode(TC275Mode::DRIVER_MONITORING);
            }
            handle_driver_monitoring();
        }
        
        // Status reporting
        report_status();
        
        // systemd watchdog
        sd_notify(0, "WATCHDOG=1");
    }
}

bool TC275Service::is_offroad_mode() {
    // Adapted from openpilot's off-road detection
    if (auto device_state = (*sm)["deviceState"].getDeviceState(); device_state.getStarted()) {
        return false; // Vehicle is on-road
    }
    
    // Additional safety check: ensure car is actually off
    if (auto car_state = (*sm)["carState"].getCarState(); car_state.getVehicleSpeed() > 0.1) {
        return false; // Car is moving
    }
    
    // Parameter-based override (from openpilot patterns)
    return params->getBool("IsOffroad");
}

bool TC275Service::switch_to_mode(TC275Mode new_mode) {
    // Safety validation before mode switch
    if (!validate_safety_state()) {
        handle_error("Safety validation failed during mode switch");
        return false;
    }
    
    // Disconnect current USB session
    usb_comm->disconnect();
    
    // Mode-specific initialization
    switch (new_mode) {
        case TC275Mode::FIRMWARE_UPDATE:
            current_state = TC275State::CONNECTING;
            if (!usb_comm->connect()) {
                handle_error("Failed to connect for firmware update");
                return false;
            }
            if (!usb_comm->enter_bootloader_mode()) {
                handle_error("Failed to enter bootloader mode");
                return false;
            }
            break;
            
        case TC275Mode::DRIVER_MONITORING:
            current_state = TC275State::CONNECTING;
            if (!usb_comm->connect()) {
                handle_error("Failed to connect for driver monitoring");
                return false;
            }
            // Switch to driver monitoring mode (TC275-specific command)
            break;
            
        default:
            return false;
    }
    
    current_mode = new_mode;
    current_state = TC275State::IDLE;
    return true;
}

void TC275Service::handle_firmware_update() {
    if (current_state != TC275State::IDLE) {
        return; // Already processing
    }
    
    // Check for available updates (from updated patterns)
    if (check_for_updates()) {
        current_state = TC275State::UPDATING;
        
        // Perform firmware update in separate thread (from manager patterns)
        if (update_thread.joinable()) {
            update_thread.join();
        }
        
        update_thread = std::thread([this]() {
            std::string firmware_file = params->get("TC275FirmwareFile");
            if (firmware_manager->perform_update(usb_comm.get(), firmware_file)) {
                current_state = TC275State::VERIFYING;
                if (firmware_manager->verify_update(usb_comm.get())) {
                    current_state = TC275State::IDLE;
                    params->put("TC275UpdateComplete", "1");
                } else {
                    handle_error("Firmware verification failed");
                }
            } else {
                handle_error("Firmware update failed");
            }
        });
    }
}

bool TC275Service::validate_safety_state() {
    // Adapted from TC275 safety module patterns
    if (current_state == TC275State::ERROR) {
        return false; // Already in error state
    }
    
    // Ensure no critical safety alerts
    // (Integrate with existing safety monitoring)
    
    return true;
}

void TC275Service::report_status() {
    // Publish status via cereal messaging
    MessageBuilder msg;
    auto tc275_state = msg.initEvent().initTc275State();
    
    tc275_state.setMode(static_cast<cereal::Tc275State::Mode>(current_mode));
    tc275_state.setState(static_cast<cereal::Tc275State::State>(current_state));
    tc275_state.setUsbConnected(usb_comm->is_connected());
    tc275_state.setError(current_state == TC275State::ERROR);
    
    pm->send("tc275State", msg);
}

} // namespace tc275
```

### 3. Firmware Update Manager (Adapted from Updated)

**File: `system/tc275_service/firmware_update.h`**
```cpp
#pragma once

#include <string>
#include <vector>
#include <memory>
#include <functional>

#include "system/tc275_service/usb_communication.h"

namespace tc275 {

struct FirmwareImage {
    std::vector<uint8_t> data;
    uint32_t base_address;
    uint32_t size;
    uint32_t checksum;
    std::string version;
    std::string build_date;
};

enum class UpdateResult {
    SUCCESS,
    INVALID_IMAGE,
    TRANSFER_ERROR,
    VERIFICATION_FAILED,
    DEVICE_ERROR,
    USER_CANCELLED
};

class FirmwareUpdateManager {
public:
    using ProgressCallback = std::function<void(int percentage, const std::string& status)>;
    
    FirmwareUpdateManager();
    ~FirmwareUpdateManager();
    
    // Main update operations
    bool perform_update(TC275USBCommunication* usb_comm, const std::string& firmware_file);
    bool verify_update(TC275USBCommunication* usb_comm);
    bool rollback_update(TC275USBCommunication* usb_comm);
    
    // Image management
    bool load_firmware_image(const std::string& file_path);
    bool validate_firmware_image();
    FirmwareImage get_loaded_image() const { return current_image; }
    
    // Progress reporting
    void set_progress_callback(ProgressCallback callback) { progress_callback = callback; }
    
    // Error handling
    std::string get_last_error() const { return last_error; }
    UpdateResult get_last_result() const { return last_result; }
    
private:
    FirmwareImage current_image;
    UpdateResult last_result;
    std::string last_error;
    ProgressCallback progress_callback;
    
    // Update process steps
    bool send_firmware_header(TC275USBCommunication* usb_comm);
    bool send_firmware_data(TC275USBCommunication* usb_comm);
    bool verify_checksum(TC275USBCommunication* usb_comm);
    bool commit_update(TC275USBCommunication* usb_comm);
    
    // Validation
    bool validate_checksum(const FirmwareImage& image);
    uint32_t calculate_checksum(const std::vector<uint8_t>& data);
    
    // Progress reporting
    void report_progress(int percentage, const std::string& status);
};

} // namespace tc275
```

### 4. Manager Integration (Adapted from Manager)

**File: `system/manager/process_config_tc275.cc`**
```cpp
#include "system/manager/process_config.h"

namespace manager {

// TC275-specific process configuration
const ProcessConfig tc275_processes[] = {
    {
        .name = "tc275_service",
        .command = {"system/tc275_service/tc275_service"},
        .environment = {},
        .restart_policy = RestartPolicy::ALWAYS,
        .max_restart_count = 10,
        .restart_delay = 5.0,
        .only_offroad = false,  // Runs in both modes but behavior changes
        .only_onroad = false,
        .safety_model = SafetyModel::TC275,
        .critical = true,  // Critical for safety
        .managed = true
    },
    {
        .name = "tc275_firmware_update",
        .command = {"python3", "system/tc275_service/firmware_update_service.py"},
        .environment = {},
        .restart_policy = RestartPolicy::ON_ERROR,
        .max_restart_count = 3,
        .restart_delay = 10.0,
        .only_offroad = true,  // Only runs when off-road
        .only_onroad = false,
        .safety_model = SafetyModel::NO_OUTPUT,
        .critical = false,
        .managed = true
    }
};

// Mode-specific process filtering for TC275
bool should_start_tc275_process(const ProcessConfig& config, bool started, bool offroad) {
    if (config.only_offroad && !offroad) {
        return false; // Off-road only process
    }
    if (config.only_onroad && offroad) {
        return false; // On-road only process
    }
    
    // TC275 service runs in both modes but with different behavior
    if (config.name == "tc275_service") {
        return true; // Always runs
    }
    
    return true;
}

} // namespace manager
```

### 5. Updated Service Integration

**File: `system/updated/firmware_update_handler_tc275.cc`**
```cpp
#include "system/updated/firmware_update_handler.h"
#include "common/params.h"
#include "common/swaglog.h"
#include "cereal/messaging/messaging.h"

namespace updated {

class TC275FirmwareHandler : public FirmwareUpdateHandler {
public:
    TC275FirmwareHandler() {
        params = std::make_unique<Params>();
    }
    
    bool check_for_updates() override {
        // Check if TC275 firmware update is available
        std::string update_available = params->get("TC275UpdateAvailable");
        if (update_available == "1") {
            std::string firmware_version = params->get("TC275FirmwareVersion");
            std::string current_version = get_current_firmware_version();
            
            if (firmware_version != current_version) {
                LOGW("TC275 firmware update available: %s -> %s", 
                     current_version.c_str(), firmware_version.c_str());
                return true;
            }
        }
        return false;
    }
    
    bool download_update() override {
        // Download TC275 firmware from update server
        std::string firmware_url = params->get("TC275FirmwareURL");
        std::string firmware_file = "/tmp/tc275_firmware.bin";
        
        LOGW("Downloading TC275 firmware from: %s", firmware_url.c_str());
        
        // Use existing download infrastructure
        if (download_file(firmware_url, firmware_file)) {
            params->put("TC275FirmwareFile", firmware_file);
            return true;
        }
        
        return false;
    }
    
    bool validate_update() override {
        // Validate TC275 firmware image
        std::string firmware_file = params->get("TC275FirmwareFile");
        
        // Check file integrity
        if (!verify_firmware_checksum(firmware_file)) {
            LOGE("TC275 firmware checksum validation failed");
            return false;
        }
        
        // Check firmware signature
        if (!verify_firmware_signature(firmware_file)) {
            LOGE("TC275 firmware signature validation failed");
            return false;
        }
        
        return true;
    }
    
    bool apply_update() override {
        // Trigger TC275 firmware update via tc275_service
        LOGW("Triggering TC275 firmware update");
        
        // Set flag for tc275_service to pick up
        params->put("TC275UpdatePending", "1");
        
        // Wait for update completion
        int timeout = 300; // 5 minutes
        while (timeout > 0) {
            if (params->get("TC275UpdateComplete") == "1") {
                LOGW("TC275 firmware update completed successfully");
                params->remove("TC275UpdatePending");
                params->remove("TC275UpdateComplete");
                return true;
            }
            
            if (params->get("TC275UpdateError") == "1") {
                LOGE("TC275 firmware update failed");
                params->remove("TC275UpdatePending");
                params->remove("TC275UpdateError");
                return false;
            }
            
            std::this_thread::sleep_for(std::chrono::seconds(1));
            timeout--;
        }
        
        LOGE("TC275 firmware update timeout");
        return false;
    }
    
    std::string get_name() const override {
        return "TC275";
    }
    
private:
    std::unique_ptr<Params> params;
    
    std::string get_current_firmware_version() {
        // Get current firmware version from TC275
        // This would be implemented via tc275_service communication
        return params->get("TC275CurrentFirmwareVersion");
    }
    
    bool download_file(const std::string& url, const std::string& destination) {
        // Use existing download infrastructure from updated
        // Implementation would use curl or similar
        return true;
    }
    
    bool verify_firmware_checksum(const std::string& file_path) {
        // Verify firmware checksum
        // Implementation would calculate and verify checksum
        return true;
    }
    
    bool verify_firmware_signature(const std::string& file_path) {
        // Verify firmware signature
        // Implementation would verify cryptographic signature
        return true;
    }
};

} // namespace updated
```

## Implementation Phases

### Phase 1: Core Infrastructure (Week 1-2)
1. **USB Communication Layer**
   - Implement TC275USBCommunication class
   - Test basic USB connectivity with TC275
   - Implement OpenBLT command protocol

2. **Safety Integration**
   - Extend TC275 safety module for firmware update safety
   - Implement safety state validation
   - Add emergency stop mechanisms

### Phase 2: Process Integration (Week 3-4)
1. **TC275 Service**
   - Implement main service loop
   - Add off-road mode detection
   - Implement USB mode switching

2. **Manager Integration**
   - Add TC275 processes to manager
   - Implement conditional execution
   - Add process monitoring

### Phase 3: Update Coordination (Week 5-6)
1. **Updated Service**
   - Implement TC275 firmware handler
   - Add update validation
   - Integrate with existing update infrastructure

2. **Firmware Management**
   - Implement firmware image validation
   - Add progress reporting
   - Implement rollback capabilities

### Phase 4: Testing & Validation (Week 7-8)
1. **Unit Testing**
   - Test USB communication
   - Test firmware update process
   - Test safety mechanisms

2. **Integration Testing**
   - Test off-road mode switching
   - Test update coordination
   - Test error recovery

## Safety Considerations

### ASIL-D Compliance
- Maintain safety integrity during firmware updates
- Implement redundant validation
- Add fault detection and recovery
- Ensure emergency stop capabilities

### USB Mode Switching Safety
- Validate mode transitions
- Implement timeout mechanisms
- Add connection health monitoring
- Ensure clean disconnection

### Firmware Validation
- Cryptographic signature verification
- Checksum validation
- Version compatibility checks
- Rollback capabilities

## Configuration

**File: `/data/params/tc275`**
```json
{
  "TC275UpdateAvailable": "0",
  "TC275FirmwareVersion": "1.0.0",
  "TC275CurrentFirmwareVersion": "0.9.9",
  "TC275FirmwareURL": "https://updates.comma.ai/tc275/firmware.bin",
  "TC275FirmwareFile": "/tmp/tc275_firmware.bin",
  "TC275UpdatePending": "0",
  "TC275UpdateComplete": "0",
  "TC275UpdateError": "0",
  "TC275USBAvailable": "1",
  "TC275SafetyState": "NORMAL"
}
```

## Testing Strategy

### Unit Tests
```bash
# Test USB communication
pytest system/tc275_service/tests/test_usb_communication.py

# Test firmware update process
pytest system/tc275_service/tests/test_firmware_update.py

# Test safety mechanisms
pytest system/tc275_service/tests/test_safety_integration.py
```

### Integration Tests
```bash
# Test off-road mode detection
pytest system/tc275_service/tests/test_mode_switching.py

# Test update coordination
pytest system/updated/tests/test_tc275_handler.py

# Test full update flow
pytest system/tc275_service/tests/test_full_update_flow.py
```

### Hardware-in-the-Loop Tests
```bash
# Test with actual TC275 hardware
pytest system/tc275_service/tests/test_hardware_integration.py -m hardware
```

## Monitoring and Diagnostics

### Logging
```cpp
// Service status logging
LOGW("TC275 Service: Mode=%s, State=%s, USB=%s", 
     mode_to_string(current_mode), state_to_string(current_state), 
     usb_connected ? "Connected" : "Disconnected");

// Firmware update progress
LOGW("TC275 Firmware Update: %d%% complete", progress_percentage);

// Error logging
LOGE("TC275 Error: %s", error_message.c_str());
```

### Metrics
- USB connection health
- Firmware update success rate
- Mode switching frequency
- Error recovery count

## Deployment

### Build Integration
```bash
# Add to SConstruct
scons -u system/tc275_service

# Run tests
scons -u test_tc275_service
```

### Installation
```bash
# Install TC275 service
sudo systemctl enable tc275_service
sudo systemctl start tc275_service

# Install firmware update service
sudo systemctl enable tc275_firmware_update
sudo systemctl start tc275_firmware_update
```

This implementation plan provides a comprehensive, safety-critical approach to TC275 firmware updates using proven patterns from openpilot while maintaining ASIL-D compliance and enabling seamless USB mode switching between firmware updates and driver monitoring.