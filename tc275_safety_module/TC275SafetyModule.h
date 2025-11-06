/**
 * @file TC275SafetyModule.h
 * @brief TC275 Safety Module Integration - Main Header
 * @author Enhanced OpenPilot Safety Team
 * @date 2024
 * 
 * Main header file for the TC275 Safety Module Integration that provides
 * external ASIL-D safety module integration following ISO 26262 standards.
 */

#ifndef TC275_SAFETY_MODULE_H_
#define TC275_SAFETY_MODULE_H_

#include "Ifx_Types.h"
#include "SafetyComm.h"
#include "ExternalSafetyModule.h"
#include "SafetyMonitor.h"
#include "safety.h"

/* ===========================================================================
 * TC275 SAFETY MODULE VERSION INFORMATION
 * ===========================================================================*/

#define TC275_SAFETY_MODULE_VERSION_MAJOR    1
#define TC275_SAFETY_MODULE_VERSION_MINOR    0
#define TC275_SAFETY_MODULE_VERSION_PATCH    0
#define TC275_SAFETY_MODULE_VERSION_STRING   "1.0.0"

/* ===========================================================================
 * SAFETY MODULE CONFIGURATION
 * ===========================================================================*/

/* Safety Module Configuration */
typedef struct {
    /* Module selection */
    ExternalSafetyModuleType module_type;           /* External safety module type */
    boolean enable_external_module;                 /* Enable external safety module */
    boolean enable_safety_monitor;                  /* Enable safety monitoring */
    
    /* Communication configuration */
    uint32 comm_timeout_ms;                        /* Communication timeout in ms */
    uint32 heartbeat_interval_ms;                  /* Heartbeat interval in ms */
    uint32 max_retry_attempts;                     /* Maximum retry attempts */
    
    /* Decision configuration */
    boolean require_redundant_agreement;           /* Require redundant agreement */
    boolean fallback_to_internal;                  /* Fallback to internal on failure */
    boolean emergency_stop_on_disagreement;        /* Emergency stop on disagreement */
    uint8 max_disagreements;                       /* Maximum allowed disagreements */
    
    /* Monitoring configuration */
    boolean enable_real_time_monitoring;           /* Enable real-time monitoring */
    boolean enable_auto_recovery;                  /* Enable auto-recovery */
    uint32 monitoring_interval_ms;                 /* Monitoring interval in ms */
    
    /* ISO 26262 configuration */
    boolean enable_asil_compliance;                /* Enable ASIL compliance checking */
    uint8 target_safety_level;                     /* Target safety level (ASIL A-D) */
    boolean enable_safety_audit;                   /* Enable safety auditing */
} TC275SafetyModuleConfig;

/* ===========================================================================
 * SAFETY MODULE STATE
 * ===========================================================================*/

typedef struct {
    /* Module status */
    boolean initialized;
    boolean operational;
    boolean external_connected;
    boolean emergency_active;
    
    /* Safety status */
    uint8 current_safety_level;                   /* Current ASIL level */
    boolean controls_allowed;                     /* Safety controls allowed */
    uint32 safety_faults;                         /* Safety fault flags */
    uint32 safety_warnings;                       /* Safety warning flags */
    
    /* Statistics */
    uint32 total_decisions;                       /* Total safety decisions */
    uint32 redundant_decisions;                   /* Redundant decisions */
    uint32 agreement_count;                       /* Internal-external agreements */
    uint32 disagreement_count;                    /* Internal-external disagreements */
    uint32 emergency_stops;                       /* Emergency stop count */
    uint32 recovery_count;                        /* Recovery count */
    
    /* Timing */
    uint32 last_update_ms;                        /* Last update timestamp */
    uint32 uptime_ms;                             /* Module uptime */
} TC275SafetyModuleState;

/* ===========================================================================
 * DEFAULT CONFIGURATION VALUES
 * ===========================================================================*/

#define TC275_SAFETY_MODULE_DEFAULT_CONFIG { \
    .module_type = EXT_SAFETY_MODULE_ASILD, \
    .enable_external_module = TRUE, \
    .enable_safety_monitor = TRUE, \
    .comm_timeout_ms = 500, \
    .heartbeat_interval_ms = 100, \
    .max_retry_attempts = 3, \
    .require_redundant_agreement = TRUE, \
    .fallback_to_internal = TRUE, \
    .emergency_stop_on_disagreement = FALSE, \
    .max_disagreements = 3, \
    .enable_real_time_monitoring = TRUE, \
    .enable_auto_recovery = TRUE, \
    .monitoring_interval_ms = 50, \
    .enable_asil_compliance = TRUE, \
    .target_safety_level = SAFETY_LEVEL_ASIL_D, \
    .enable_safety_audit = TRUE \
}

