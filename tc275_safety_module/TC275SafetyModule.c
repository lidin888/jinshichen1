/**
 * @file TC275SafetyModule.c
 * @brief TC275 Safety Module Integration - Main Implementation
 * @author Enhanced OpenPilot Safety Team
 * @date 2024
 * 
 * Main implementation of the TC275 Safety Module Integration providing
 * external ASIL-D safety module integration following ISO 26262 standards.
 */

#include "TC275SafetyModule.h"
#include "IfxStm.h"
#include <string.h>
#include <stdio.h>

/* ===========================================================================
 * LOCAL VARIABLES
 * ===========================================================================*/

static TC275SafetyModuleState g_safetyModule = {0};
static TC275SafetyModuleConfig g_safetyConfig = TC275_SAFETY_MODULE_DEFAULT_CONFIG;
static SafetyDecisionOutput g_lastDecision = {0};
static void (*g_realTimeCallback)(const SafetyAlert*) = NULL;

/* ===========================================================================
 * LOCAL FUNCTION PROTOTYPES
 * ===========================================================================*/

static void TC275SafetyModule_UpdateInternalState(void);
static boolean TC275SafetyModule_ValidateConfiguration(const TC275SafetyModuleConfig* config);
static void TC275SafetyModule_HandleEmergencyState(void);
static void TC275SafetyModule_UpdateStatistics(const SafetyDecisionOutput* decision);
static boolean TC275SafetyModule_CheckSystemHealth(void);
static void TC275SafetyModule_ProcessRealTimeAlertInternal(const SafetyAlert* alert);

/* ===========================================================================
 * INITIALIZATION AND CONFIGURATION
 * ===========================================================================*/

void TC275SafetyModule_Init(const TC275SafetyModuleConfig* config)
{
    /* Initialize module state */
    memset(&g_safetyModule, 0, sizeof(TC275SafetyModuleState));
    memset(&g_lastDecision, 0, sizeof(SafetyDecisionOutput));
    
    /* Validate and set configuration */
    if (config != NULL && TC275SafetyModule_ValidateConfiguration(config)) {
        memcpy(&g_safetyConfig, config, sizeof(TC275SafetyModuleConfig));
    } else {
        /* Use default configuration */
        g_safetyConfig = TC275_SAFETY_MODULE_DEFAULT_CONFIG;
    }
    
    /* Initialize safety communication */
    SafetyComm_Init();
    
    /* Initialize external safety module */
    if (g_safetyConfig.enable_external_module) {
        ExtSafetyModule_Init(g_safetyConfig.module_type);
    }
    
    /* Initialize safety monitor */
    if (g_safetyConfig.enable_safety_monitor) {
        SafetyMonitor_Init();
        SafetyMonitor_SetConfig((const SafetyMonitorConfig*)&g_safetyConfig);
    }
    
    /* Initialize state */
    g_safetyModule.initialized = TRUE;
    g_safetyModule.current_safety_level = g_safetyConfig.target_safety_level;
    g_safetyModule.controls_allowed = FALSE;
    g_safetyModule.start_time_ms = IfxStm_get(&MODULE_STM0) / 100000;
    g_safetyModule.last_update_ms = g_safetyModule.start_time_ms;
    
    /* Initialize statistics */
    g_safetyModule.total_decisions = 0;
    g_safetyModule.redundant_decisions = 0;
    g_safetyModule.agreement_count = 0;
    g_safetyModule.disagreement_count = 0;
    g_safetyModule.emergency_stops = 0;
    g_safetyModule.recovery_count = 0;
}

void TC275SafetyModule_Deinit(void)
{
    /* Stop monitoring */
    TC275SafetyModule_StopMonitoring();
    
    /* Deinitialize subsystems */
    if (g_safetyConfig.enable_safety_monitor) {
        SafetyMonitor_Deinit();
    }
    
    if (g_safetyConfig.enable_external_module) {
        ExtSafetyModule_Deinit();
    }
    
    SafetyComm_Deinit();
    
    /* Clear state */
    memset(&g_safetyModule, 0, sizeof(TC275SafetyModuleState));
    memset(&g_lastDecision, 0, sizeof(SafetyDecisionOutput));
    
    /* Clear callback */
    g_realTimeCallback = NULL;
}

boolean TC275SafetyModule_IsInitialized(void)
{
    return g_safetyModule.initialized;
}

