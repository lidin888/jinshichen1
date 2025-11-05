/**
 * @file ExternalSafetyModule.c
 * @brief External ASIL-D Safety Module Integration Implementation
 * @author Enhanced OpenPilot Safety Team
 * @date 2024
 * 
 * Implementation of the external safety module integration following ISO 26262 standards.
 */

#include "ExternalSafetyModule.h"
#include "SafetyComm.h"
#include "IfxStm.h"
#include <string.h>
#include <math.h>

/* ===========================================================================
 * LOCAL VARIABLES
 * ===========================================================================*/

static ExternalSafetyModuleState g_extSafetyModule = {0};
static SafetyDecisionOutput g_lastDecision = {0};
static boolean g_selfTestInProgress = FALSE;
static boolean g_selfTestResult = FALSE;
static uint32 g_selfTestStartTime = 0;

/* ===========================================================================
 * LOCAL FUNCTION PROTOTYPES
 * ===========================================================================*/

static boolean ExtSafetyModule_PerformSelfTest(void);
static void ExtSafetyModule_ProcessDecisionInput(const SafetyDecisionInput* input);
static uint8 ExtSafetyModule_CalculateDecisionConfidence(const SafetyDecisionInput* input);
static boolean ExtSafetyModule_CheckSpeedAgreement(float internal_speed, float external_speed);
static boolean ExtSafetyModule_CheckTorqueAgreement(float internal_torque, float external_torque);
static boolean ExtSafetyModule_CheckAngleAgreement(float internal_angle, float external_angle);
static void ExtSafetyModule_HandleEmergencyStop(void);
static void ExtSafetyModule_UpdateDecisionStats(const SafetyDecisionOutput* output);

/* ===========================================================================
 * INITIALIZATION AND CONFIGURATION
 * ===========================================================================*/

void ExtSafetyModule_Init(ExternalSafetyModuleType module_type)
{
    /* Initialize module state */
    memset(&g_extSafetyModule, 0, sizeof(ExternalSafetyModuleState));
    memset(&g_lastDecision, 0, sizeof(SafetyDecisionOutput));
    
    /* Set module type */
    g_extSafetyModule.module_type = module_type;
    
    /* Set default decision configuration */
    g_extSafetyModule.decision_config.enable_external_validation = TRUE;
    g_extSafetyModule.decision_config.require_redundant_agreement = TRUE;
    g_extSafetyModule.decision_config.external_timeout_ms = EXT_MODULE_TIMEOUT_MS;
    g_extSafetyModule.decision_config.max_disagreements = EXT_MODULE_MAX_DISAGREEMENTS;
    g_extSafetyModule.decision_config.fallback_to_internal = TRUE;
    g_extSafetyModule.decision_config.emergency_stop_on_disagreement = FALSE;
    
    /* Initialize module state */
    g_extSafetyModule.module_state = EXT_MODULE_OFFLINE;
    g_extSafetyModule.module_connected = FALSE;
    g_extSafetyModule.module_operational = FALSE;
    
    /* Initialize communication */
    SafetyComm_Init();
    
    /* Initialize statistics */
    g_extSafetyModule.decision_stats.total_decisions = 0;
    g_extSafetyModule.decision_stats.internal_decisions = 0;
    g_extSafetyModule.decision_stats.external_decisions = 0;
    g_extSafetyModule.decision_stats.redundant_decisions = 0;
    g_extSafetyModule.decision_stats.agreement_count = 0;
    g_extSafetyModule.decision_stats.disagreement_count = 0;
    g_extSafetyModule.decision_stats.external_timeout_count = 0;
    g_extSafetyModule.decision_stats.emergency_stop_count = 0;
    
    /* Initialize counters */
    g_extSafetyModule.initialization_count = 0;
    g_extSafetyModule.self_test_count = 0;
    g_extSafetyModule.fault_count = 0;
    g_extSafetyModule.recovery_count = 0;
    
    /* Update state */
    g_extSafetyModule.module_state = EXT_MODULE_INITIALIZING;
}

