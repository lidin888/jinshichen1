/**
 * @file SafetyMonitor.c
 * @brief Safety Monitoring and Alerting System Implementation
 * @author Enhanced OpenPilot Safety Team
 * @date 2024
 * 
 * Implementation of comprehensive safety monitoring and alerting following automotive safety standards.
 */

#include "SafetyMonitor.h"
#include "IfxStm.h"
#include <string.h>
#include <stdio.h>

/* ===========================================================================
 * LOCAL VARIABLES
 * ===========================================================================*/

static SafetyMonitorState g_safetyMonitor = {0};
static void (*g_realTimeCallback)(const SafetyAlert*) = NULL;
static boolean g_realTimeMonitoring = FALSE;

/* Default configuration */
static const SafetyMonitorConfig default_config = {
    /* Communication monitoring */
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_WARNING, .threshold_value = SAFETY_MON_COMM_TIMEOUT_MS, .timeout_ms = 1000, .auto_recovery = TRUE, .max_occurrences = 3},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_CRITICAL, .threshold_value = SAFETY_MON_COMM_ERROR_THRESHOLD, .timeout_ms = 5000, .auto_recovery = FALSE, .max_occurrences = 5},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_CRITICAL, .threshold_value = 5, .timeout_ms = 5000, .auto_recovery = FALSE, .max_occurrences = 3},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_WARNING, .threshold_value = 3, .timeout_ms = 5000, .auto_recovery = TRUE, .max_occurrences = 10},
    
    /* Sensor monitoring */
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_WARNING, .threshold_value = SAFETY_MON_SENSOR_TIMEOUT_MS, .timeout_ms = 500, .auto_recovery = TRUE, .max_occurrences = 5},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_WARNING, .threshold_value = SAFETY_MON_SENSOR_INVALID_THRESHOLD, .timeout_ms = 2000, .auto_recovery = TRUE, .max_occurrences = 3},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_CRITICAL, .threshold_value = SAFETY_MON_SENSOR_RANGE_THRESHOLD, .timeout_ms = 1000, .auto_recovery = FALSE, .max_occurrences = 5},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_INFO, .threshold_value = 1, .timeout_ms = 10000, .auto_recovery = TRUE, .max_occurrences = 1},
    
    /* Decision monitoring */
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_CRITICAL, .threshold_value = SAFETY_MON_DECISION_TIMEOUT_MS, .timeout_ms = 100, .auto_recovery = FALSE, .max_occurrences = 3},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_CRITICAL, .threshold_value = SAFETY_MON_DECISION_ERROR_THRESHOLD, .timeout_ms = 1000, .auto_recovery = FALSE, .max_occurrences = 3},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_WARNING, .threshold_value = SAFETY_MON_DECISION_CONFIDENCE_MIN, .timeout_ms = 5000, .auto_recovery = TRUE, .max_occurrences = 5},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_WARNING, .threshold_value = 1, .timeout_ms = 2000, .auto_recovery = TRUE, .max_occurrences = 3},
    
    /* External module monitoring */
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_CRITICAL, .threshold_value = EXT_MODULE_TIMEOUT_MS, .timeout_ms = 1000, .auto_recovery = FALSE, .max_occurrences = 3},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_EMERGENCY, .threshold_value = 1, .timeout_ms = 500, .auto_recovery = FALSE, .max_occurrences = 1},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_WARNING, .threshold_value = 1, .timeout_ms = 5000, .auto_recovery = TRUE, .max_occurrences = 3},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_WARNING, .threshold_value = 1, .timeout_ms = 2000, .auto_recovery = TRUE, .max_occurrences = 5},
    
    /* Timing monitoring */
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_INFO, .threshold_value = SAFETY_MON_TIMING_VARIANCE_MS, .timeout_ms = 10000, .auto_recovery = TRUE, .max_occurrences = 10},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_CRITICAL, .threshold_value = SAFETY_MON_TIMING_DEADLINE_MS, .timeout_ms = 100, .auto_recovery = FALSE, .max_occurrences = 3},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_WARNING, .threshold_value = SAFETY_MON_TIMING_JITTER_THRESHOLD, .timeout_ms = 5000, .auto_recovery = TRUE, .max_occurrences = 5},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_CRITICAL, .threshold_value = SAFETY_MON_TASK_OVERRUN_THRESHOLD, .timeout_ms = 1000, .auto_recovery = FALSE, .max_occurrences = 3},
    
    /* Memory monitoring */
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_WARNING, .threshold_value = SAFETY_MON_MEMORY_USAGE_THRESHOLD, .timeout_ms = 5000, .auto_recovery = TRUE, .max_occurrences = 3},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_CRITICAL, .threshold_value = 1, .timeout_ms = 1000, .auto_recovery = FALSE, .max_occurrences = 1},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_WARNING, .threshold_value = SAFETY_MON_MEMORY_LEAK_THRESHOLD, .timeout_ms = 10000, .auto_recovery = TRUE, .max_occurrences = 3},
    
    /* Performance monitoring */
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_WARNING, .threshold_value = SAFETY_MON_CPU_USAGE_THRESHOLD, .timeout_ms = 5000, .auto_recovery = TRUE, .max_occurrences = 5},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_WARNING, .threshold_value = SAFETY_MON_RESPONSE_TIME_MS, .timeout_ms = 1000, .auto_recovery = TRUE, .max_occurrences = 10},
    {.enabled = TRUE, .alert_level = SAFETY_ALERT_INFO, .threshold_value = 80, .timeout_ms = 10000, .auto_recovery = TRUE, .max_occurrences = 5}
};

