/**
 * @file SafetyMonitor.h
 * @brief Safety Monitoring and Alerting System
 * @author Enhanced OpenPilot Safety Team
 * @date 2024
 * 
 * This module implements comprehensive safety monitoring and alerting
 * following automotive safety standards and ISO 26262.
 */

#ifndef SAFETY_MONITOR_H_
#define SAFETY_MONITOR_H_

#include "Ifx_Types.h"
#include "SafetyComm.h"
#include "ExternalSafetyModule.h"
#include "safety.h"

/* ===========================================================================
 * SAFETY MONITORING DEFINITIONS
 * ===========================================================================*/

/* Safety Monitor States */
typedef enum {
    SAFETY_MONITOR_INIT         = 0x00,    /* Initialization state */
    SAFETY_MONITOR_SELF_TEST    = 0x01,    /* Self-test in progress */
    SAFETY_MONITOR_OPERATIONAL  = 0x02,    /* Normal operation */
    SAFETY_MONITOR_WARNING      = 0x03,    /* Warning state */
    SAFETY_MONITOR_FAULT        = 0x04,    /* Fault state */
    SAFETY_MONITOR_EMERGENCY    = 0x05,    /* Emergency state */
    SAFETY_MONITOR_SHUTDOWN     = 0x06     /* Shutdown state */
} SafetyMonitorState;

/* Safety Alert Levels */
typedef enum {
    SAFETY_ALERT_INFO           = 0x00,    /* Informational alert */
    SAFETY_ALERT_WARNING        = 0x01,    /* Warning alert */
    SAFETY_ALERT_CRITICAL       = 0x02,    /* Critical alert */
    SAFETY_ALERT_EMERGENCY      = 0x03     /* Emergency alert */
} SafetyAlertLevel;

/* Safety Monitor Categories */
typedef enum {
    SAFETY_MON_COMMUNICATION    = 0x00,    /* Communication monitoring */
    SAFETY_MON_SENSOR           = 0x01,    /* Sensor monitoring */
    SAFETY_MON_ACTUATOR         = 0x02,    /* Actuator monitoring */
    SAFETY_MON_DECISION         = 0x03,    /* Decision monitoring */
    SAFETY_MON_EXTERNAL         = 0x04,    /* External module monitoring */
    SAFETY_MON_TIMING           = 0x05,    /* Timing monitoring */
    SAFETY_MON_MEMORY           = 0x06,    /* Memory monitoring */
    SAFETY_MON_PERFORMANCE      = 0x07     /* Performance monitoring */
} SafetyMonitorCategory;

/* ===========================================================================
 * SAFETY ALERT STRUCTURES
 * ===========================================================================*/

/* Safety Alert Structure */
typedef struct {
    uint32  alert_id;           /* Unique alert identifier */
    uint8   alert_level;        /* Alert level (info, warning, critical, emergency) */
    uint8   category;           /* Monitor category */
    uint32  timestamp_ms;       /* Alert timestamp in milliseconds */
    uint32  fault_code;         /* Associated fault code */
    char    description[64];    /* Alert description */
    uint32  data[4];            /* Additional alert data */
} SafetyAlert;

/* Safety Alert Configuration */
typedef struct {
    boolean enabled;            /* Monitoring enabled */
    uint8   alert_level;        /* Default alert level */
    uint32  threshold_value;    /* Alert threshold */
    uint32  timeout_ms;         /* Alert timeout in ms */
    boolean auto_recovery;      /* Auto-recovery enabled */
    uint8   max_occurrences;    /* Maximum occurrences before escalation */
} SafetyAlertConfig;

/* ===========================================================================
 * SAFETY MONITORING THRESHOLDS
 * ===========================================================================*/

/* Communication Thresholds */
#define SAFETY_MON_COMM_TIMEOUT_MS          500     /* 500ms communication timeout */
#define SAFETY_MON_COMM_ERROR_THRESHOLD     10      /* 10 communication errors */
#define SAFETY_MON_COMM_RETRY_THRESHOLD     3       /* 3 retry attempts */