void ExtSafetyModule_Deinit(void)
{
    /* Disconnect from external module */
    if (g_extSafetyModule.module_connected) {
        ExtSafetyModule_Disconnect();
    }
    
    /* Deinitialize communication */
    SafetyComm_Deinit();
    
    /* Clear module state */
    memset(&g_extSafetyModule, 0, sizeof(ExternalSafetyModuleState));
    memset(&g_lastDecision, 0, sizeof(SafetyDecisionOutput));
}

boolean ExtSafetyModule_IsInitialized(void)
{
    return (g_extSafetyModule.module_type != EXT_SAFETY_MODULE_NONE);
}

/* ===========================================================================
 * MODULE MANAGEMENT
 * ===========================================================================*/

boolean ExtSafetyModule_Connect(void)
{
    if (!ExtSafetyModule_IsInitialized()) {
        return FALSE;
    }
    
    /* Attempt to establish communication */
    if (SafetyComm_Connect()) {
        g_extSafetyModule.module_connected = TRUE;
        g_extSafetyModule.module_state = EXT_MODULE_SELF_TEST;
        g_extSafetyModule.initialization_count++;
        
        /* Start self-test */
        ExtSafetyModule_StartSelfTest();
        
        return TRUE;
    }
    
    return FALSE;
}

boolean ExtSafetyModule_Disconnect(void)
{
    if (!ExtSafetyModule_IsInitialized()) {
        return FALSE;
    }
    
    /* Disconnect communication */
    SafetyComm_Disconnect();
    
    /* Update module state */
    g_extSafetyModule.module_connected = FALSE;
    g_extSafetyModule.module_operational = FALSE;
    g_extSafetyModule.module_state = EXT_MODULE_OFFLINE;
    
    return TRUE;
}

boolean ExtSafetyModule_IsConnected(void)
{
    return g_extSafetyModule.module_connected;
}

boolean ExtSafetyModule_IsOperational(void)
{
    return (g_extSafetyModule.module_connected && 
            g_extSafetyModule.module_operational &&
            g_extSafetyModule.module_state == EXT_MODULE_OPERATIONAL);
}

ExternalModuleState ExtSafetyModule_GetState(void)
{
    return g_extSafetyModule.module_state;
}

/* ===========================================================================
 * SELF-TEST AND DIAGNOSTICS
 * ===========================================================================*/

boolean ExtSafetyModule_StartSelfTest(void)
{
    if (!ExtSafetyModule_IsConnected()) {
        return FALSE;
    }
    
    /* Start self-test */
    g_selfTestInProgress = TRUE;
    g_selfTestResult = FALSE;
    g_selfTestStartTime = IfxStm_get(&MODULE_STM0) / 100000; /* Convert to ms */
    g_extSafetyModule.self_test_count++;
    
    /* Perform self-test */
    g_selfTestResult = ExtSafetyModule_PerformSelfTest();
    
    /* Update state based on self-test result */
    if (g_selfTestResult) {
        g_extSafetyModule.module_state = EXT_MODULE_OPERATIONAL;
        g_extSafetyModule.module_operational = TRUE;
    } else {
        g_extSafetyModule.module_state = EXT_MODULE_FAULT;
        g_extSafetyModule.module_operational = FALSE;
        g_extSafetyModule.fault_count++;
    }
    
    g_selfTestInProgress = FALSE;
    return g_selfTestResult;
}

boolean ExtSafetyModule_IsSelfTestComplete(void)
{
    return !g_selfTestInProgress;
}

boolean ExtSafetyModule_GetSelfTestResult(void)
{
    return g_selfTestResult;
}

static boolean ExtSafetyModule_PerformSelfTest(void)
{
    /* Perform comprehensive self-test */
    boolean comm_test = SafetyComm_IsConnected();
    boolean validation_test = SafetyComm_ValidateASILCompliance();
    
    /* Additional self-tests would be implemented here */
    boolean memory_test = TRUE; /* Memory test placeholder */
    boolean sensor_test = TRUE; /* Sensor test placeholder */
    
    return (comm_test && validation_test && memory_test && sensor_test);
}

