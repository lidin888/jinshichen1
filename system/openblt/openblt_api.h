#pragma once

#include <string>
#include <functional>
#include <memory>

namespace openblt {

/**
 * Standard OpenBLT API
 * 
 * This provides a consistent interface for OpenBLT firmware updates
 * using proven OpenBLT tools.
 */

// Standard configuration
struct OpenBLTConfig {
    std::string device_type = "auto";           // Device type (auto, TC275, STM32, etc.)
    std::string communication_method = "auto";  // USB, RS232, or auto
    std::string port = "/dev/ttyUSB0";         // Serial port for RS232
    uint32_t baudrate = 115200;                // Baud rate for RS232
    uint32_t timeout_seconds = 300;            // Operation timeout
    bool validate_signatures = true;           // Validate firmware signatures
    bool allow_rollback = true;                // Allow rollback on failure
};

// Standard update result
struct OpenBLTResult {
    bool success;
    std::string message;
    int error_code;
    uint32_t bytes_transferred;
    uint32_t duration_ms;
};

// Standard firmware info
struct OpenBLTFirmwareInfo {
    std::string device_type;
    std::string version;
    uint32_t start_address;
    uint32_t end_address;
    size_t total_size;
    bool is_valid;
};

// Standard device info
struct OpenBLTDeviceInfo {
    std::string device_name;
    std::string bootloader_version;
    std::string firmware_version;
    bool is_bootloader_mode;
    bool is_ready_for_update;
};

/**
 * Standard OpenBLT service interface
 */
class OpenBLTService {
public:
    virtual ~OpenBLTService() = default;
    
    // Main operations
    virtual bool start_update(const std::string& device_type = "auto") = 0;
    virtual bool cancel_update() = 0;
    virtual bool check_for_updates() = 0;
    virtual bool validate_firmware(const std::string& firmware_file) = 0;
    
    // Device management
    virtual std::vector<std::string> get_connected_devices() = 0;
    virtual OpenBLTDeviceInfo get_device_info(const std::string& device_type) = 0;
    virtual bool is_device_connected(const std::string& device_type) = 0;
    
    // Status and monitoring
    virtual bool is_update_in_progress() const = 0;
    virtual std::string get_last_error() const = 0;
};

/**
 * Standard OpenBLT tools implementation
 * 
 * This uses OpenBLT's proven command-line tools for firmware updates.
 */
class OpenBLTToolsService : public OpenBLTService {
public:
    OpenBLTToolsService(const OpenBLTConfig& config = OpenBLTConfig());
    ~OpenBLTToolsService();
    
    // OpenBLTService interface
    bool start_update(const std::string& device_type = "auto") override;
    bool cancel_update() override;
    bool check_for_updates() override;
    bool validate_firmware(const std::string& firmware_file) override;
    
    std::vector<std::string> get_connected_devices() override;
    OpenBLTDeviceInfo get_device_info(const std::string& device_type) override;
    bool is_device_connected(const std::string& device_type) override;
    
    bool is_update_in_progress() const override { return update_in_progress; }
    std::string get_last_error() const override { return last_error; }

private:
    OpenBLTConfig config;
    std::unique_ptr<SimpleOpenBLTUpdater> updater;
    std::atomic<bool> update_in_progress{false};
    std::string last_error;
};

/**
 * Standard OpenBLT factory
 */
class OpenBLTFactory {
public:
    static std::unique_ptr<OpenBLTService> create_service(const OpenBLTConfig& config = OpenBLTConfig());
    static std::unique_ptr<OpenBLTService> create_production_service();
    static std::unique_ptr<OpenBLTService> create_development_service();
    static std::unique_ptr<OpenBLTService> create_testing_service();
};

// Standard progress callback
using OpenBLTProgressCallback = std::function<void(int percentage, const std::string& operation)>;

} // namespace openblt