void TC275SafetyModule_SetConfig(const TC275SafetyModuleConfig* config)
{
    if (config != NULL && TC275SafetyModule_ValidateConfiguration(config)) {
        memcpy(&g_safetyConfig, config, sizeof(TC275SafetyModuleConfig));
        
        /* Apply new configuration to subsystems */
        if (g_safetyConfig.enable_safety_monitor) {
            SafetyMonitor_SetConfig((const SafetyMonitorConfig*)&g_safetyConfig);
        }
        
        if (g_safetyConfig.enable_external_module) {
            ExtSafetyModule_SetModuleType(g_safetyConfig.module_type);
        }
    }
}

void TC275SafetyModule_GetConfig(TC275SafetyModuleConfig* config)
{
    if (config != NULL) {
        memcpy(config, &g_safetyConfig, sizeof(TC275SafetyModuleConfig));
    }
}

static boolean TC275SafetyModule_ValidateConfiguration(const TC275SafetyModuleConfig* config)
{
    if (config == NULL) {
        return FALSE;
    }
    
    /* Validate module type */
    if (config->module_type > EXT_SAFETY_MODULE_ASILD) {
        return FALSE;
    }
    
    /* Validate timeouts */
    if (config->comm_timeout_ms < 100 || config->comm_timeout_ms > 5000) {
        return FALSE;
    }
    
    if (config->heartbeat_interval_ms < 50 || config->heartbeat_interval_ms > 1000) {
        return FALSE;
    }
    
    /* Validate safety level */
    if (config->target_safety_level > SAFETY_LEVEL_ASIL_D) {
        return FALSE;
    }
    
    /* Validate disagreement threshold */
    if (config->max_disagreements == 0 || config->max_disagreements > 10) {
        return FALSE;
    }
    
    return TRUE;
}

/* ===========================================================================
 * MODULE CONTROL
 * ===========================================================================*/

boolean TC275SafetyModule_Start(void)
{
    if (!g_safetyModule.initialized) {
        return FALSE;
    }
    
    /* Start external module if enabled */
    if (g_safetyConfig.enable_external_module) {
        if (!TC275SafetyModule_ConnectExternalModule()) {
            /* External module connection failed, but continue with internal safety */
            g_safetyModule.external_connected = FALSE;
        }
    }
    
    /* Start safety monitor if enabled */
    if (g_safetyConfig.enable_safety_monitor) {
        SafetyMonitor_Start();
        if (g_safetyConfig.enable_real_time_monitoring) {
            SafetyMonitor_StartRealTimeMonitoring();
        }
    }
    
    /* Update operational status */
    g_safetyModule.operational = TRUE;
    g_safetyModule.last_update_ms = IfxStm_get(&MODULE_STM0) / 100000;
    
    return TRUE;
}

void TC275SafetyModule_Stop(void)
{
    if (!g_safetyModule.initialized) {
        return;
    }
    
    /* Stop monitoring */
    TC275SafetyModule_StopMonitoring();
    
    /* Disconnect external module */
    if (g_safetyModule.external_connected) {
        TC275SafetyModule_DisconnectExternalModule();
    }
    
    /* Update operational status */
    g_safetyModule.operational = FALSE;
    g_safetyModule.controls_allowed = FALSE;
}

boolean TC275SafetyModule_IsOperational(void)
{
    return (g_safetyModule.initialized && g_safetyModule.operational);
}

void TC275SafetyModule_Reset(void)
{
    if (!g_safetyModule.initialized) {
        return;
    }
    
    /* Reset subsystems */
    if (g_safetyConfig.enable_safety_monitor) {
        SafetyMonitor_Reset();
    }
    
    if (g_safetyConfig.enable_external_module) {
        ExtSafetyModule_ClearFaults();
        ExtSafetyModule_ResetStatistics();
    }
    
    SafetyComm_ClearErrors();
    
    /* Reset module state */
    g_safetyModule.controls_allowed = FALSE;
    g_safetyModule.emergency_active = FALSE;
    g_safetyModule.safety_faults = 0;
    g_safetyModule.safety_warnings = 0;
    
    /* Reset statistics */
    g_safetyModule.total_decisions = 0;
    g_safetyModule.redundant_decisions = 0;
    g_safetyModule.agreement_count = 0;
    g_safetyModule.disagreement_count = 0;
    g_safetyModule.emergency_stops = 0;
    g_safetyModule.recovery_count = 0;
    
    /* Reset decision */
    memset(&g_lastDecision, 0, sizeof(SafetyDecisionOutput));
}

/* ===========================================================================
 * SAFETY DECISION MAKING
 * ===========================================================================*/