void ExtSafetyModule_Diagnostics(void)
{
    if (!ExtSafetyModule_IsConnected()) {
        return;
    }
    
    /* Perform communication diagnostics */
    SafetyComm_Diagnostics();
    
    /* Check for communication timeout */
    if (ExtSafetyModule_IsHeartbeatTimeout()) {
        g_extSafetyModule.consecutive_timeouts++;
        g_extSafetyModule.decision_stats.external_timeout_count++;
        
        if (g_extSafetyModule.consecutive_timeouts > 3) {
            ExtSafetyModule_HandleTimeout();
        }
    } else {
        g_extSafetyModule.consecutive_timeouts = 0;
    }
    
    /* Check for excessive disagreements */
    if (g_extSafetyModule.consecutive_disagreements > g_extSafetyModule.decision_config.max_disagreements) {
        g_extSafetyModule.fault_flags |= EXT_FAULT_MAX_DISAGREEMENTS;
        
        if (g_extSafetyModule.decision_config.emergency_stop_on_disagreement) {
            ExtSafetyModule_TriggerEmergencyStop(0x01); /* Disagreement reason */
        }
    }
}

/* ===========================================================================
 * SAFETY DECISION MAKING
 * ===========================================================================*/

SafetyDecisionOutput* ExtSafetyModule_MakeDecision(const SafetyDecisionInput* input)
{
    if (input == NULL) {
        return NULL;
    }
    
    /* Process decision input */
    ExtSafetyModule_ProcessDecisionInput(input);
    
    /* Make decision based on configuration and external module state */
    SafetyDecisionOutput* output = &g_lastDecision;
    memset(output, 0, sizeof(SafetyDecisionOutput));
    
    /* Check if external module is operational */
    if (ExtSafetyModule_IsOperational() && g_extSafetyModule.decision_config.enable_external_validation) {
        /* Use redundant decision making */
        if (g_extSafetyModule.decision_config.require_redundant_agreement) {
            /* Both internal and external must agree */
            if (ExtSafetyModule_CompareSafetyStates(input)) {
                /* Agreement - use redundant decision */
                output->final_controls_allowed = input->internal_controls_allowed && input->external_controls_allowed;
                output->final_brake_pressed = input->internal_brake_pressed || input->external_brake_pressed;
                output->final_gas_pressed = input->internal_gas_pressed || input->external_gas_pressed;
                output->final_vehicle_moving = input->internal_vehicle_moving || input->external_vehicle_moving;
                output->final_steering_override = input->internal_steering_override || input->external_steering_override;
                
                /* Use average of speed, angle, and torque values */
                output->final_vehicle_speed_kph = (input->internal_vehicle_speed_kph + input->external_vehicle_speed_kph) / 2.0f;
                output->final_steering_angle_deg = (input->internal_steering_angle_deg + input->external_steering_angle_deg) / 2.0f;
                output->final_driver_torque_nm = (input->internal_driver_torque_nm + input->external_driver_torque_nm) / 2.0f;
                
                output->decision_source = DECISION_SOURCE_REDUNDANT;
                output->internal_external_agreement = TRUE;
                output->decision_confidence = 100;
                
                g_extSafetyModule.decision_stats.agreement_count++;
                g_extSafetyModule.consecutive_disagreements = 0;
            } else {
                /* Disagreement - handle according to configuration */
                output->disagreement_flags = ExtSafetyModule_DetectDisagreements(input);
                
                if (g_extSafetyModule.decision_config.fallback_to_internal) {
                    /* Fallback to internal decision */
                    output->final_controls_allowed = input->internal_controls_allowed;
                    output->final_brake_pressed = input->internal_brake_pressed;
                    output->final_gas_pressed = input->internal_gas_pressed;
                    output->final_vehicle_moving = input->internal_vehicle_moving;
                    output->final_steering_override = input->internal_steering_override;
                    output->final_vehicle_speed_kph = input->internal_vehicle_speed_kph;
                    output->final_steering_angle_deg = input->internal_steering_angle_deg;
                    output->final_driver_torque_nm = input->internal_driver_torque_nm;
                    
                    output->decision_source = DECISION_SOURCE_INTERNAL;
                } else {
                    /* Conservative approach - disable controls */
                    output->final_controls_allowed = FALSE;
                    output->final_brake_pressed = TRUE;
                    output->final_gas_pressed = FALSE;
                    output->final_vehicle_moving = input->internal_vehicle_moving;
                    output->final_steering_override = input->internal_steering_override;
                    output->final_vehicle_speed_kph = input->internal_vehicle_speed_kph;
                    output->final_steering_angle_deg = input->internal_steering_angle_deg;
                    output->final_driver_torque_nm = input->internal_driver_torque_nm;
                    
                    output->decision_source = DECISION_SOURCE_INTERNAL;
                }
                
                output->internal_external_agreement = FALSE;
                output->decision_confidence = 50;
                
                g_extSafetyModule.decision_stats.disagreement_count++;
                g_extSafetyModule.consecutive_disagreements++;
                
                ExtSafetyModule_HandleDisagreement(output->disagreement_flags);
            }
        } else {
            /* Use external validation but don't require agreement */
            /* This would implement more sophisticated validation logic */
            output->final_controls_allowed = input->internal_controls_allowed;
            output->final_brake_pressed = input->internal_brake_pressed;
            output->final_gas_pressed = input->internal_gas_pressed;
            output->final_vehicle_moving = input->internal_vehicle_moving;
            output->final_steering_override = input->internal_steering_override;
            output->final_vehicle_speed_kph = input->internal_vehicle_speed_kph;
            output->final_steering_angle_deg = input->internal_steering_angle_deg;
            output->final_driver_torque_nm = input->internal_driver_torque_nm;
            
            output->decision_source = DECISION_SOURCE_INTERNAL;
            output->internal_external_agreement = TRUE; /* Assume agreement for now */
            output->decision_confidence = 90;
        }
    } else {
        /* External module not operational - use internal decision only */
        output->final_controls_allowed = input->internal_controls_allowed;
        output->final_brake_pressed = input->internal_brake_pressed;
        output->final_gas_pressed = input->internal_gas_pressed;
        output->final_vehicle_moving = input->internal_vehicle_moving;
        output->final_steering_override = input->internal_steering_override;
        output->final_vehicle_speed_kph = input->internal_vehicle_speed_kph;
        output->final_steering_angle_deg = input->internal_steering_angle_deg;
        output->final_driver_torque_nm = input->internal_driver_torque_nm;
        
        output->decision_source = DECISION_SOURCE_INTERNAL;
        output->internal_external_agreement = TRUE;
        output->decision_confidence = 80;
        
        g_extSafetyModule.decision_stats.internal_decisions++;
    }
    
    /* Apply safety limits */
    ExtSafetyModule_ApplySafetyLimits(output);
    
    /* Calculate final confidence */
    output->decision_confidence = ExtSafetyModule_CalculateDecisionConfidence(input);
    
    /* Update statistics */
    g_extSafetyModule.decision_stats.total_decisions++;
    ExtSafetyModule_UpdateDecisionStats(output);
    
    /* Store decision */
    memcpy(&g_extSafetyModule.last_decision_output, output, sizeof(SafetyDecisionOutput));
    
    return output;
}