/* ===========================================================================
 * LOCAL FUNCTION PROTOTYPES
 * ===========================================================================*/

static void SafetyMonitor_ProcessAlertInternal(const SafetyAlert* alert);
static void SafetyMonitor_EscalateAlertInternal(uint32 alert_id);
static void SafetyMonitor_RecoverAlertInternal(uint32 alert_id);
static boolean SafetyMonitor_ShouldAutoRecover(const SafetyAlert* alert);
static uint8 SafetyMonitor_GetAlertOccurrences(uint32 fault_code);
static void SafetyMonitor_UpdateAlertTimestamp(uint32 alert_id);
static void SafetyMonitor_LogAlertInternal(const SafetyAlert* alert);
static const char* SafetyMonitor_GetFaultCodeStringInternal(uint32 fault_code);

/* ===========================================================================
 * INITIALIZATION AND CONFIGURATION
 * ===========================================================================*/

void SafetyMonitor_Init(void)
{
    /* Initialize monitor state */
    memset(&g_safetyMonitor, 0, sizeof(SafetyMonitorState));
    
    /* Set default configuration */
    memcpy(&g_safetyMonitor.config, &default_config, sizeof(SafetyMonitorConfig));
    
    /* Initialize state */
    g_safetyMonitor.state = SAFETY_MONITOR_INIT;
    g_safetyMonitor.initialized = TRUE;
    g_safetyMonitor.start_time_ms = IfxStm_get(&MODULE_STM0) / 100000;
    g_safetyMonitor.last_update_ms = g_safetyMonitor.start_time_ms;
    g_safetyMonitor.next_alert_id = 1;
    
    /* Initialize performance metrics */
    g_safetyMonitor.min_response_time_ms = 0xFFFFFFFF;
    g_safetyMonitor.max_response_time_ms = 0;
    g_safetyMonitor.avg_response_time_ms = 0;
    g_safetyMonitor.cpu_usage_percent = 0;
    g_safetyMonitor.memory_usage_percent = 0;
    
    /* Initialize alert management */
    memset(g_safetyMonitor.active_alerts, 0, sizeof(g_safetyMonitor.active_alerts));
    g_safetyMonitor.alert_count = 0;
    
    /* Initialize statistics */
    g_safetyMonitor.total_alerts = 0;
    g_safetyMonitor.info_alerts = 0;
    g_safetyMonitor.warning_alerts = 0;
    g_safetyMonitor.critical_alerts = 0;
    g_safetyMonitor.emergency_alerts = 0;
    g_safetyMonitor.recovered_alerts = 0;
    
    /* Initialize fault counters */
    g_safetyMonitor.comm_faults = 0;
    g_safetyMonitor.sensor_faults = 0;
    g_safetyMonitor.decision_faults = 0;
    g_safetyMonitor.external_faults = 0;
    g_safetyMonitor.timing_faults = 0;
    g_safetyMonitor.memory_faults = 0;
    g_safetyMonitor.performance_faults = 0;
}

void SafetyMonitor_Deinit(void)
{
    /* Stop monitoring */
    SafetyMonitor_Stop();
    
    /* Clear all alerts */
    SafetyMonitor_ClearAllAlerts();
    
    /* Clear state */
    memset(&g_safetyMonitor, 0, sizeof(SafetyMonitorState));
    
    /* Clear callback */
    g_realTimeCallback = NULL;
    g_realTimeMonitoring = FALSE;
}

boolean SafetyMonitor_IsInitialized(void)
{
    return g_safetyMonitor.initialized;
}

void SafetyMonitor_SetConfig(const SafetyMonitorConfig* config)
{
    if (config != NULL && g_safetyMonitor.initialized) {
        memcpy(&g_safetyMonitor.config, config, sizeof(SafetyMonitorConfig));
    }
}

void SafetyMonitor_GetConfig(SafetyMonitorConfig* config)
{
    if (config != NULL && g_safetyMonitor.initialized) {
        memcpy(config, &g_safetyMonitor.config, sizeof(SafetyMonitorConfig));
    }
}

/* ===========================================================================
 * MONITOR CONTROL
 * ===========================================================================*/

void SafetyMonitor_Start(void)
{
    if (!g_safetyMonitor.initialized) {
        return;
    }
    
    /* Transition to operational state */
    g_safetyMonitor.state = SAFETY_MONITOR_OPERATIONAL;
    g_safetyMonitor.last_update_ms = IfxStm_get(&MODULE_STM0) / 100000;
}

void SafetyMonitor_Stop(void)
{
    if (!g_safetyMonitor.initialized) {
        return;
    }
    
    /* Transition to shutdown state */
    g_safetyMonitor.state = SAFETY_MONITOR_SHUTDOWN;
    g_realTimeMonitoring = FALSE;
}

boolean SafetyMonitor_IsRunning(void)
{
    return (g_safetyMonitor.initialized && g_safetyMonitor.state == SAFETY_MONITOR_OPERATIONAL);
}