/* Sensor Thresholds */
#define SAFETY_MON_SENSOR_TIMEOUT_MS        100     /* 100ms sensor timeout */
#define SAFETY_MON_SENSOR_INVALID_THRESHOLD 5       /* 5 invalid readings */
#define SAFETY_MON_SENSOR_RANGE_THRESHOLD   10      /* 10 out-of-range readings */

/* Decision Thresholds */
#define SAFETY_MON_DECISION_TIMEOUT_MS      50      /* 50ms decision timeout */
#define SAFETY_MON_DECISION_ERROR_THRESHOLD 5       /* 5 decision errors */
#define SAFETY_MON_DECISION_CONFIDENCE_MIN  70      /* Minimum 70% confidence */

/* Timing Thresholds */
#define SAFETY_MON_TIMING_VARIANCE_MS       5       /* 5ms timing variance */
#define SAFETY_MON_TIMING_DEADLINE_MS       100     /* 100ms deadline */
#define SAFETY_MON_TIMING_JITTER_THRESHOLD  10      /* 10% jitter threshold */

/* Memory Thresholds */
#define SAFETY_MON_MEMORY_USAGE_THRESHOLD   90      /* 90% memory usage */
#define SAFETY_MON_MEMORY_CORRUPTION_CHECK  TRUE    /* Enable memory corruption check */
#define SAFETY_MON_MEMORY_LEAK_THRESHOLD    100     /* 100 bytes leak threshold */

/* Performance Thresholds */
#define SAFETY_MON_CPU_USAGE_THRESHOLD      80      /* 80% CPU usage */
#define SAFETY_MON_TASK_OVERRUN_THRESHOLD   3       /* 3 task overruns */
#define SAFETY_MON_RESPONSE_TIME_MS         10      /* 10ms response time */

/* ===========================================================================
 * SAFETY MONITOR CONFIGURATION
 * ===========================================================================*/

typedef struct {
    /* Communication monitoring */
    SafetyAlertConfig comm_timeout;
    SafetyAlertConfig comm_errors;
    SafetyAlertConfig protocol_errors;
    SafetyAlertConfig crc_errors;
    
    /* Sensor monitoring */
    SafetyAlertConfig sensor_timeout;
    SafetyAlertConfig sensor_invalid;
    SafetyAlertConfig sensor_range;
    SafetyAlertConfig sensor_calibration;
    
    /* Decision monitoring */
    SafetyAlertConfig decision_timeout;
    SafetyAlertConfig decision_errors;
    SafetyAlertConfig decision_confidence;
    SafetyAlertConfig decision_disagreement;
    
    /* External module monitoring */
    SafetyAlertConfig external_timeout;
    SafetyAlertConfig external_fault;
    SafetyAlertConfig external_degraded;
    SafetyAlertConfig external_disagreement;
    
    /* Timing monitoring */
    SafetyAlertConfig timing_variance;
    SafetyAlertConfig timing_deadline;
    SafetyAlertConfig timing_jitter;
    SafetyAlertConfig task_overrun;
    
    /* Memory monitoring */
    SafetyAlertConfig memory_usage;
    SafetyAlertConfig memory_corruption;
    SafetyAlertConfig memory_leak;
    
    /* Performance monitoring */
    SafetyAlertConfig cpu_usage;
    SafetyAlertConfig response_time;
    SafetyAlertConfig throughput;
} SafetyMonitorConfig;

/* ===========================================================================
 * SAFETY MONITOR STATE
 * ===========================================================================*/