SafetyDecisionOutput* TC275SafetyModule_MakeSafetyDecision(const SafetyDecisionInput* input)
{
    if (input == NULL || !g_safetyModule.initialized) {
        return NULL;
    }
    
    /* Check if emergency is active */
    if (g_safetyModule.emergency_active) {
        /* Return emergency decision */
        memset(&g_lastDecision, 0, sizeof(SafetyDecisionOutput));
        g_lastDecision.final_controls_allowed = FALSE;
        g_lastDecision.final_brake_pressed = TRUE;
        g_lastDecision.decision_source = DECISION_SOURCE_INTERNAL;
        g_lastDecision.decision_confidence = 100;
        strcpy(g_lastDecision.description, "Emergency stop active");
        
        return &g_lastDecision;
    }
    
    /* Make decision using external module if available */
    SafetyDecisionOutput* decision = NULL;
    
    if (g_safetyConfig.enable_external_module && g_safetyModule.external_connected) {
        decision = ExtSafetyModule_MakeDecision(input);
    } else {
        /* Use internal decision only */
        memset(&g_lastDecision, 0, sizeof(SafetyDecisionOutput));
        g_lastDecision.final_controls_allowed = input->internal_controls_allowed;
        g_lastDecision.final_brake_pressed = input->internal_brake_pressed;
        g_lastDecision.final_gas_pressed = input->internal_gas_pressed;
        g_lastDecision.final_vehicle_moving = input->internal_vehicle_moving;
        g_lastDecision.final_steering_override = input->internal_steering_override;
        g_lastDecision.final_vehicle_speed_kph = input->internal_vehicle_speed_kph;
        g_lastDecision.final_steering_angle_deg = input->internal_steering_angle_deg;
        g_lastDecision.final_driver_torque_nm = input->internal_driver_torque_nm;
        g_lastDecision.decision_source = DECISION_SOURCE_INTERNAL;
        g_lastDecision.internal_external_agreement = TRUE;
        g_lastDecision.decision_confidence = 80;
        
        decision = &g_lastDecision;
    }
    
    /* Validate decision */
    if (decision != NULL && !TC275SafetyModule_ValidateSafetyDecision(decision)) {
        /* Invalid decision - use safe defaults */
        memset(&g_lastDecision, 0, sizeof(SafetyDecisionOutput));
        g_lastDecision.final_controls_allowed = FALSE;
        g_lastDecision.final_brake_pressed = TRUE;
        g_lastDecision.decision_source = DECISION_SOURCE_INTERNAL;
        g_lastDecision.decision_confidence = 0;
        strcpy(g_lastDecision.description, "Invalid decision - safe defaults applied");
        
        decision = &g_lastDecision;
    }
    
    /* Update module state */
    if (decision != NULL) {
        g_safetyModule.controls_allowed = decision->final_controls_allowed;
        g_safetyModule.total_decisions++;
        
        if (decision->decision_source == DECISION_SOURCE_REDUNDANT) {
            g_safetyModule.redundant_decisions++;
        }
        
        if (decision->internal_external_agreement) {
            g_safetyModule.agreement_count++;
        } else {
            g_safetyModule.disagreement_count++;
        }
        
        /* Update statistics */
        TC275SafetyModule_UpdateStatistics(decision);
    }
    
    /* Update timestamp */
    g_safetyModule.last_update_ms = IfxStm_get(&MODULE_STM0) / 100000;
    g_safetyModule.uptime_ms = g_safetyModule.last_update_ms - g_safetyModule.start_time_ms;
    
    return decision;
}

boolean TC275SafetyModule_ValidateSafetyDecision(const SafetyDecisionOutput* decision)
{
    if (decision == NULL) {
        return FALSE;
    }
    
    /* Basic validation */
    if (decision->decision_confidence < 50) {
        return FALSE;
    }
    
    /* Check for reasonable values */
    if (decision->final_vehicle_speed_kph < 0 || decision->final_vehicle_speed_kph > 300) {
        return FALSE;
    }
    
    if (fabs(decision->final_steering_angle_deg) > 720) { /* ±720 degrees */
        return FALSE;
    }
    
    if (fabs(decision->final_driver_torque_nm) > 10) { /* ±10 Nm */
        return FALSE;
    }
    
    return TRUE;
}

uint8 TC275SafetyModule_GetDecisionConfidence(const SafetyDecisionOutput* decision)
{
    if (decision == NULL) {
        return 0;
    }
    
    return decision->decision_confidence;
}

static void TC275SafetyModule_UpdateStatistics(const SafetyDecisionOutput* decision)
{
    if (decision == NULL) {
        return;
    }
    
    /* Update safety monitor with decision statistics */
    if (g_safetyConfig.enable_safety_monitor) {
        /* This would update safety monitor statistics */
    }
}

/* ===========================================================================
 * SAFETY STATE MANAGEMENT
 * ===========================================================================*/

