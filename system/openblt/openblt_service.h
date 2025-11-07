#pragma once

#include <string>
#include <memory>
#include <functional>

#include "cereal/messaging/messaging.h"
#include "common/params.h"
#include "system/openblt/simple_openblt_tools.h"

namespace openblt {

/**
 * Simple OpenBLT Service
 * 
 * This provides a simplified interface for OpenBLT firmware updates
 * using proven OpenBLT tools rather than complex protocol implementation.
 */

enum class ServiceState {
    IDLE,
    CONNECTING,
    CHECKING_UPDATES,
    DOWNLOADING,
    VALIDATING,
    PROGRAMMING,
    VERIFYING,
    COMPLETED,
    ERROR,
    ROLLING_BACK
};

enum class UpdateMode {
    MANUAL,
    AUTOMATIC,
    SCHEDULED
};

struct UpdateConfig {
    UpdateMode mode = UpdateMode::AUTOMATIC;
    bool require_offroad = true;
    bool validate_signatures = true;
    bool allow_rollback = true;
    int timeout_seconds = 300;
    int retry_count = 3;
    std::vector<std::string> supported_devices;
};

struct UpdateInfo {
    std::string device_type;
    std::string current_version;
    std::string update_version;
    std::string download_url;
    std::string checksum;
    size_t file_size;
    std::string release_notes;
    bool is_critical;
};

// Progress callback for UI integration
using ProgressCallback = std::function<void(int percentage, const std::string& operation)>;

class OpenBLTService {
public:
    OpenBLTService();
    ~OpenBLTService();
    
    // Main service interface
    void run();
    void shutdown();
    
    // Configuration
    void set_update_config(const UpdateConfig& config) { update_config = config; }
    UpdateConfig get_update_config() const { return update_config; }
    
    // Simple update operations
    bool check_for_updates();
    bool start_update(const std::string& device_type = "");
    bool cancel_update();
    bool rollback_firmware(const std::string& device_type = "");
    
    // Device management
    std::vector<std::string> get_connected_devices();
    std::string get_device_info(const std::string& device_type);
    bool is_device_connected(const std::string& device_type);
    
    // Status and monitoring
    ServiceState get_service_state() const { return service_state; }
    UpdateInfo get_update_info() const { return current_update; }
    std::string get_last_error() const { return last_error; }
    bool is_update_in_progress() const { return update_in_progress; }
    
    // Progress reporting (for UI integration)
    void set_progress_callback(ProgressCallback callback) { progress_callback = callback; }

private:
    // Core components
    std::unique_ptr<Params> params;
    std::unique_ptr<SubMaster> sm;
    std::unique_ptr<PubMaster> pm;
    std::unique_ptr<SimpleOpenBLTUpdater> updater;
    
    // Configuration and state
    UpdateConfig update_config;
    std::atomic<ServiceState> service_state{ServiceState::IDLE};
    std::atomic<bool> should_exit{false};
    std::atomic<bool> update_in_progress{false};
    UpdateInfo current_update;
    std::string last_error;
    
    // Progress reporting
    ProgressCallback progress_callback;
    int current_progress;
    std::string current_status;
    std::string current_details;
    
    // Worker threads
    std::thread main_thread;
    std::thread update_thread;
    
    // Device management
    std::map<std::string, std::unique_ptr<SimpleOpenBLTUpdater>> device_cache;
    std::string preferred_device;
    
    // Safety and validation
    bool is_offroad_mode();
    bool validate_safety_state();
    bool validate_update_conditions();
    bool is_vehicle_safe_for_update();
    
    // Update process steps
    bool connect_to_device(const std::string& device_type);
    bool download_firmware();
    bool validate_firmware();
    bool program_device();
    bool verify_update();
    bool create_backup();
    bool restore_backup();
    
    // Device discovery
    void discover_devices();
    std::unique_ptr<SimpleOpenBLTUpdater> create_device_for_type(const std::string& device_type);
    
    // Firmware management
    std::string get_firmware_download_path();
    std::string get_backup_file_path(const std::string& version);
    bool cleanup_firmware_files();
    
    // Error handling
    void handle_error(const std::string& error, bool attempt_recovery = true);
    void report_error_to_ui(const std::string& error);
    bool recover_from_error();
    
    // Progress reporting
    void report_progress(int percentage, const std::string& status, 
                        const std::string& details = "");
    void report_status_to_ui();
    std::string service_state_to_string(ServiceState state);
    std::string format_device_info(const DeviceInfo& info);
};

// Factory for creating service instances
class OpenBLTServiceFactory {
public:
    static std::unique_ptr<OpenBLTService> create_service();
    static std::unique_ptr<OpenBLTService> create_service_with_config(const UpdateConfig& config);
    
    // Predefined configurations for different scenarios
    static UpdateConfig get_production_config();
    static UpdateConfig get_development_config();
    static UpdateConfig get_testing_config();
};

} // namespace openblt