typedef struct {
    /* Monitor state */
    SafetyMonitorState state;
    boolean initialized;
    uint32 start_time_ms;
    uint32 last_update_ms;
    
    /* Configuration */
    SafetyMonitorConfig config;
    
    /* Alert management */
    SafetyAlert active_alerts[32];
    uint8 alert_count;
    uint32 next_alert_id;
    
    /* Statistics */
    uint32 total_alerts;
    uint32 info_alerts;
    uint32 warning_alerts;
    uint32 critical_alerts;
    uint32 emergency_alerts;
    uint32 recovered_alerts;
    
    /* Fault counters */
    uint32 comm_faults;
    uint32 sensor_faults;
    uint32 decision_faults;
    uint32 external_faults;
    uint32 timing_faults;
    uint32 memory_faults;
    uint32 performance_faults;
    
    /* Performance metrics */
    uint32 min_response_time_ms;
    uint32 max_response_time_ms;
    uint32 avg_response_time_ms;
    uint32 cpu_usage_percent;
    uint32 memory_usage_percent;
} SafetyMonitorState;

/* ===========================================================================
 * SAFETY ALERT CODES
 * ===========================================================================*/

/* Communication Alert Codes */
#define SAFETY_ALERT_COMM_TIMEOUT       0x0001
#define SAFETY_ALERT_COMM_ERROR         0x0002
#define SAFETY_ALERT_PROTOCOL_ERROR     0x0003
#define SAFETY_ALERT_CRC_ERROR          0x0004
#define SAFETY_ALERT_SEQUENCE_ERROR     0x0005

/* Sensor Alert Codes */
#define SAFETY_ALERT_SENSOR_TIMEOUT     0x0101
#define SAFETY_ALERT_SENSOR_INVALID     0x0102
#define SAFETY_ALERT_SENSOR_RANGE       0x0103
#define SAFETY_ALERT_SENSOR_CALIBRATION 0x0104

/* Decision Alert Codes */
#define SAFETY_ALERT_DECISION_TIMEOUT   0x0201
#define SAFETY_ALERT_DECISION_ERROR     0x0202
#define SAFETY_ALERT_LOW_CONFIDENCE     0x0203
#define SAFETY_ALERT_DISAGREEMENT       0x0204

/* External Module Alert Codes */
#define SAFETY_ALERT_EXTERNAL_TIMEOUT   0x0301
#define SAFETY_ALERT_EXTERNAL_FAULT     0x0302
#define SAFETY_ALERT_EXTERNAL_DEGRADED  0x0303
#define SAFETY_ALERT_EXTERNAL_DISAGREE  0x0304

/* Timing Alert Codes */
#define SAFETY_ALERT_TIMING_VARIANCE    0x0401
#define SAFETY_ALERT_TIMING_DEADLINE    0x0402
#define SAFETY_ALERT_TIMING_JITTER      0x0403
#define SAFETY_ALERT_TASK_OVERRUN       0x0404

/* Memory Alert Codes */
#define SAFETY_ALERT_MEMORY_USAGE       0x0501
#define SAFETY_ALERT_MEMORY_CORRUPTION  0x0502
#define SAFETY_ALERT_MEMORY_LEAK        0x0503

/* Performance Alert Codes */
#define SAFETY_ALERT_CPU_USAGE          0x0601
#define SAFETY_ALERT_RESPONSE_TIME      0x0602
#define SAFETY_ALERT_THROUGHPUT         0x0603

/* ===========================================================================
 * FUNCTION PROTOTYPES
 * ===========================================================================*/

/* Initialization and Configuration */
void SafetyMonitor_Init(void);
void SafetyMonitor_Deinit(void);
boolean SafetyMonitor_IsInitialized(void);
void SafetyMonitor_SetConfig(const SafetyMonitorConfig* config);
void SafetyMonitor_GetConfig(SafetyMonitorConfig* config);

/* Monitor Control */
void SafetyMonitor_Start(void);
void SafetyMonitor_Stop(void);
boolean SafetyMonitor_IsRunning(void);
void SafetyMonitor_Reset(void);