void TC275SafetyModule_UpdateSafetyState(const SAFETY_VehicleState_t* vehicle_state)
{
    if (vehicle_state == NULL || !g_safetyModule.initialized) {
        return;
    }
    
    /* Update external module state */
    if (g_safetyConfig.enable_external_module && g_safetyModule.external_connected) {
        ExtSafetyModule_UpdateInternalState(vehicle_state);
    }
    
    /* Update safety monitor */
    if (g_safetyConfig.enable_safety_monitor) {
        SafetyMonitor_UpdateAll();
    }
    
    /* Update internal state */
    TC275SafetyModule_UpdateInternalState();
}

void TC275SafetyModule_GetSafetyState(TC275SafetyModuleState* state)
{
    if (state != NULL && g_safetyModule.initialized) {
        memcpy(state, &g_safetyModule, sizeof(TC275SafetyModuleState));
    }
}

boolean TC275SafetyModule_IsSafetySystemOperational(void)
{
    if (!g_safetyModule.initialized) {
        return FALSE;
    }
    
    /* Check if all safety systems are operational */
    boolean comm_ok = (SafetyComm_GetLastError() == SAFETY_COMM_OK);
    boolean external_ok = (!g_safetyConfig.enable_external_module) || ExtSafetyModule_IsOperational();
    boolean monitor_ok = (!g_safetyConfig.enable_safety_monitor) || SafetyMonitor_IsRunning();
    
    return (comm_ok && external_ok && monitor_ok && !g_safetyModule.emergency_active);
}

uint8 TC275SafetyModule_GetCurrentSafetyLevel(void)
{
    return g_safetyModule.current_safety_level;
}

static void TC275SafetyModule_UpdateInternalState(void)
{
    /* Update system health status */
    g_safetyModule.operational = TC275SafetyModule_CheckSystemHealth();
    
    /* Update uptime */
    uint32 current_time = IfxStm_get(&MODULE_STM0) / 100000;
    g_safetyModule.uptime_ms = current_time - g_safetyModule.start_time_ms;
    g_safetyModule.last_update_ms = current_time;
}

static boolean TC275SafetyModule_CheckSystemHealth(void)
{
    /* Check overall system health */
    
    /* Check communication health */
    if (SafetyComm_GetLastError() != SAFETY_COMM_OK) {
        return FALSE;
    }
    
    /* Check external module health */
    if (g_safetyConfig.enable_external_module && g_safetyModule.external_connected) {
        if (!ExtSafetyModule_IsOperational()) {
            return FALSE;
        }
    }
    
    /* Check safety monitor health */
    if (g_safetyConfig.enable_safety_monitor) {
        if (!SafetyMonitor_IsRunning()) {
            return FALSE;
        }
    }
    
    return TRUE;
}

/* ===========================================================================
 * EMERGENCY FUNCTIONS
 * ===========================================================================*/

void TC275SafetyModule_TriggerEmergencyStop(uint8 reason)
{
    if (!g_safetyModule.initialized) {
        return;
    }
    
    /* Set emergency state */
    g_safetyModule.emergency_active = TRUE;
    g_safetyModule.emergency_stops++;
    g_safetyModule.controls_allowed = FALSE;
    
    /* Trigger emergency in external module */
    if (g_safetyConfig.enable_external_module && g_safetyModule.external_connected) {
        ExtSafetyModule_TriggerEmergencyStop(reason);
    }
    
    /* Trigger emergency in safety monitor */
    if (g_safetyConfig.enable_safety_monitor) {
        SafetyMonitor_TriggerEmergency(0); /* System emergency */
    }
    
    /* Disable all safety controls immediately */
    Safety_SetControlsAllowed(FALSE);
}

boolean TC275SafetyModule_IsEmergencyStopActive(void)
{
    return g_safetyModule.emergency_active;
}

void TC275SafetyModule_ResetEmergencyStop(void)
{
    if (!g_safetyModule.initialized) {
        return;
    }
    
    /* Reset emergency state */
    g_safetyModule.emergency_active = FALSE;
    g_safetyModule.recovery_count++;
    
    /* Reset external module emergency */
    if (g_safetyConfig.enable_external_module && g_safetyModule.external_connected) {
        ExtSafetyModule_ResetEmergencyStop();
    }
    
    /* Reset safety monitor emergency */
    if (g_safetyConfig.enable_safety_monitor) {
        SafetyMonitor_ResetEmergency();
    }
}

/* ===========================================================================
 * COMMUNICATION FUNCTIONS
 * ===========================================================================*/

boolean TC275SafetyModule_ConnectExternalModule(void)
{
    if (!g_safetyModule.initialized || !g_safetyConfig.enable_external_module) {
        return FALSE;
    }
    
    /* Attempt to connect external module */
    boolean connected = ExtSafetyModule_Connect();
    g_safetyModule.external_connected = connected;
    
    return connected;
}