/* ===========================================================================
 * MAIN SAFETY MODULE FUNCTIONS
 * ===========================================================================*/

/* Initialization and Configuration */
void TC275SafetyModule_Init(const TC275SafetyModuleConfig* config);
void TC275SafetyModule_Deinit(void);
boolean TC275SafetyModule_IsInitialized(void);
void TC275SafetyModule_SetConfig(const TC275SafetyModuleConfig* config);
void TC275SafetyModule_GetConfig(TC275SafetyModuleConfig* config);

/* Module Control */
boolean TC275SafetyModule_Start(void);
void TC275SafetyModule_Stop(void);
boolean TC275SafetyModule_IsOperational(void);
void TC275SafetyModule_Reset(void);

/* Safety Decision Making */
SafetyDecisionOutput* TC275SafetyModule_MakeSafetyDecision(const SafetyDecisionInput* input);
boolean TC275SafetyModule_ValidateSafetyDecision(const SafetyDecisionOutput* decision);
uint8 TC275SafetyModule_GetDecisionConfidence(const SafetyDecisionOutput* decision);

/* Safety State Management */
void TC275SafetyModule_UpdateSafetyState(const SAFETY_VehicleState_t* vehicle_state);
void TC275SafetyModule_GetSafetyState(TC275SafetyModuleState* state);
boolean TC275SafetyModule_IsSafetySystemOperational(void);
uint8 TC275SafetyModule_GetCurrentSafetyLevel(void);

/* Emergency Functions */
void TC275SafetyModule_TriggerEmergencyStop(uint8 reason);
boolean TC275SafetyModule_IsEmergencyStopActive(void);
void TC275SafetyModule_ResetEmergencyStop(void);

/* Communication Functions */
boolean TC275SafetyModule_ConnectExternalModule(void);
boolean TC275SafetyModule_DisconnectExternalModule(void);
boolean TC275SafetyModule_IsExternalModuleConnected(void);
SafetyCommStatus TC275SafetyModule_GetCommunicationStatus(void);

/* Monitoring Functions */
void TC275SafetyModule_StartMonitoring(void);
void TC275SafetyModule_StopMonitoring(void);
boolean TC275SafetyModule_IsMonitoringActive(void);
void TC275SafetyModule_UpdateMonitoring(void);

/* Statistics and Reporting */
void TC275SafetyModule_GetStatistics(uint32* total_decisions, uint32* agreements, uint32* disagreements, uint32* emergencies);
void TC275SafetyModule_GetFaultCounters(uint32* safety_faults, uint32* comm_faults, uint32* monitor_faults);
void TC275SafetyModule_GetPerformanceMetrics(uint32* avg_decision_time, uint32* max_decision_time, uint32* confidence);
void TC275SafetyModule_ResetStatistics(void);

/* ISO 26262 Compliance */
boolean TC275SafetyModule_ValidateASILCompliance(void);
void TC275SafetyModule_PerformSafetyAudit(void);
uint8 TC275SafetyModule_GetSafetyIntegrityLevel(void);
void TC275SafetyModule_GenerateComplianceReport(char* buffer, uint16 buffer_size);

/* Diagnostic Functions */
void TC275SafetyModule_Diagnostics(void);
boolean TC275SafetyModule_IsSystemHealthy(void);
uint32 TC275SafetyModule_GetSystemStatusFlags(void);
void TC275SafetyModule_ClearFaults(void);

/* Real-time Integration */
void TC275SafetyModule_SetRealTimeCallback(void (*callback)(const SafetyAlert*));
void TC275SafetyModule_ProcessRealTimeAlert(const SafetyAlert* alert);
void TC275SafetyModule_UpdateRealTimeState(void);

/* Integration with Existing Safety System */
void TC275SafetyModule_IntegrateWithSafetySystem(void);
boolean TC275SafetyModule_ValidateIntegration(void);
void TC275SafetyModule_UpdateLegacySafetyState(void);

/* Utility Functions */
const char* TC275SafetyModule_GetVersionString(void);
uint32 TC275SafetyModule_GetVersionNumber(void);
const char* TC275SafetyModule_GetModuleStateString(void);
const char* TC275SafetyModule_GetSafetyLevelString(uint8 safety_level);

/* Task Functions (for RTOS integration) */
void TC275SafetyModule_TaskCallback(void);
uint32 TC275SafetyModule_GetTaskStackUsage(void);
uint32 TC275SafetyModule_GetTaskPriority(void);
void TC275SafetyModule_SetTaskPriority(uint32 priority);

#endif /* TC275_SAFETY_MODULE_H_ */