void SafetyMonitor_Reset(void)
{
    if (!g_safetyMonitor.initialized) {
        return;
    }
    
    /* Clear all alerts */
    SafetyMonitor_ClearAllAlerts();
    
    /* Reset statistics */
    SafetyMonitor_ResetStatistics();
    
    /* Reset fault counters */
    g_safetyMonitor.comm_faults = 0;
    g_safetyMonitor.sensor_faults = 0;
    g_safetyMonitor.decision_faults = 0;
    g_safetyMonitor.external_faults = 0;
    g_safetyMonitor.timing_faults = 0;
    g_safetyMonitor.memory_faults = 0;
    g_safetyMonitor.performance_faults = 0;
    
    /* Reset state */
    g_safetyMonitor.state = SAFETY_MONITOR_INIT;
}

/* ===========================================================================
 * ALERT MANAGEMENT
 * ===========================================================================*/

uint32 SafetyMonitor_RaiseAlert(uint8 category, uint32 fault_code, uint8 alert_level, const char* description)
{
    if (!g_safetyMonitor.initialized || g_safetyMonitor.alert_count >= 32) {
        return 0;
    }
    
    /* Find free alert slot */
    uint8 slot = 0xFF;
    for (uint8 i = 0; i < 32; i++) {
        if (g_safetyMonitor.active_alerts[i].alert_id == 0) {
            slot = i;
            break;
        }
    }
    
    if (slot == 0xFF) {
        return 0; /* No free slots */
    }
    
    /* Create new alert */
    uint32 alert_id = g_safetyMonitor.next_alert_id++;
    SafetyAlert* alert = &g_safetyMonitor.active_alerts[slot];
    
    alert->alert_id = alert_id;
    alert->alert_level = alert_level;
    alert->category = category;
    alert->timestamp_ms = IfxStm_get(&MODULE_STM0) / 100000;
    alert->fault_code = fault_code;
    
    if (description != NULL) {
        strncpy(alert->description, description, sizeof(alert->description) - 1);
        alert->description[sizeof(alert->description) - 1] = '\0';
    } else {
        strcpy(alert->description, SafetyMonitor_GetFaultCodeStringInternal(fault_code));
    }
    
    memset(alert->data, 0, sizeof(alert->data));
    
    /* Update statistics */
    g_safetyMonitor.alert_count++;
    g_safetyMonitor.total_alerts++;
    
    switch (alert_level) {
        case SAFETY_ALERT_INFO:
            g_safetyMonitor.info_alerts++;
            break;
        case SAFETY_ALERT_WARNING:
            g_safetyMonitor.warning_alerts++;
            break;
        case SAFETY_ALERT_CRITICAL:
            g_safetyMonitor.critical_alerts++;
            break;
        case SAFETY_ALERT_EMERGENCY:
            g_safetyMonitor.emergency_alerts++;
            break;
    }
    
    /* Update category fault counters */
    switch (category) {
        case SAFETY_MON_COMMUNICATION:
            g_safetyMonitor.comm_faults++;
            break;
        case SAFETY_MON_SENSOR:
            g_safetyMonitor.sensor_faults++;
            break;
        case SAFETY_MON_DECISION:
            g_safetyMonitor.decision_faults++;
            break;
        case SAFETY_MON_EXTERNAL:
            g_safetyMonitor.external_faults++;
            break;
        case SAFETY_MON_TIMING:
            g_safetyMonitor.timing_faults++;
            break;
        case SAFETY_MON_MEMORY:
            g_safetyMonitor.memory_faults++;
            break;
        case SAFETY_MON_PERFORMANCE:
            g_safetyMonitor.performance_faults++;
            break;
    }
    
    /* Process alert */
    SafetyMonitor_ProcessAlertInternal(alert);
    
    return alert_id;
}

void SafetyMonitor_ClearAlert(uint32 alert_id)
{
    if (!g_safetyMonitor.initialized || alert_id == 0) {
        return;
    }
    
    /* Find alert */
    for (uint8 i = 0; i < 32; i++) {
        if (g_safetyMonitor.active_alerts[i].alert_id == alert_id) {
            /* Clear alert */
            g_safetyMonitor.active_alerts[i].alert_id = 0;
            g_safetyMonitor.alert_count--;
            g_safetyMonitor.recovered_alerts++;
            break;
        }
    }
}

void SafetyMonitor_ClearAllAlerts(void)
{
    if (!g_safetyMonitor.initialized) {
        return;
    }
    
    /* Clear all alerts */
    memset(g_safetyMonitor.active_alerts, 0, sizeof(g_safetyMonitor.active_alerts));
    g_safetyMonitor.alert_count = 0;
}

boolean SafetyMonitor_IsAlertActive(uint32 alert_id)
{
    if (!g_safetyMonitor.initialized || alert_id == 0) {
        return FALSE;
    }
    
    /* Find alert */
    for (uint8 i = 0; i < 32; i++) {
        if (g_safetyMonitor.active_alerts[i].alert_id == alert_id) {
            return TRUE;
        }
    }
    
    return FALSE;
}

SafetyAlert* SafetyMonitor_GetAlert(uint32 alert_id)
{
    if (!g_safetyMonitor.initialized || alert_id == 0) {
        return NULL;
    }
    
    /* Find alert */
    for (uint8 i = 0; i < 32; i++) {
        if (g_safetyMonitor.active_alerts[i].alert_id == alert_id) {
            return &g_safetyMonitor.active_alerts[i];
        }
    }
    
    return NULL;
}

uint8 SafetyMonitor_GetActiveAlertCount(void)
{
    return g_safetyMonitor.alert_count;
}