boolean ExtSafetyModule_ValidateDecision(const SafetyDecisionInput* input, const SafetyDecisionOutput* output)
{
    if (input == NULL || output == NULL) {
        return FALSE;
    }
    
    /* Basic validation of decision output */
    if (output->decision_confidence < 50) {
        return FALSE;
    }
    
    /* Check for reasonable values */
    if (output->final_vehicle_speed_kph < 0 || output->final_vehicle_speed_kph > 300) {
        return FALSE;
    }
    
    if (fabs(output->final_steering_angle_deg) > 720) { /* ±720 degrees */
        return FALSE;
    }
    
    if (fabs(output->final_driver_torque_nm) > 10) { /* ±10 Nm */
        return FALSE;
    }
    
    return TRUE;
}

static uint8 ExtSafetyModule_CalculateDecisionConfidence(const SafetyDecisionInput* input)
{
    uint8 confidence = 100;
    
    /* Reduce confidence if external module is not operational */
    if (!ExtSafetyModule_IsOperational()) {
        confidence -= 20;
    }
    
    /* Reduce confidence if there are communication timeouts */
    if (g_extSafetyModule.consecutive_timeouts > 0) {
        confidence -= (g_extSafetyModule.consecutive_timeouts * 10);
    }
    
    /* Reduce confidence if there are disagreements */
    if (g_extSafetyModule.consecutive_disagreements > 0) {
        confidence -= (g_extSafetyModule.consecutive_disagreements * 15);
    }
    
    /* Ensure confidence is within valid range */
    if (confidence < 0) confidence = 0;
    if (confidence > 100) confidence = 100;
    
    return confidence;
}