boolean TC275SafetyModule_DisconnectExternalModule(void)
{
    if (!g_safetyModule.initialized) {
        return FALSE;
    }
    
    /* Disconnect external module */
    boolean disconnected = ExtSafetyModule_Disconnect();
    g_safetyModule.external_connected = FALSE;
    
    return disconnected;
}

boolean TC275SafetyModule_IsExternalModuleConnected(void)
{
    return g_safetyModule.external_connected;
}

SafetyCommStatus TC275SafetyModule_GetCommunicationStatus(void)
{
    return SafetyComm_GetLastError();
}

/* ===========================================================================
 * MONITORING FUNCTIONS
 * ===========================================================================*/

void TC275SafetyModule_StartMonitoring(void)
{
    if (!g_safetyModule.initialized || !g_safetyConfig.enable_safety_monitor) {
        return;
    }
    
    /* Start safety monitor */
    SafetyMonitor_Start();
    
    if (g_safetyConfig.enable_real_time_monitoring) {
        SafetyMonitor_StartRealTimeMonitoring();
    }
}

void TC275SafetyModule_StopMonitoring(void)
{
    if (!g_safetyModule.initialized || !g_safetyConfig.enable_safety_monitor) {
        return;
    }
    
    /* Stop safety monitor */
    SafetyMonitor_StopRealTimeMonitoring();
    SafetyMonitor_Stop();
}

boolean TC275SafetyModule_IsMonitoringActive(void)
{
    return (g_safetyConfig.enable_safety_monitor && SafetyMonitor_IsRunning());
}

void TC275SafetyModule_UpdateMonitoring(void)
{
    if (!g_safetyModule.initialized || !g_safetyConfig.enable_safety_monitor) {
        return;
    }
    
    /* Update safety monitor */
    SafetyMonitor_UpdateAll();
}

/* ===========================================================================
 * STATISTICS AND REPORTING
 * ===========================================================================*/

void TC275SafetyModule_GetStatistics(uint32* total_decisions, uint32* agreements, uint32* disagreements, uint32* emergencies)
{
    if (total_decisions != NULL) {
        *total_decisions = g_safetyModule.total_decisions;
    }
    
    if (agreements != NULL) {
        *agreements = g_safetyModule.agreement_count;
    }
    
    if (disagreements != NULL) {
        *disagreements = g_safetyModule.disagreement_count;
    }
    
    if (emergencies != NULL) {
        *emergencies = g_safetyModule.emergency_stops;
    }
}

void TC275SafetyModule_GetFaultCounters(uint32* safety_faults, uint32* comm_faults, uint32* monitor_faults)
{
    if (safety_faults != NULL) {
        *safety_faults = g_safetyModule.safety_faults;
    }
    
    if (comm_faults != NULL) {
        SafetyCommStatus status = SafetyComm_GetLastError();
        *comm_faults = (status != SAFETY_COMM_OK) ? 1 : 0;
    }
    
    if (monitor_faults != NULL) {
        /* Get fault counters from safety monitor */
        uint32 comm_faults, sensor_faults, decision_faults, external_faults, timing_faults, memory_faults, performance_faults;
        SafetyMonitor_GetFaultCounters(&comm_faults, &sensor_faults, &decision_faults, 
                                     &external_faults, &timing_faults, &memory_faults, &performance_faults);
        *monitor_faults = comm_faults + sensor_faults + decision_faults + external_faults + 
                         timing_faults + memory_faults + performance_faults;
    }
}

void TC275SafetyModule_GetPerformanceMetrics(uint32* avg_decision_time, uint32* max_decision_time, uint32* confidence)
{
    if (avg_decision_time != NULL) {
        /* Calculate average decision time */
        /* This would implement timing measurement */
        *avg_decision_time = 10; /* Placeholder: 10ms average */
    }
    
    if (max_decision_time != NULL) {
        /* Get maximum decision time */
        /* This would implement timing measurement */
        *max_decision_time = 25; /* Placeholder: 25ms maximum */
    }
    
    if (confidence != NULL) {
        /* Calculate average confidence */
        if (g_safetyModule.total_decisions > 0) {
            /* This would implement confidence calculation */
            *confidence = 85; /* Placeholder: 85% average confidence */
        } else {
            *confidence = 0;
        }
    }
}