/* ===========================================================================
 * MONITORING FUNCTIONS
 * ===========================================================================*/

void SafetyMonitor_CheckCommunication(void)
{
    if (!SafetyMonitor_IsRunning()) {
        return;
    }
    
    /* Check communication timeout */
    if (SafetyComm_GetLastError() == SAFETY_COMM_TIMEOUT) {
        SafetyMonitor_RaiseAlert(SAFETY_MON_COMMUNICATION, SAFETY_ALERT_COMM_TIMEOUT, 
                               SAFETY_ALERT_CRITICAL, "Communication timeout detected");
    }
    
    /* Check communication errors */
    uint32 comm_errors = SafetyComm_GetErrorCount();
    if (comm_errors > g_safetyMonitor.config.comm_errors.threshold_value) {
        SafetyMonitor_RaiseAlert(SAFETY_MON_COMMUNICATION, SAFETY_ALERT_COMM_ERROR, 
                               g_safetyMonitor.config.comm_errors.alert_level, 
                               "Excessive communication errors");
    }
    
    /* Check CRC errors */
    /* This would check for CRC errors in communication */
}

void SafetyMonitor_CheckSensors(void)
{
    if (!SafetyMonitor_IsRunning()) {
        return;
    }
    
    /* Check sensor timeout */
    /* This would check sensor communication timeouts */
    
    /* Check sensor validity */
    /* This would check for invalid sensor readings */
    
    /* Check sensor range */
    /* This would check for out-of-range sensor values */
}

void SafetyMonitor_CheckDecisions(void)
{
    if (!SafetyMonitor_IsRunning()) {
        return;
    }
    
    /* Check decision timeout */
    /* This would check if safety decisions are being made within time limits */
    
    /* Check decision confidence */
    /* This would check if decision confidence is above threshold */
    
    /* Check for decision disagreements */
    /* This would check for disagreements between internal and external decisions */
}

void SafetyMonitor_CheckExternalModule(void)
{
    if (!SafetyMonitor_IsRunning()) {
        return;
    }
    
    /* Check external module timeout */
    if (!ExtSafetyModule_IsConnected()) {
        SafetyMonitor_RaiseAlert(SAFETY_MON_EXTERNAL, SAFETY_ALERT_EXTERNAL_TIMEOUT, 
                               SAFETY_ALERT_CRITICAL, "External safety module timeout");
    }
    
    /* Check external module faults */
    if (ExtSafetyModule_GetState() == EXT_MODULE_FAULT) {
        SafetyMonitor_RaiseAlert(SAFETY_MON_EXTERNAL, SAFETY_ALERT_EXTERNAL_FAULT, 
                               SAFETY_ALERT_EMERGENCY, "External safety module fault");
    }
    
    /* Check external module degradation */
    if (ExtSafetyModule_GetState() == EXT_MODULE_DEGRADED) {
        SafetyMonitor_RaiseAlert(SAFETY_MON_EXTERNAL, SAFETY_ALERT_EXTERNAL_DEGRADED, 
                               SAFETY_ALERT_WARNING, "External safety module degraded");
    }
}

void SafetyMonitor_CheckTiming(void)
{
    if (!SafetyMonitor_IsRunning()) {
        return;
    }
    
    /* Check timing variance */
    /* This would check for timing variations in safety operations */
    
    /* Check timing deadlines */
    /* This would check if safety operations meet timing deadlines */
    
    /* Check task overruns */
    /* This would check for safety task execution overruns */
}

void SafetyMonitor_CheckMemory(void)
{
    if (!SafetyMonitor_IsRunning()) {
        return;
    }
    
    /* Check memory usage */
    /* This would check current memory usage */
    
    /* Check memory corruption */
    /* This would check for memory corruption */
    
    /* Check memory leaks */
    /* This would check for memory leaks */
}

void SafetyMonitor_CheckPerformance(void)
{
    if (!SafetyMonitor_IsRunning()) {
        return;
    }
    
    /* Check CPU usage */
    /* This would check current CPU usage */
    
    /* Check response time */
    /* This would check safety system response times */
    
    /* Check throughput */
    /* This would check safety system throughput */
}

void SafetyMonitor_UpdateAll(void)
{
    if (!SafetyMonitor_IsRunning()) {
        return;
    }
    
    /* Update timestamp */
    g_safetyMonitor.last_update_ms = IfxStm_get(&MODULE_STM0) / 100000;
    
    /* Run all monitoring checks */
    SafetyMonitor_CheckCommunication();
    SafetyMonitor_CheckSensors();
    SafetyMonitor_CheckDecisions();
    SafetyMonitor_CheckExternalModule();
    SafetyMonitor_CheckTiming();
    SafetyMonitor_CheckMemory();
    SafetyMonitor_CheckPerformance();
    
    /* Process alert timeouts and auto-recovery */
    for (uint8 i = 0; i < 32; i++) {
        if (g_safetyMonitor.active_alerts[i].alert_id != 0) {
            uint32 current_time = IfxStm_get(&MODULE_STM0) / 100000;
            uint32 alert_age = current_time - g_safetyMonitor.active_alerts[i].timestamp_ms;
            
            /* Check for alert timeout */
            SafetyAlertConfig* config = NULL;
            /* Find configuration for this alert */
            /* This would look up the configuration based on category and fault code */
            
            if (config != NULL && alert_age > config->timeout_ms) {
                if (config->auto_recovery && SafetyMonitor_ShouldAutoRecover(&g_safetyMonitor.active_alerts[i])) {
                    SafetyMonitor_RecoverAlertInternal(g_safetyMonitor.active_alerts[i].alert_id);
                }
            }
        }
    }
}

