#include "openblt_service.h"
#include <chrono>
#include <thread>
#include <fstream>
#include <sstream>
#include <iomanip>
#include <memory>
#include <systemd/sd-daemon.h>

#include "common/swaglog.h"
#include "common/util.h"
#include "system/openblt/simple_openblt_tools.h"

namespace openblt {

// OpenBLT Service Implementation (Simplified)
OpenBLTService::OpenBLTService() 
    : params(std::make_unique<Params>()),
      current_progress(0),
      current_status("Idle"),
      preferred_device("auto") {
    
    // Initialize messaging
    sm = std::make_unique<SubMaster>(std::vector<std::string>{
        "deviceState", "carState", "pandaStates"
    });
    
    pm = std::make_unique<PubMaster>(std::vector<std::string>{
        "openbltStatus", "openbltUpdate"
    });
    
    // Create simple updater
    updater = std::make_unique<SimpleOpenBLTUpdater>();
    
    LOGW("OpenBLT service (simple integration) initialized");
}

OpenBLTService::~OpenBLTService() {
    if (update_in_progress) {
        cancel_update();
    }
    
    if (main_thread.joinable()) {
        main_thread.join();
    }
    
    if (update_thread.joinable()) {
        update_thread.join();
    }
}

void OpenBLTService::run() {
    LOGW("OpenBLT service (simple integration) starting");
    
    // Notify systemd we're ready
    sd_notify(0, "READY=1");
    
    Ratekeeper ratekeeper(1.0, print_delay_threshold=10.0);
    
    while (!should_exit) {
        sm->update(100); // 100ms timeout
        
        // Discover connected devices
        discover_devices();
        
        // Handle automatic updates if enabled
        if (update_config.mode == UpdateMode::AUTOMATIC && !update_in_progress) {
            if (is_offroad_mode() && validate_update_conditions()) {
                if (check_for_updates()) {
                    start_update();
                }
            }
        }
        
        // Publish status
        publish_device_status();
        if (update_in_progress) {
            publish_update_status();
        }
        
        // systemd watchdog
        sd_notify(0, "WATCHDOG=1");
        
        ratekeeper.keep_time();
    }
    
    LOGW("OpenBLT service (simple integration) stopped");
    sd_notify(0, "STOPPING=1");
}

void OpenBLTService::shutdown() {
    should_exit = true;
}

bool OpenBLTService::check_for_updates() {
    service_state = ServiceState::CHECKING_UPDATES;
    report_progress(0, "Checking for updates...");
    
    try {
        // Check if update is available via parameters
        if (!params->get_bool("OpenBLTUpdateAvailable")) {
            return false;
        }
        
        // Get update information
        current_update.device_type = params->get("OpenBLTDeviceType");
        current_update.update_version = params->get("OpenBLTFirmwareVersion");
        current_update.current_version = "unknown"; // Would get from device
        current_update.download_url = params->get("OpenBLTFirmwareURL");
        current_update.checksum = params->get("OpenBLTFirmwareChecksum");
        current_update.file_size = std::stoul(params->get("OpenBLTFirmwareSize", "0"));
        current_update.release_notes = params->get("OpenBLTReleaseNotes", "");
        current_update.is_critical = params->get_bool("OpenBLTCriticalUpdate");
        
        // Validate update is needed
        if (current_update.current_version == current_update.update_version) {
            LOGW("Firmware already up to date: %s", current_update.current_version.c_str());
            params->put("OpenBLTUpdateAvailable", "0");
            return false;
        }
        
        LOGW("Update available: %s -> %s", 
             current_update.current_version.c_str(), 
             current_update.update_version.c_str());
        
        service_state = ServiceState::IDLE;
        return true;
        
    } catch (const std::exception& e) {
        handle_error(std::string("Update check failed: ") + e.what());
        return false;
    }
}

bool OpenBLTService::start_update(const std::string& device_type) {
    if (update_in_progress) {
        LOGW("Update already in progress");
        return false;
    }
    
    if (!is_offroad_mode() && update_config.require_offroad) {
        handle_error("Updates only allowed in off-road mode");
        return false;
    }
    
    if (!validate_update_conditions()) {
        handle_error("Update conditions not met");
        return false;
    }
    
    update_in_progress = true;
    service_state = ServiceState::CONNECTING;
    
    // Start update in separate thread
    update_thread = std::thread([this, device_type]() {
        perform_update(device_type);
    });
    
    return true;
}

bool OpenBLTService::cancel_update() {
    if (!update_in_progress) {
        return false;
    }
    
    LOGW("Cancelling update...");
    
    // Signal cancellation
    should_exit = true;
    
    // Wait for update thread to finish
    if (update_thread.joinable()) {
        update_thread.join();
    }
    
    update_in_progress = false;
    should_exit = false;
    
    // Cleanup
    if (current_device && current_device->is_connected()) {
        current_device->disconnect();
    }
    
    service_state = ServiceState::IDLE;
    report_progress(0, "Update cancelled", "");
    
    return true;
}

bool OpenBLTService::validate_firmware(const std::string& firmware_file) {
    LOGW("Validating firmware file: %s", firmware_file.c_str());
    
    // Use simple SREC validation
    return updater->validateSREC(firmware_file);
}

bool OpenBLTService::checkDeviceConnection() {
    LOGW("Checking device connection");
    
    // Simple device detection using system commands
    std::string output;
    
    // Check for USB device (TC275 vendor ID)
    std::string cmd = "lsusb | grep -i 15a2 > /dev/null 2>&1";
    FILE* pipe = popen(cmd.c_str(), "r");
    if (pipe) {
        int result = pclose(pipe);
        if (result == 0) {
            LOGW("TC275 USB device detected");
            return true;
        }
    }
    
    // Check serial device as fallback
    cmd = "ls /dev/ttyUSB* > /dev/null 2>&1";
    pipe = popen(cmd.c_str(), "r");
    if (pipe) {
        int result = pclose(pipe);
        if (result == 0) {
            LOGW("Serial device detected");
            return true;
        }
    }
    
    return false;
}

OpenBLTService::DeviceInfo OpenBLTService::getDeviceInfo() {
    DeviceInfo info;
    info.is_bootloader_mode = false;
    info.is_ready_for_update = false;
    
    // Simple device info - in real implementation would query device
    info.device_name = "TC275-OpenBLT";
    info.bootloader_version = "Unknown";
    info.firmware_version = "Unknown";
    
    if (checkDeviceConnection()) {
        info.is_ready_for_update = true;
    }
    
    return info;
}

bool OpenBLTService::is_offroad_mode() {
    // Check if device is started (on-road)
    if (auto device_state = (*sm)["deviceState"].getDeviceState(); device_state.getStarted()) {
        return false;
    }
    
    // Check if car is moving
    if (auto car_state = (*sm)["carState"].getCarState(); car_state.getVehicleSpeed() > 0.1) {
        return false;
    }
    
    // Parameter-based override
    return params->get_bool("IsOffroad");
}

bool OpenBLTService::validate_update_conditions() {
    // Check if we're in an error state
    if (service_state == ServiceState::ERROR) {
        return false;
    }
    
    // Check if we're in update mode
    if (params->get_bool("DisableOnRoadDuringUpdate")) {
        return false;
    }
    
    return true;
}

bool OpenBLTService::is_vehicle_safe_for_update() {
    // STRICT off-road requirement
    if (!params->get_bool("IsOffroad")) {
        return false;
    }
    
    // Check that no critical systems are in use
    if (params->get_bool("DisableOnRoadDuringUpdate")) {
        return false;  // Already in update mode
    }
    
    return true;
}

void OpenBLTService::discover_devices() {
    // Simple device discovery - check for OpenBLT devices
    if (checkDeviceConnection()) {
        // For now, assume TC275 is the primary device
        if (device_cache.find("TC275") == device_cache.end()) {
            device_cache["TC275"] = std::make_unique<SimpleOpenBLTUpdater>();
        }
    }
}

void OpenBLTService::report_progress(int percentage, const std::string& status, 
                                    const std::string& details) {
    current_progress = percentage;
    current_status = status;
    current_details = details;
    
    if (progress_callback) {
        progress_callback(percentage, status);
    }
    
    LOGW("Update progress: %d%% - %s", percentage, status.c_str());
}

void OpenBLTService::publish_device_status() {
    auto devices = get_connected_devices();
    
    MessageBuilder msg;
    auto openblt_devices = msg.initEvent().initOpenbltDevices();
    
    auto device_list = openblt_devices.initDevices(devices.size());
    for (size_t i = 0; i < devices.size(); i++) {
        device_list.set(i, devices[i]);
    }
    
    pm->send("openbltDevices", msg);
}

void OpenBLTService::publish_update_status() {
    MessageBuilder msg;
    auto openblt_status = msg.initEvent().initOpenbltStatus();
    
    openblt_status.setState(static_cast<cereal::OpenbltState::State>(service_state));
    openblt_status.setUpdateInProgress(update_in_progress);
    openblt_status.setProgress(current_progress);
    openblt_status.setStatus(current_status);
    
    if (!last_error.empty()) {
        openblt_status.setError(last_error);
    }
    
    if (!current_update.device_type.empty()) {
        openblt_status.setDeviceType(current_update.device_type);
        openblt_status.setCurrentVersion(current_update.current_version);
        openblt_status.setUpdateVersion(current_update.update_version);
    }
    
    pm->send("openbltStatus", msg);
}

void OpenBLTService::handle_error(const std::string& error, bool attempt_recovery) {
    LOGW("OpenBLT service error: %s", error.c_str());
    
    last_error = error;
    service_state = ServiceState::ERROR;
    update_in_progress = false;
    
    report_error_to_ui(error);
    
    if (attempt_recovery) {
        recover_from_error();
    }
}

void OpenBLTService::report_error_to_ui(const std::string& error) {
    if (progress_callback) {
        progress_callback(-1, "Error", error);
    }
}

bool OpenBLTService::recover_from_error() {
    // Clear any error status
    last_error.clear();
    service_state = ServiceState::IDLE;
    
    return true;
}

std::string OpenBLTService::service_state_to_string(ServiceState state) {
    switch (state) {
        case ServiceState::IDLE: return "idle";
        case ServiceState::CONNECTING: return "connecting";
        case ServiceState::CHECKING_UPDATES: return "checking";
        case ServiceState::DOWNLOADING: return "downloading";
        case ServiceState::VALIDATING: return "validating";
        case ServiceState::PROGRAMMING: return "programming";
        case ServiceState::VERIFYING: return "verifying";
        case ServiceState::COMPLETED: return "completed";
        case ServiceState::ERROR: return "error";
        case ServiceState::ROLLING_BACK: return "rolling_back";
        default: return "unknown";
    }
}

std::string OpenBLTService::format_device_info(const DeviceInfo& info) {
    std::stringstream ss;
    ss << info.device_name << " v" << info.firmware_version;
    ss << " (Bootloader v" << info.bootloader_version << ")";
    return ss.str();
}

// Factory implementation
std::unique_ptr<OpenBLTService> OpenBLTServiceFactory::create_service() {
    return std::make_unique<OpenBLTService>();
}

std::unique_ptr<OpenBLTService> OpenBLTServiceFactory::create_service_with_config(const UpdateConfig& config) {
    auto service = std::make_unique<OpenBLTService>();
    service->set_update_config(config);
    return service;
}

UpdateConfig OpenBLTServiceFactory::get_production_config() {
    UpdateConfig config;
    config.mode = UpdateMode::AUTOMATIC;
    config.require_offroad = true;
    config.validate_signatures = true;
    config.allow_rollback = true;
    config.timeout_seconds = 300;
    config.retry_count = 3;
    config.supported_devices = {"RK3588", "STM32", "TC275"};
    return config;
}

UpdateConfig OpenBLTServiceFactory::get_development_config() {
    UpdateConfig config;
    config.mode = UpdateMode::MANUAL;
    config.require_offroad = false;
    config.validate_signatures = false;
    config.allow_rollback = true;
    config.timeout_seconds = 180;
    config.retry_count = 1;
    config.supported_devices = {"RK3588", "STM32", "TC275"};
    return config;
}

UpdateConfig OpenBLTServiceFactory::get_testing_config() {
    UpdateConfig config;
    config.mode = UpdateMode::MANUAL;
    config.require_offroad = false;
    config.validate_signatures = false;
    config.allow_rollback = false;
    config.timeout_seconds = 60;
    config.retry_count = 1;
    config.supported_devices = {"RK3588"};
    return config;
}

} // namespace openblt