void TC275SafetyModule_ResetStatistics(void)
{
    if (!g_safetyModule.initialized) {
        return;
    }
    
    /* Reset module statistics */
    g_safetyModule.total_decisions = 0;
    g_safetyModule.redundant_decisions = 0;
    g_safetyModule.agreement_count = 0;
    g_safetyModule.disagreement_count = 0;
    g_safetyModule.emergency_stops = 0;
    g_safetyModule.recovery_count = 0;
    
    /* Reset subsystem statistics */
    if (g_safetyConfig.enable_safety_monitor) {
        SafetyMonitor_ResetStatistics();
    }
    
    if (g_safetyConfig.enable_external_module) {
        ExtSafetyModule_ResetStatistics();
    }
}

/* ===========================================================================
 * ISO 26262 COMPLIANCE
 * ===========================================================================*/

boolean TC275SafetyModule_ValidateASILCompliance(void)
{
    if (!g_safetyModule.initialized) {
        return FALSE;
    }
    
    /* Validate ASIL compliance across all subsystems */
    
    /* Check external module compliance */
    if (g_safetyConfig.enable_external_module) {
        if (!ExtSafetyModule_ValidateASILCompliance()) {
            return FALSE;
        }
    }
    
    /* Check safety monitor compliance */
    if (g_safetyConfig.enable_safety_monitor) {
        if (!SafetyMonitor_ValidateCompliance()) {
            return FALSE;
        }
    }
    
    /* Check communication compliance */
    if (SafetyComm_GetLastError() != SAFETY_COMM_OK) {
        return FALSE;
    }
    
    /* Check system health */
    if (!TC275SafetyModule_IsSystemHealthy()) {
        return FALSE;
    }
    
    return TRUE;
}

void TC275SafetyModule_PerformSafetyAudit(void)
{
    if (!g_safetyModule.initialized) {
        return;
    }
    
    /* Perform safety audit on all subsystems */
    
    /* Audit external module */
    if (g_safetyConfig.enable_external_module) {
        ExtSafetyModule_PerformSafetyAnalysis();
    }
    
    /* Audit safety monitor */
    if (g_safetyConfig.enable_safety_monitor) {
        SafetyMonitor_PerformSafetyAudit();
    }
    
    /* Update safety metrics */
    TC275SafetyModule_UpdateSafetyMetrics();
}

uint8 TC275SafetyModule_GetSafetyIntegrityLevel(void)
{
    if (!g_safetyModule.initialized) {
        return SAFETY_LEVEL_QM;
    }
    
    /* Get overall safety integrity level */
    uint8 module_level = g_safetyModule.current_safety_level;
    uint8 monitor_level = SAFETY_LEVEL_ASIL_D;
    uint8 external_level = SAFETY_LEVEL_ASIL_D;
    
    if (g_safetyConfig.enable_safety_monitor) {
        monitor_level = SafetyMonitor_GetSafetyIntegrityLevel();
    }
    
    if (g_safetyConfig.enable_external_module) {
        external_level = ExtSafetyModule_GetASILLevel();
    }
    
    /* Return the lowest (most conservative) level */
    return MIN(MIN(module_level, monitor_level), external_level);
}

void TC275SafetyModule_UpdateSafetyMetrics(void)
{
    if (!g_safetyModule.initialized) {
        return;
    }
    
    /* Update safety metrics across all subsystems */
    
    if (g_safetyConfig.enable_external_module) {
        ExtSafetyModule_UpdateSafetyMetrics();
    }
    
    if (g_safetyConfig.enable_safety_monitor) {
        SafetyMonitor_UpdateSafetyMetrics();
    }
}

void TC275SafetyModule_GenerateComplianceReport(char* buffer, uint16 buffer_size)
{
    if (buffer == NULL || buffer_size == 0) {
        return;
    }
    
    /* Generate comprehensive compliance report */
    uint32 current_time = IfxStm_get(&MODULE_STM0) / 100000;
    uint32 uptime = current_time - g_safetyModule.start_time_ms;
    uint8 safety_level = TC275SafetyModule_GetSafetyIntegrityLevel();
    
    snprintf(buffer, buffer_size,
             "TC275 Safety Module Compliance Report\n"
             "=====================================\n"
             "Version: %s\n"
             "Uptime: %lu ms\n"
             "Safety Level: %s (ASIL-%c)\n"
             "External Module: %s\n"
             "Safety Monitor: %s\n"
             "ASIL Compliance: %s\n"
             "System Health: %s\n"
             "Emergency Active: %s\n"
             "Total Decisions: %lu\n"
             "Redundant Decisions: %lu\n"
             "Agreements: %lu\n"
             "Disagreements: %lu\n"
             "Emergency Stops: %lu\n"
             "Recoveries: %lu\n",
             TC275SafetyModule_GetVersionString(),
             uptime,
             TC275SafetyModule_GetSafetyLevelString(safety_level),
             'A' + (safety_level - 1),
             g_safetyModule.external_connected ? "CONNECTED" : "DISCONNECTED",
             g_safetyConfig.enable_safety_monitor ? "ACTIVE" : "INACTIVE",
             TC275SafetyModule_ValidateASILCompliance() ? "PASSED" : "FAILED",
             TC275SafetyModule_IsSystemHealthy() ? "HEALTHY" : "FAULTY",
             g_safetyModule.emergency_active ? "YES" : "NO",
             g_safetyModule.total_decisions,
             g_safetyModule.redundant_decisions,
             g_safetyModule.agreement_count,
             g_safetyModule.disagreement_count,
             g_safetyModule.emergency_stops,
             g_safetyModule.recovery_count);
}