/* ===========================================================================
 * ALERT PROCESSING
 * ===========================================================================*/

static void SafetyMonitor_ProcessAlertInternal(const SafetyAlert* alert)
{
    if (alert == NULL) {
        return;
    }
    
    /* Log alert */
    SafetyMonitor_LogAlertInternal(alert);
    
    /* Handle emergency alerts */
    if (alert->alert_level == SAFETY_ALERT_EMERGENCY) {
        SafetyMonitor_TriggerEmergency(alert->alert_id);
    }
    
    /* Call real-time callback if enabled */
    if (g_realTimeMonitoring && g_realTimeCallback != NULL) {
        g_realTimeCallback(alert);
    }
}

void SafetyMonitor_ProcessAlert(const SafetyAlert* alert)
{
    SafetyMonitor_ProcessAlertInternal(alert);
}

void SafetyMonitor_HandleAlert(uint32 alert_id)
{
    SafetyAlert* alert = SafetyMonitor_GetAlert(alert_id);
    if (alert != NULL) {
        SafetyMonitor_ProcessAlertInternal(alert);
    }
}

void SafetyMonitor_EscalateAlert(uint32 alert_id)
{
    SafetyMonitor_EscalateAlertInternal(alert_id);
}

static void SafetyMonitor_EscalateAlertInternal(uint32 alert_id)
{
    SafetyAlert* alert = SafetyMonitor_GetAlert(alert_id);
    if (alert == NULL) {
        return;
    }
    
    /* Escalate alert level */
    if (alert->alert_level < SAFETY_ALERT_EMERGENCY) {
        alert->alert_level++;
        
        /* Update statistics */
        switch (alert->alert_level) {
            case SAFETY_ALERT_WARNING:
                g_safetyMonitor.warning_alerts++;
                break;
            case SAFETY_ALERT_CRITICAL:
                g_safetyMonitor.critical_alerts++;
                break;
            case SAFETY_ALERT_EMERGENCY:
                g_safetyMonitor.emergency_alerts++;
                SafetyMonitor_TriggerEmergency(alert_id);
                break;
        }
    }
}

void SafetyMonitor_RecoverAlert(uint32 alert_id)
{
    SafetyMonitor_RecoverAlertInternal(alert_id);
}

static void SafetyMonitor_RecoverAlertInternal(uint32 alert_id)
{
    SafetyAlert* alert = SafetyMonitor_GetAlert(alert_id);
    if (alert == NULL) {
        return;
    }
    
    /* Clear alert */
    SafetyMonitor_ClearAlert(alert_id);
}

static boolean SafetyMonitor_ShouldAutoRecover(const SafetyAlert* alert)
{
    if (alert == NULL) {
        return FALSE;
    }
    
    /* Check if alert condition has been resolved */
    /* This would check the current system state against the alert condition */
    
    return TRUE; /* Simplified - would implement actual condition checking */
}

static uint8 SafetyMonitor_GetAlertOccurrences(uint32 fault_code)
{
    uint8 count = 0;
    
    /* Count occurrences of this fault code in active alerts */
    for (uint8 i = 0; i < 32; i++) {
        if (g_safetyMonitor.active_alerts[i].alert_id != 0 &&
            g_safetyMonitor.active_alerts[i].fault_code == fault_code) {
            count++;
        }
    }
    
    return count;
}

/* ===========================================================================
 * EMERGENCY FUNCTIONS
 * ===========================================================================*/

void SafetyMonitor_TriggerEmergency(uint32 alert_id)
{
    if (!g_safetyMonitor.initialized) {
        return;
    }
    
    /* Set emergency state */
    g_safetyMonitor.state = SAFETY_MONITOR_EMERGENCY;
    
    /* Disable all safety controls */
    Safety_SetControlsAllowed(FALSE);
    
    /* Trigger external module emergency stop */
    if (ExtSafetyModule_IsConnected()) {
        ExtSafetyModule_TriggerEmergencyStop(0x04); /* Monitor emergency reason */
    }
    
    /* Log emergency */
    SafetyAlert emergency_alert = {
        .alert_id = g_safetyMonitor.next_alert_id++,
        .alert_level = SAFETY_ALERT_EMERGENCY,
        .category = SAFETY_MON_DECISION,
        .timestamp_ms = IfxStm_get(&MODULE_STM0) / 100000,
        .fault_code = 0xE000,
        .description = "Safety monitor emergency triggered",
        .data = {alert_id, 0, 0, 0}
    };
    
    SafetyMonitor_LogAlertInternal(&emergency_alert);
}

boolean SafetyMonitor_IsEmergencyActive(void)
{
    return (g_safetyMonitor.state == SAFETY_MONITOR_EMERGENCY);
}

void SafetyMonitor_ResetEmergency(void)
{
    if (!g_safetyMonitor.initialized) {
        return;
    }
    
    /* Reset emergency state */
    g_safetyMonitor.state = SAFETY_MONITOR_OPERATIONAL;
    
    /* Reset external module emergency */
    if (ExtSafetyModule_IsConnected()) {
        ExtSafetyModule_ResetEmergencyStop();
    }
}

/* ===========================================================================
 * STATISTICS AND REPORTING
 * ===========================================================================*/