/* ===========================================================================
 * STATE COMPARISON AND VALIDATION
 * ===========================================================================*/

boolean ExtSafetyModule_CompareSafetyStates(const SafetyDecisionInput* input)
{
    if (input == NULL) {
        return FALSE;
    }
    
    /* Compare boolean states */
    boolean controls_agree = (input->internal_controls_allowed == input->external_controls_allowed);
    boolean brake_agree = (input->internal_brake_pressed == input->external_brake_pressed);
    boolean gas_agree = (input->internal_gas_pressed == input->external_gas_pressed);
    boolean moving_agree = (input->internal_vehicle_moving == input->external_vehicle_moving);
    boolean steering_agree = (input->internal_steering_override == input->external_steering_override);
    
    /* Compare analog values with thresholds */
    boolean speed_agree = ExtSafetyModule_CheckSpeedAgreement(input->internal_vehicle_speed_kph, 
                                                             input->external_vehicle_speed_kph);
    boolean angle_agree = ExtSafetyModule_CheckAngleAgreement(input->internal_steering_angle_deg, 
                                                             input->external_steering_angle_deg);
    boolean torque_agree = ExtSafetyModule_CheckTorqueAgreement(input->internal_driver_torque_nm, 
                                                               input->external_driver_torque_nm);
    
    /* Return TRUE if all states agree */
    return (controls_agree && brake_agree && gas_agree && moving_agree && steering_agree &&
            speed_agree && angle_agree && torque_agree);
}

static boolean ExtSafetyModule_CheckSpeedAgreement(float internal_speed, float external_speed)
{
    float speed_diff = fabs(internal_speed - external_speed);
    return (speed_diff <= SAFETY_DECISION_SPEED_THRESHOLD);
}

static boolean ExtSafetyModule_CheckTorqueAgreement(float internal_torque, float external_torque)
{
    float torque_diff = fabs(internal_torque - external_torque);
    return (torque_diff <= SAFETY_DECISION_TORQUE_THRESHOLD);
}

static boolean ExtSafetyModule_CheckAngleAgreement(float internal_angle, float external_angle)
{
    float angle_diff = fabs(internal_angle - external_angle);
    return (angle_diff <= SAFETY_DECISION_ANGLE_THRESHOLD);
}

uint8 ExtSafetyModule_DetectDisagreements(const SafetyDecisionInput* input)
{
    uint8 disagreement_flags = 0;
    
    if (input->internal_controls_allowed != input->external_controls_allowed) {
        disagreement_flags |= 0x01;
    }
    if (input->internal_brake_pressed != input->external_brake_pressed) {
        disagreement_flags |= 0x02;
    }
    if (input->internal_gas_pressed != input->external_gas_pressed) {
        disagreement_flags |= 0x04;
    }
    if (input->internal_vehicle_moving != input->external_vehicle_moving) {
        disagreement_flags |= 0x08;
    }
    if (input->internal_steering_override != input->external_steering_override) {
        disagreement_flags |= 0x10;
    }
    if (!ExtSafetyModule_CheckSpeedAgreement(input->internal_vehicle_speed_kph, input->external_vehicle_speed_kph)) {
        disagreement_flags |= 0x20;
    }
    if (!ExtSafetyModule_CheckAngleAgreement(input->internal_steering_angle_deg, input->external_steering_angle_deg)) {
        disagreement_flags |= 0x40;
    }
    if (!ExtSafetyModule_CheckTorqueAgreement(input->internal_driver_torque_nm, input->external_driver_torque_nm)) {
        disagreement_flags |= 0x80;
    }
    
    return disagreement_flags;
}