/* ===========================================================================
 * DIAGNOSTIC FUNCTIONS
 * ===========================================================================*/

void TC275SafetyModule_Diagnostics(void)
{
    if (!g_safetyModule.initialized) {
        return;
    }
    
    /* Perform comprehensive diagnostics */
    
    /* Check communication diagnostics */
    SafetyComm_Diagnostics();
    
    /* Check external module diagnostics */
    if (g_safetyConfig.enable_external_module && g_safetyModule.external_connected) {
        ExtSafetyModule_Diagnostics();
    }
    
    /* Check safety monitor diagnostics */
    if (g_safetyConfig.enable_safety_monitor) {
        /* Safety monitor diagnostics are performed in UpdateAll */
    }
    
    /* Update system health */
    TC275SafetyModule_UpdateInternalState();
}

boolean TC275SafetyModule_IsSystemHealthy(void)
{
    if (!g_safetyModule.initialized) {
        return FALSE;
    }
    
    return TC275SafetyModule_CheckSystemHealth();
}

uint32 TC275SafetyModule_GetSystemStatusFlags(void)
{
    uint32 flags = 0;
    
    if (!g_safetyModule.initialized) {
        flags |= 0x0001; /* Not initialized */
        return flags;
    }
    
    if (!g_safetyModule.operational) {
        flags |= 0x0002; /* Not operational */
    }
    
    if (g_safetyModule.emergency_active) {
        flags |= 0x0004; /* Emergency active */
    }
    
    if (!g_safetyModule.external_connected) {
        flags |= 0x0008; /* External module disconnected */
    }
    
    if (SafetyComm_GetLastError() != SAFETY_COMM_OK) {
        flags |= 0x0010; /* Communication error */
    }
    
    if (!TC275SafetyModule_ValidateASILCompliance()) {
        flags |= 0x0020; /* ASIL compliance failure */
    }
    
    return flags;
}

void TC275SafetyModule_ClearFaults(void)
{
    if (!g_safetyModule.initialized) {
        return;
    }
    
    /* Clear faults in subsystems */
    if (g_safetyConfig.enable_external_module) {
        ExtSafetyModule_ClearFaults();
    }
    
    if (g_safetyConfig.enable_safety_monitor) {
        /* Safety monitor faults are managed internally */
    }
    
    SafetyComm_ClearErrors();
    
    /* Clear module faults */
    g_safetyModule.safety_faults = 0;
    g_safetyModule.safety_warnings = 0;
}

/* ===========================================================================
 * REAL-TIME INTEGRATION
 * ===========================================================================*/

void TC275SafetyModule_SetRealTimeCallback(void (*callback)(const SafetyAlert*))
{
    g_realTimeCallback = callback;
    
    /* Set callback in safety monitor */
    if (g_safetyConfig.enable_safety_monitor) {
        SafetyMonitor_SetRealTimeCallback(callback);
    }
}

void TC275SafetyModule_ProcessRealTimeAlert(const SafetyAlert* alert)
{
    TC275SafetyModule_ProcessRealTimeAlertInternal(alert);
}

static void TC275SafetyModule_ProcessRealTimeAlertInternal(const SafetyAlert* alert)
{
    if (alert == NULL) {
        return;
    }
    
    /* Process real-time alert */
    switch (alert->alert_level) {
        case SAFETY_ALERT_EMERGENCY:
            /* Trigger emergency stop */
            TC275SafetyModule_TriggerEmergencyStop(0x08); /* Real-time alert reason */
            break;
            
        case SAFETY_ALERT_CRITICAL:
            /* Disable controls if necessary */
            if (alert->category == SAFETY_MON_EXTERNAL || alert->category == SAFETY_MON_DECISION) {
                g_safetyModule.controls_allowed = FALSE;
            }
            break;
            
        default:
            break;
    }
    
    /* Call user callback */
    if (g_realTimeCallback != NULL) {
        g_realTimeCallback(alert);
    }
}