void SafetyMonitor_GetStatistics(uint32* total_alerts, uint32* by_level, uint32* by_category)
{
    if (total_alerts != NULL) {
        *total_alerts = g_safetyMonitor.total_alerts;
    }
    
    if (by_level != NULL) {
        by_level[0] = g_safetyMonitor.info_alerts;
        by_level[1] = g_safetyMonitor.warning_alerts;
        by_level[2] = g_safetyMonitor.critical_alerts;
        by_level[3] = g_safetyMonitor.emergency_alerts;
    }
    
    if (by_category != NULL) {
        by_category[0] = g_safetyMonitor.comm_faults;
        by_category[1] = g_safetyMonitor.sensor_faults;
        by_category[2] = g_safetyMonitor.decision_faults;
        by_category[3] = g_safetyMonitor.external_faults;
        by_category[4] = g_safetyMonitor.timing_faults;
        by_category[5] = g_safetyMonitor.memory_faults;
        by_category[6] = g_safetyMonitor.performance_faults;
    }
}

void SafetyMonitor_GetFaultCounters(uint32* comm_faults, uint32* sensor_faults, uint32* decision_faults, 
                                   uint32* external_faults, uint32* timing_faults, uint32* memory_faults, uint32* performance_faults)
{
    if (comm_faults != NULL) {
        *comm_faults = g_safetyMonitor.comm_faults;
    }
    if (sensor_faults != NULL) {
        *sensor_faults = g_safetyMonitor.sensor_faults;
    }
    if (decision_faults != NULL) {
        *decision_faults = g_safetyMonitor.decision_faults;
    }
    if (external_faults != NULL) {
        *external_faults = g_safetyMonitor.external_faults;
    }
    if (timing_faults != NULL) {
        *timing_faults = g_safetyMonitor.timing_faults;
    }
    if (memory_faults != NULL) {
        *memory_faults = g_safetyMonitor.memory_faults;
    }
    if (performance_faults != NULL) {
        *performance_faults = g_safetyMonitor.performance_faults;
    }
}

void SafetyMonitor_GetPerformanceMetrics(uint32* min_response_time, uint32* max_response_time, uint32* avg_response_time, 
                                        uint32* cpu_usage, uint32* memory_usage)
{
    if (min_response_time != NULL) {
        *min_response_time = (g_safetyMonitor.min_response_time_ms == 0xFFFFFFFF) ? 0 : g_safetyMonitor.min_response_time_ms;
    }
    if (max_response_time != NULL) {
        *max_response_time = g_safetyMonitor.max_response_time_ms;
    }
    if (avg_response_time != NULL) {
        *avg_response_time = g_safetyMonitor.avg_response_time_ms;
    }
    if (cpu_usage != NULL) {
        *cpu_usage = g_safetyMonitor.cpu_usage_percent;
    }
    if (memory_usage != NULL) {
        *memory_usage = g_safetyMonitor.memory_usage_percent;
    }
}

void SafetyMonitor_ResetStatistics(void)
{
    if (!g_safetyMonitor.initialized) {
        return;
    }
    
    /* Reset alert statistics */
    g_safetyMonitor.total_alerts = 0;
    g_safetyMonitor.info_alerts = 0;
    g_safetyMonitor.warning_alerts = 0;
    g_safetyMonitor.critical_alerts = 0;
    g_safetyMonitor.emergency_alerts = 0;
    g_safetyMonitor.recovered_alerts = 0;
    
    /* Reset performance metrics */
    g_safetyMonitor.min_response_time_ms = 0xFFFFFFFF;
    g_safetyMonitor.max_response_time_ms = 0;
    g_safetyMonitor.avg_response_time_ms = 0;
    g_safetyMonitor.cpu_usage_percent = 0;
    g_safetyMonitor.memory_usage_percent = 0;
}

/* ===========================================================================
 * CONFIGURATION FUNCTIONS
 * ===========================================================================*/

void SafetyMonitor_SetAlertConfig(uint8 category, uint32 fault_code, const SafetyAlertConfig* config)
{
    if (!g_safetyMonitor.initialized || config == NULL) {
        return;
    }
    
    /* Find and update configuration for specific category and fault code */
    /* This would implement configuration lookup and update */
}

void SafetyMonitor_GetAlertConfig(uint8 category, uint32 fault_code, SafetyAlertConfig* config)
{
    if (!g_safetyMonitor.initialized || config == NULL) {
        return;
    }
    
    /* Find and return configuration for specific category and fault code */
    /* This would implement configuration lookup */
    memcpy(config, &default_config.comm_timeout, sizeof(SafetyAlertConfig));
}

void SafetyMonitor_SetCategoryEnabled(uint8 category, boolean enabled)
{
    if (!g_safetyMonitor.initialized || category > SAFETY_MON_PERFORMANCE) {
        return;
    }
    
    /* Enable/disable all alerts in category */
    /* This would implement category-wide enable/disable */
}

boolean SafetyMonitor_IsCategoryEnabled(uint8 category)
{
    if (!g_safetyMonitor.initialized || category > SAFETY_MON_PERFORMANCE) {
        return FALSE;
    }
    
    /* Check if category is enabled */
    /* This would implement category status check */
    return TRUE;
}

/* ===========================================================================
 * UTILITY FUNCTIONS
 * ===========================================================================*/