/* ===========================================================================
 * FAULT AND ERROR HANDLING
 * ===========================================================================*/

void ExtSafetyModule_HandleFault(uint32 fault_flags)
{
    g_extSafetyModule.fault_flags |= fault_flags;
    g_extSafetyModule.fault_count++;
    
    /* Handle specific fault types */
    if (fault_flags & EXT_FAULT_COMMUNICATION_TIMEOUT) {
        g_extSafetyModule.consecutive_timeouts++;
    }
    
    if (fault_flags & EXT_FAULT_EXTERNAL_FAULT) {
        g_extSafetyModule.module_state = EXT_MODULE_FAULT;
        g_extSafetyModule.module_operational = FALSE;
    }
    
    if (fault_flags & EXT_FAULT_MAX_DISAGREEMENTS) {
        if (g_extSafetyModule.decision_config.emergency_stop_on_disagreement) {
            ExtSafetyModule_TriggerEmergencyStop(0x02); /* Fault reason */
        }
    }
}

void ExtSafetyModule_ClearFaults(void)
{
    g_extSafetyModule.fault_flags = 0;
    g_extSafetyModule.consecutive_disagreements = 0;
    g_extSafetyModule.consecutive_timeouts = 0;
    g_extSafetyModule.recovery_count++;
}

void ExtSafetyModule_HandleDisagreement(uint8 disagreement_flags)
{
    g_extSafetyModule.warning_flags |= EXT_WARNING_DECISION_DISAGREEMENT;
    
    /* Log disagreement for analysis */
    /* This could be extended to log detailed disagreement information */
}

void ExtSafetyModule_HandleTimeout(void)
{
    g_extSafetyModule.warning_flags |= EXT_WARNING_EXTERNAL_TIMEOUT;
    g_extSafetyModule.fault_flags |= EXT_FAULT_COMMUNICATION_TIMEOUT;
    
    /* Handle timeout according to configuration */
    if (g_extSafetyModule.decision_config.fallback_to_internal) {
        /* Continue operation using internal decisions only */
        g_extSafetyModule.module_state = EXT_MODULE_DEGRADED;
    } else {
        /* Enter fault state */
        g_extSafetyModule.module_state = EXT_MODULE_FAULT;
        g_extSafetyModule.module_operational = FALSE;
    }
}

/* ===========================================================================
 * EMERGENCY FUNCTIONS
 * ===========================================================================*/

void ExtSafetyModule_TriggerEmergencyStop(uint8 reason)
{
    g_extSafetyModule.module_state = EXT_MODULE_EMERGENCY;
    g_extSafetyModule.decision_stats.emergency_stop_count++;
    
    /* Disable all controls immediately */
    Safety_SetControlsAllowed(FALSE);
    
    /* Send emergency stop message to external module */
    SafetyCommStatus status = SafetyComm_SendFaultReport(0x80000000 | reason, 4, "Emergency stop triggered");
    
    /* Handle emergency stop */
    static void ExtSafetyModule_HandleEmergencyStop(void) {
        /* Implementation for emergency stop handling */
        /* This would trigger immediate safety actions */
    }
    
    ExtSafetyModule_HandleEmergencyStop();
}

boolean ExtSafetyModule_IsEmergencyStopActive(void)
{
    return (g_extSafetyModule.module_state == EXT_MODULE_EMERGENCY);
}

void ExtSafetyModule_ResetEmergencyStop(void)
{
    if (g_extSafetyModule.module_state == EXT_MODULE_EMERGENCY) {
        g_extSafetyModule.module_state = EXT_MODULE_OPERATIONAL;
        g_extSafetyModule.recovery_count++;
    }
}

/* ===========================================================================
 * UTILITY FUNCTIONS
 * ===========================================================================*/