void TC275SafetyModule_UpdateRealTimeState(void)
{
    if (!g_safetyModule.initialized) {
        return;
    }
    
    /* Update real-time state */
    /* This would implement real-time state updates */
}

/* ===========================================================================
 * INTEGRATION WITH EXISTING SAFETY SYSTEM
 * ===========================================================================*/

void TC275SafetyModule_IntegrateWithSafetySystem(void)
{
    if (!g_safetyModule.initialized) {
        return;
    }
    
    /* Integrate with existing safety system */
    /* This would implement integration with the existing panda-style safety system */
    
    /* Update legacy safety state */
    TC275SafetyModule_UpdateLegacySafetyState();
}

boolean TC275SafetyModule_ValidateIntegration(void)
{
    if (!g_safetyModule.initialized) {
        return FALSE;
    }
    
    /* Validate integration with existing safety system */
    
    /* Check that controls_allowed state is synchronized */
    boolean legacy_controls = Safety_GetControlsAllowed();
    boolean module_controls = g_safetyModule.controls_allowed;
    
    if (legacy_controls != module_controls) {
        return FALSE;
    }
    
    /* Check that safety state is consistent */
    if (!TC275SafetyModule_IsSafetySystemOperational()) {
        return FALSE;
    }
    
    return TRUE;
}

void TC275SafetyModule_UpdateLegacySafetyState(void)
{
    if (!g_safetyModule.initialized) {
        return;
    }
    
    /* Synchronize with legacy safety system */
    /* Update controls_allowed state */
    Safety_SetControlsAllowed(g_safetyModule.controls_allowed);
    
    /* Update other legacy safety state as needed */
    /* This would implement additional synchronization */
}

/* ===========================================================================
 * UTILITY FUNCTIONS
 * ===========================================================================*/

const char* TC275SafetyModule_GetVersionString(void)
{
    return TC275_SAFETY_MODULE_VERSION_STRING;
}

uint32 TC275SafetyModule_GetVersionNumber(void)
{
    return (TC275_SAFETY_MODULE_VERSION_MAJOR << 16) | 
           (TC275_SAFETY_MODULE_VERSION_MINOR << 8) | 
           TC275_SAFETY_MODULE_VERSION_PATCH;
}

const char* TC275SafetyModule_GetModuleStateString(void)
{
    if (!g_safetyModule.initialized) {
        return "NOT_INITIALIZED";
    }
    
    if (g_safetyModule.emergency_active) {
        return "EMERGENCY";
    }
    
    if (!g_safetyModule.operational) {
        return "NOT_OPERATIONAL";
    }
    
    if (!g_safetyModule.external_connected && g_safetyConfig.enable_external_module) {
        return "DEGRADED";
    }
    
    return "OPERATIONAL";
}

const char* TC275SafetyModule_GetSafetyLevelString(uint8 safety_level)
{
    switch (safety_level) {
        case SAFETY_LEVEL_QM:     return "QM";
        case SAFETY_LEVEL_ASIL_A: return "ASIL_A";
        case SAFETY_LEVEL_ASIL_B: return "ASIL_B";
        case SAFETY_LEVEL_ASIL_C: return "ASIL_C";
        case SAFETY_LEVEL_ASIL_D: return "ASIL_D";
        default:                  return "UNKNOWN";
    }
}

/* ===========================================================================
 * TASK FUNCTIONS (for RTOS integration)
 * ===========================================================================*/

void TC275SafetyModule_TaskCallback(void)
{
    if (!g_safetyModule.initialized) {
        return;
    }
    
    /* Update monitoring */
    TC275SafetyModule_UpdateMonitoring();
    
    /* Update timers */
    if (g_safetyConfig.enable_external_module) {
        ExtSafetyModule_UpdateTimers();
    }
    
    /* Update internal state */
    TC275SafetyModule_UpdateInternalState();
    
    /* Send heartbeat if external module is connected */
    if (g_safetyModule.external_connected) {
        static uint32 last_heartbeat = 0;
        uint32 current_time = IfxStm_get(&MODULE_STM0) / 100000;
        
        if (current_time - last_heartbeat >= g_safetyConfig.heartbeat_interval_ms) {
            SafetyComm_SendHeartbeat();
            last_heartbeat = current_time;
        }
    }
}

uint32 TC275SafetyModule_GetTaskStackUsage(void)
{
    /* Return task stack usage */
    /* This would implement stack usage measurement */
    return 0;
}

uint32 TC275SafetyModule_GetTaskPriority(void)
{
    /* Return task priority */
    /* This would return the current task priority */
    return 0;
}

void TC275SafetyModule_SetTaskPriority(uint32 priority)
{
    /* Set task priority */
    /* This would implement task priority setting */
}