/* Alert Management */
uint32 SafetyMonitor_RaiseAlert(uint8 category, uint32 fault_code, uint8 alert_level, const char* description);
void SafetyMonitor_ClearAlert(uint32 alert_id);
void SafetyMonitor_ClearAllAlerts(void);
boolean SafetyMonitor_IsAlertActive(uint32 alert_id);
SafetyAlert* SafetyMonitor_GetAlert(uint32 alert_id);
uint8 SafetyMonitor_GetActiveAlertCount(void);

/* Monitoring Functions */
void SafetyMonitor_CheckCommunication(void);
void SafetyMonitor_CheckSensors(void);
void SafetyMonitor_CheckDecisions(void);
void SafetyMonitor_CheckExternalModule(void);
void SafetyMonitor_CheckTiming(void);
void SafetyMonitor_CheckMemory(void);
void SafetyMonitor_CheckPerformance(void);
void SafetyMonitor_UpdateAll(void);

/* Alert Processing */
void SafetyMonitor_ProcessAlert(const SafetyAlert* alert);
void SafetyMonitor_HandleAlert(uint32 alert_id);
void SafetyMonitor_EscalateAlert(uint32 alert_id);
void SafetyMonitor_RecoverAlert(uint32 alert_id);

/* Emergency Functions */
void SafetyMonitor_TriggerEmergency(uint32 alert_id);
boolean SafetyMonitor_IsEmergencyActive(void);
void SafetyMonitor_ResetEmergency(void);

/* Statistics and Reporting */
void SafetyMonitor_GetStatistics(uint32* total_alerts, uint32* by_level, uint32* by_category);
void SafetyMonitor_GetFaultCounters(uint32* comm_faults, uint32* sensor_faults, uint32* decision_faults, 
                                   uint32* external_faults, uint32* timing_faults, uint32* memory_faults, uint32* performance_faults);
void SafetyMonitor_GetPerformanceMetrics(uint32* min_response_time, uint32* max_response_time, uint32* avg_response_time, 
                                        uint32* cpu_usage, uint32* memory_usage);
void SafetyMonitor_ResetStatistics(void);

/* Configuration Functions */
void SafetyMonitor_SetAlertConfig(uint8 category, uint32 fault_code, const SafetyAlertConfig* config);
void SafetyMonitor_GetAlertConfig(uint8 category, uint32 fault_code, SafetyAlertConfig* config);
void SafetyMonitor_SetCategoryEnabled(uint8 category, boolean enabled);
boolean SafetyMonitor_IsCategoryEnabled(uint8 category);

/* Utility Functions */
const char* SafetyMonitor_GetAlertLevelString(uint8 alert_level);
const char* SafetyMonitor_GetCategoryString(uint8 category);
const char* SafetyMonitor_GetFaultCodeString(uint32 fault_code);
uint8 SafetyMonitor_CalculateAlertLevel(uint8 category, uint32 fault_code, uint32 value);
boolean SafetyMonitor_ShouldEscalate(uint32 alert_id);

/* Logging and Reporting */
void SafetyMonitor_LogAlert(const SafetyAlert* alert);
void SafetyMonitor_GenerateReport(char* buffer, uint16 buffer_size);
void SafetyMonitor_SaveFaultLog(void);
void SafetyMonitor_LoadFaultLog(void);

/* ISO 26262 Compliance */
void SafetyMonitor_PerformSafetyAudit(void);
boolean SafetyMonitor_ValidateCompliance(void);
uint8 SafetyMonitor_GetSafetyIntegrityLevel(void);
void SafetyMonitor_UpdateSafetyMetrics(void);

/* Real-time Monitoring */
void SafetyMonitor_StartRealTimeMonitoring(void);
void SafetyMonitor_StopRealTimeMonitoring(void);
boolean SafetyMonitor_IsRealTimeMonitoring(void);
void SafetyMonitor_SetRealTimeCallback(void (*callback)(const SafetyAlert*));

#endif /* SAFETY_MONITOR_H_ */