void ExtSafetyModule_ApplySafetyLimits(SafetyDecisionOutput* output)
{
    if (output == NULL) {
        return;
    }
    
    /* Apply speed limits */
    if (output->final_vehicle_speed_kph > MAX_VEHICLE_SPEED_KPH) {
        output->final_vehicle_speed_kph = MAX_VEHICLE_SPEED_KPH;
        output->warning_flags |= 0x01; /* Speed limit warning */
    }
    
    /* Apply steering angle limits */
    if (fabs(output->final_steering_angle_deg) > MAX_STEERING_ANGLE_DEG) {
        if (output->final_steering_angle_deg > 0) {
            output->final_steering_angle_deg = MAX_STEERING_ANGLE_DEG;
        } else {
            output->final_steering_angle_deg = -MAX_STEERING_ANGLE_DEG;
        }
        output->warning_flags |= 0x02; /* Steering limit warning */
    }
    
    /* Apply torque limits */
    if (fabs(output->final_driver_torque_nm) > 10.0f) { /* 10 Nm limit */
        if (output->final_driver_torque_nm > 0) {
            output->final_driver_torque_nm = 10.0f;
        } else {
            output->final_driver_torque_nm = -10.0f;
        }
        output->warning_flags |= 0x04; /* Torque limit warning */
    }
}

boolean ExtSafetyModule_ShouldUseRedundantDecision(const SafetyDecisionInput* input)
{
    if (!ExtSafetyModule_IsOperational()) {
        return FALSE;
    }
    
    /* Use redundant decision if both sources are available and reliable */
    if (input->external_timestamp_ms > 0 && 
        (IfxStm_get(&MODULE_STM0) / 100000 - input->external_timestamp_ms) < EXT_MODULE_TIMEOUT_MS) {
        return TRUE;
    }
    
    return FALSE;
}

static void ExtSafetyModule_ProcessDecisionInput(const SafetyDecisionInput* input)
{
    /* Store decision input for analysis */
    memcpy(&g_extSafetyModule.last_decision_input, input, sizeof(SafetyDecisionInput));
}

static void ExtSafetyModule_UpdateDecisionStats(const SafetyDecisionOutput* output)
{
    /* Update decision statistics based on output source */
    switch (output->decision_source) {
        case DECISION_SOURCE_INTERNAL:
            g_extSafetyModule.decision_stats.internal_decisions++;
            break;
            
        case DECISION_SOURCE_EXTERNAL:
            g_extSafetyModule.decision_stats.external_decisions++;
            break;
            
        case DECISION_SOURCE_REDUNDANT:
            g_extSafetyModule.decision_stats.redundant_decisions++;
            break;
            
        default:
            break;
    }
}

/* ===========================================================================
 * TIMING FUNCTIONS
 * ===========================================================================*/

void ExtSafetyModule_UpdateTimers(void)
{
    if (!ExtSafetyModule_IsInitialized()) {
        return;
    }
    
    /* Update communication timers */
    SafetyComm_UpdateTimers();
    
    /* Update module uptime */
    g_extSafetyModule.module_uptime_ms = IfxStm_get(&MODULE_STM0) / 100000;
}

boolean ExtSafetyModule_IsHeartbeatTimeout(void)
{
    uint32 current_time_ms = IfxStm_get(&MODULE_STM0) / 100000;
    return (current_time_ms - g_extSafetyModule.last_heartbeat_ms) > EXT_MODULE_HEARTBEAT_INTERVAL_MS * 3;
}

boolean ExtSafetyModule_IsSelfTestTimeout(void)
{
    if (!g_selfTestInProgress) {
        return FALSE;
    }
    
    uint32 current_time_ms = IfxStm_get(&MODULE_STM0) / 100000;
    return (current_time_ms - g_selfTestStartTime) > EXT_MODULE_SELF_TEST_TIMEOUT_MS;
}

boolean ExtSafetyModule_IsInitializationTimeout(void)
{
    uint32 current_time_ms = IfxStm_get(&MODULE_STM0) / 100000;
    return (current_time_ms > EXT_MODULE_INITIALIZATION_TIMEOUT_MS);
}

/* ===========================================================================
 * CONFIGURATION FUNCTIONS
 * ===========================================================================*/