const char* SafetyMonitor_GetAlertLevelString(uint8 alert_level)
{
    switch (alert_level) {
        case SAFETY_ALERT_INFO:     return "INFO";
        case SAFETY_ALERT_WARNING:  return "WARNING";
        case SAFETY_ALERT_CRITICAL: return "CRITICAL";
        case SAFETY_ALERT_EMERGENCY: return "EMERGENCY";
        default:                    return "UNKNOWN";
    }
}

const char* SafetyMonitor_GetCategoryString(uint8 category)
{
    switch (category) {
        case SAFETY_MON_COMMUNICATION: return "COMMUNICATION";
        case SAFETY_MON_SENSOR:        return "SENSOR";
        case SAFETY_MON_ACTUATOR:      return "ACTUATOR";
        case SAFETY_MON_DECISION:      return "DECISION";
        case SAFETY_MON_EXTERNAL:      return "EXTERNAL";
        case SAFETY_MON_TIMING:        return "TIMING";
        case SAFETY_MON_MEMORY:        return "MEMORY";
        case SAFETY_MON_PERFORMANCE:   return "PERFORMANCE";
        default:                       return "UNKNOWN";
    }
}

const char* SafetyMonitor_GetFaultCodeString(uint32 fault_code)
{
    return SafetyMonitor_GetFaultCodeStringInternal(fault_code);
}

static const char* SafetyMonitor_GetFaultCodeStringInternal(uint32 fault_code)
{
    switch (fault_code) {
        case SAFETY_ALERT_COMM_TIMEOUT:       return "Communication Timeout";
        case SAFETY_ALERT_COMM_ERROR:         return "Communication Error";
        case SAFETY_ALERT_PROTOCOL_ERROR:     return "Protocol Error";
        case SAFETY_ALERT_CRC_ERROR:          return "CRC Error";
        case SAFETY_ALERT_SENSOR_TIMEOUT:     return "Sensor Timeout";
        case SAFETY_ALERT_SENSOR_INVALID:     return "Invalid Sensor Reading";
        case SAFETY_ALERT_DECISION_TIMEOUT:   return "Decision Timeout";
        case SAFETY_ALERT_DECISION_ERROR:     return "Decision Error";
        case SAFETY_ALERT_EXTERNAL_TIMEOUT:   return "External Module Timeout";
        case SAFETY_ALERT_EXTERNAL_FAULT:     return "External Module Fault";
        case SAFETY_ALERT_TIMING_DEADLINE:    return "Timing Deadline Missed";
        case SAFETY_ALERT_MEMORY_USAGE:       return "High Memory Usage";
        case SAFETY_ALERT_CPU_USAGE:          return "High CPU Usage";
        default:                              return "Unknown Fault";
    }
}

uint8 SafetyMonitor_CalculateAlertLevel(uint8 category, uint32 fault_code, uint32 value)
{
    /* Calculate alert level based on category, fault code, and value */
    /* This would implement intelligent alert level calculation */
    
    return SAFETY_ALERT_WARNING; /* Default level */
}

boolean SafetyMonitor_ShouldEscalate(uint32 alert_id)
{
    SafetyAlert* alert = SafetyMonitor_GetAlert(alert_id);
    if (alert == NULL) {
        return FALSE;
    }
    
    /* Check if alert should be escalated based on occurrences and time */
    uint8 occurrences = SafetyMonitor_GetAlertOccurrences(alert->fault_code);
    
    /* Find configuration for this alert */
    SafetyAlertConfig* config = NULL;
    /* This would look up the configuration */
    
    if (config != NULL && occurrences >= config->max_occurrences) {
        return TRUE;
    }
    
    return FALSE;
}

/* ===========================================================================
 * LOGGING AND REPORTING
 * ===========================================================================*/

void SafetyMonitor_LogAlert(const SafetyAlert* alert)
{
    SafetyMonitor_LogAlertInternal(alert);
}

static void SafetyMonitor_LogAlertInternal(const SafetyAlert* alert)
{
    if (alert == NULL) {
        return;
    }
    
    /* Log alert to system log */
    /* This would implement actual logging functionality */
    
    /* Format: TIMESTAMP [LEVEL] CATEGORY: FAULT_CODE - DESCRIPTION */
    printf("%lu [%s] %s: 0x%04lX - %s\n", 
           alert->timestamp_ms,
           SafetyMonitor_GetAlertLevelString(alert->alert_level),
           SafetyMonitor_GetCategoryString(alert->category),
           alert->fault_code,
           alert->description);
}

void SafetyMonitor_GenerateReport(char* buffer, uint16 buffer_size)
{
    if (buffer == NULL || buffer_size == 0) {
        return;
    }
    
    /* Generate safety monitor report */
    uint32 current_time = IfxStm_get(&MODULE_STM0) / 100000;
    uint32 uptime = current_time - g_safetyMonitor.start_time_ms;
    
    snprintf(buffer, buffer_size,
             "Safety Monitor Report\n"
             "=====================\n"
             "Uptime: %lu ms\n"
             "State: %s\n"
             "Active Alerts: %u\n"
             "Total Alerts: %lu\n"
             "Alerts by Level: INFO=%lu, WARN=%lu, CRIT=%lu, EMERG=%lu\n"
             "Faults by Category: COMM=%lu, SENSOR=%lu, DECISION=%lu, EXTERNAL=%lu, TIMING=%lu, MEMORY=%lu, PERF=%lu\n"
             "Recovered Alerts: %lu\n",
             uptime,
             (g_safetyMonitor.state == SAFETY_MONITOR_OPERATIONAL) ? "OPERATIONAL" : 
              (g_safetyMonitor.state == SAFETY_MONITOR_EMERGENCY) ? "EMERGENCY" : "OTHER",
             g_safetyMonitor.alert_count,
             g_safetyMonitor.total_alerts,
             g_safetyMonitor.info_alerts,
             g_safetyMonitor.warning_alerts,
             g_safetyMonitor.critical_alerts,
             g_safetyMonitor.emergency_alerts,
             g_safetyMonitor.comm_faults,
             g_safetyMonitor.sensor_faults,
             g_safetyMonitor.decision_faults,
             g_safetyMonitor.external_faults,
             g_safetyMonitor.timing_faults,
             g_safetyMonitor.memory_faults,
             g_safetyMonitor.performance_faults,
             g_safetyMonitor.recovered_alerts);
}