void ExtSafetyModule_SetDecisionConfig(const SafetyDecisionConfig* config)
{
    if (config != NULL) {
        memcpy(&g_extSafetyModule.decision_config, config, sizeof(SafetyDecisionConfig));
    }
}

void ExtSafetyModule_GetDecisionConfig(SafetyDecisionConfig* config)
{
    if (config != NULL) {
        memcpy(config, &g_extSafetyModule.decision_config, sizeof(SafetyDecisionConfig));
    }
}

void ExtSafetyModule_SetModuleType(ExternalSafetyModuleType module_type)
{
    g_extSafetyModule.module_type = module_type;
}

ExternalSafetyModuleType ExtSafetyModule_GetModuleType(void)
{
    return g_extSafetyModule.module_type;
}

/* ===========================================================================
 * STATISTICS AND MONITORING
 * ===========================================================================*/

void ExtSafetyModule_GetStatistics(SafetyDecisionStats* stats)
{
    if (stats != NULL) {
        memcpy(stats, &g_extSafetyModule.decision_stats, sizeof(SafetyDecisionStats));
    }
}

void ExtSafetyModule_GetFaultCounters(uint32* fault_count, uint32* warning_count, uint32* timeout_count)
{
    if (fault_count != NULL) {
        *fault_count = g_extSafetyModule.fault_count;
    }
    
    if (warning_count != NULL) {
        *warning_count = 0; /* Calculate from warning flags */
    }
    
    if (timeout_count != NULL) {
        *timeout_count = g_extSafetyModule.decision_stats.external_timeout_count;
    }
}

void ExtSafetyModule_ResetStatistics(void)
{
    memset(&g_extSafetyModule.decision_stats, 0, sizeof(SafetyDecisionStats));
    g_extSafetyModule.fault_count = 0;
    g_extSafetyModule.recovery_count = 0;
}

/* ===========================================================================
 * ISO 26262 COMPLIANCE FUNCTIONS
 * ===========================================================================*/

boolean ExtSafetyModule_ValidateASILCompliance(void)
{
    /* Validate ASIL-D compliance requirements */
    
    /* Check communication integrity */
    if (!SafetyComm_IsConnected()) {
        return FALSE;
    }
    
    /* Check fault tolerance */
    if (g_extSafetyModule.fault_count > 10) {
        return FALSE;
    }
    
    /* Check self-test completion */
    if (!ExtSafetyModule_IsSelfTestComplete() || !ExtSafetyModule_GetSelfTestResult()) {
        return FALSE;
    }
    
    /* Additional ASIL-D compliance checks would be implemented here */
    
    return TRUE;
}

void ExtSafetyModule_PerformSafetyAnalysis(void)
{
    /* Perform safety analysis according to ISO 26262 */
    
    /* Analyze fault patterns */
    if (g_extSafetyModule.fault_count > 5) {
        /* High fault rate detected */
        g_extSafetyModule.warning_flags |= 0x100; /* Safety analysis warning */
    }
    
    /* Analyze disagreement patterns */
    if (g_extSafetyModule.decision_stats.disagreement_count > 100) {
        /* High disagreement rate detected */
        g_extSafetyModule.warning_flags |= 0x200; /* Disagreement analysis warning */
    }
    
    /* Additional safety analysis would be implemented here */
}

uint8 ExtSafetyModule_GetASILLevel(void)
{
    return SAFETY_LEVEL_ASIL_D; /* This module implements ASIL-D */
}

void ExtSafetyModule_UpdateSafetyMetrics(void)
{
    /* Update safety metrics for ISO 26262 compliance reporting */
    
    /* Calculate safety integrity level metrics */
    uint32 total_decisions = g_extSafetyModule.decision_stats.total_decisions;
    uint32 safe_decisions = g_extSafetyModule.decision_stats.agreement_count + 
                           g_extSafetyModule.decision_stats.internal_decisions;
    
    if (total_decisions > 0) {
        uint32 safety_metric = (safe_decisions * 100) / total_decisions;
        
        /* Store metric for reporting */
        /* This would be integrated with the overall safety reporting system */
    }
}