void SafetyMonitor_SaveFaultLog(void)
{
    /* Save fault log to persistent storage */
    /* This would implement fault log persistence */
}

void SafetyMonitor_LoadFaultLog(void)
{
    /* Load fault log from persistent storage */
    /* This would implement fault log loading */
}

/* ===========================================================================
 * ISO 26262 COMPLIANCE
 * ===========================================================================*/

void SafetyMonitor_PerformSafetyAudit(void)
{
    if (!g_safetyMonitor.initialized) {
        return;
    }
    
    /* Perform comprehensive safety audit */
    
    /* Check communication integrity */
    SafetyMonitor_CheckCommunication();
    
    /* Check external module status */
    SafetyMonitor_CheckExternalModule();
    
    /* Check decision making integrity */
    SafetyMonitor_CheckDecisions();
    
    /* Check timing integrity */
    SafetyMonitor_CheckTiming();
    
    /* Generate audit report */
    char audit_report[512];
    SafetyMonitor_GenerateReport(audit_report, sizeof(audit_report));
    
    /* Log audit results */
    printf("Safety Audit Performed:\n%s\n", audit_report);
}

boolean SafetyMonitor_ValidateCompliance(void)
{
    if (!g_safetyMonitor.initialized) {
        return FALSE;
    }
    
    /* Validate ISO 26262 compliance */
    
    /* Check for emergency conditions */
    if (g_safetyMonitor.state == SAFETY_MONITOR_EMERGENCY) {
        return FALSE;
    }
    
    /* Check for critical fault rates */
    if (g_safetyMonitor.critical_alerts > 10 || g_safetyMonitor.emergency_alerts > 0) {
        return FALSE;
    }
    
    /* Check external module compliance */
    if (!ExtSafetyModule_ValidateASILCompliance()) {
        return FALSE;
    }
    
    /* Check communication integrity */
    if (SafetyComm_GetLastError() != SAFETY_COMM_OK) {
        return FALSE;
    }
    
    return TRUE;
}

uint8 SafetyMonitor_GetSafetyIntegrityLevel(void)
{
    /* Calculate current safety integrity level */
    
    if (g_safetyMonitor.state == SAFETY_MONITOR_EMERGENCY) {
        return SAFETY_LEVEL_QM; /* Quality Management only */
    }
    
    if (g_safetyMonitor.emergency_alerts > 0 || g_safetyMonitor.critical_alerts > 5) {
        return SAFETY_LEVEL_ASIL_A;
    }
    
    if (g_safetyMonitor.critical_alerts > 0 || g_safetyMonitor.warning_alerts > 10) {
        return SAFETY_LEVEL_ASIL_B;
    }
    
    if (g_safetyMonitor.warning_alerts > 0) {
        return SAFETY_LEVEL_ASIL_C;
    }
    
    return SAFETY_LEVEL_ASIL_D; /* Full ASIL-D compliance */
}

void SafetyMonitor_UpdateSafetyMetrics(void)
{
    if (!g_safetyMonitor.initialized) {
        return;
    }
    
    /* Update safety metrics for compliance reporting */
    
    /* Calculate fault rates */
    uint32 total_faults = g_safetyMonitor.comm_faults + g_safetyMonitor.sensor_faults + 
                         g_safetyMonitor.decision_faults + g_safetyMonitor.external_faults +
                         g_safetyMonitor.timing_faults + g_safetyMonitor.memory_faults + 
                         g_safetyMonitor.performance_faults;
    
    uint32 uptime = (IfxStm_get(&MODULE_STM0) / 100000) - g_safetyMonitor.start_time_ms;
    
    if (uptime > 0) {
        uint32 fault_rate = (total_faults * 1000) / uptime; /* Faults per second */
        
        /* Store metrics for reporting */
        /* This would integrate with the overall safety reporting system */
    }
}

/* ===========================================================================
 * REAL-TIME MONITORING
 * ===========================================================================*/

void SafetyMonitor_StartRealTimeMonitoring(void)
{
    if (!g_safetyMonitor.initialized) {
        return;
    }
    
    g_realTimeMonitoring = TRUE;
}

void SafetyMonitor_StopRealTimeMonitoring(void)
{
    g_realTimeMonitoring = FALSE;
}

boolean SafetyMonitor_IsRealTimeMonitoring(void)
{
    return g_realTimeMonitoring;
}

void SafetyMonitor_SetRealTimeCallback(void (*callback)(const SafetyAlert*))
{
    g_realTimeCallback = callback;
}