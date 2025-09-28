# Brownpanda.dbc Specification for External Safety Controller

## Overview

The brownpanda.dbc file defines the CAN protocol for communication between OpenPilot and external safety controllers. This specification ensures safe, reliable validation of all control commands through a standardized protocol using CAN addresses 0x6F0-0x6FF.

## Protocol Architecture

### Communication Model
```
OpenPilot ←→ brownpanda.dbc Protocol ←→ External Safety Controller
    |                                           |
    └─── Control Commands ──────────────────────┘
    ┌─── Safety Validation ─────────────────────┘
```

### CAN Address Allocation
```
0x6F0 - 0x6FF: Safety Protocol Address Range (16 addresses)
├── 0x6F0: Heartbeat (OpenPilot → Safety)
├── 0x6F1: Heartbeat Response (Safety → OpenPilot)
├── 0x6F2: Control Command Validation Request
├── 0x6F3: Control Command Validation Response
├── 0x6F4: Safety Status Report
├── 0x6F5: Emergency Stop Command
├── 0x6F6: Safety Configuration
├── 0x6F7: Diagnostic Request
├── 0x6F8: Diagnostic Response
├── 0x6F9: Firmware Version Info
├── 0x6FA: Error Reporting
├── 0x6FB-0x6FE: Reserved for future use
└── 0x6FF: Protocol Reset/Initialize
```

## Brownpanda.dbc File Content

```dbc
VERSION ""

NS_ :
	NS_DESC_
	CM_
	BA_DEF_
	BA_
	VAL_
	CAT_DEF_
	CAT_
	FILTER
	BA_DEF_DEF_
	EV_DATA_
	ENVVAR_DATA_
	SGTYPE_
	SGTYPE_VAL_
	BA_DEF_SGTYPE_
	BA_SGTYPE_
	SIG_VALTYPE_
	SIGTYPE_VALTYPE_
	BO_TX_BU_
	BA_DEF_REL_
	BA_REL_
	BA_DEF_DEF_REL_
	BU_SG_REL_
	BU_EV_REL_
	BU_BO_REL_
	SG_MUL_VAL_

BS_:

BU_: OpenPilot SafetyController

BO_ 1776 SAFETY_HEARTBEAT_TX: 8 OpenPilot
 SG_ heartbeat_counter : 0|8@1+ (1,0) [0|255] "" SafetyController
 SG_ system_status : 8|8@1+ (1,0) [0|255] "" SafetyController
 SG_ controls_enabled : 16|1@1+ (1,0) [0|1] "" SafetyController
 SG_ emergency_stop : 17|1@1+ (1,0) [0|1] "" SafetyController
 SG_ reserved : 18|6@1+ (1,0) [0|63] "" SafetyController
 SG_ timestamp_ms : 24|32@1+ (1,0) [0|4294967295] "ms" SafetyController
 SG_ checksum : 56|8@1+ (1,0) [0|255] "" SafetyController

BO_ 1777 SAFETY_HEARTBEAT_RX: 8 SafetyController
 SG_ safety_alive : 0|1@1+ (1,0) [0|1] "" OpenPilot
 SG_ controls_allowed : 1|1@1+ (1,0) [0|1] "" OpenPilot
 SG_ safety_mode : 8|8@1+ (1,0) [0|255] "" OpenPilot
 SG_ fault_status : 16|8@1+ (1,0) [0|255] "" OpenPilot
 SG_ response_counter : 24|8@1+ (1,0) [0|255] "" OpenPilot
 SG_ timestamp_ms : 32|32@1+ (1,0) [0|4294967295] "ms" OpenPilot
 SG_ checksum : 56|8@1+ (1,0) [0|255] "" OpenPilot

BO_ 1778 CONTROL_VALIDATION_TX: 8 OpenPilot
 SG_ steering_angle : 0|16@1- (-0.1,0) [-3276.8|3276.7] "deg" SafetyController
 SG_ steering_rate : 16|16@1- (-0.1,0) [-3276.8|3276.7] "deg/s" SafetyController
 SG_ acceleration : 32|16@1- (-0.01,0) [-327.68|327.67] "m/s^2" SafetyController
 SG_ jerk : 48|8@1- (-0.1,0) [-12.8|12.7] "m/s^3" SafetyController
 SG_ checksum : 56|8@1+ (1,0) [0|255] "" SafetyController

BO_ 1779 CONTROL_VALIDATION_RX: 8 SafetyController
 SG_ validation_result : 0|2@1+ (1,0) [0|3] "" OpenPilot
 SG_ rejection_reason : 2|6@1+ (1,0) [0|63] "" OpenPilot
 SG_ max_steering_angle : 8|16@1- (-0.1,0) [-3276.8|3276.7] "deg" OpenPilot
 SG_ max_acceleration : 24|16@1- (-0.01,0) [-327.68|327.67] "m/s^2" OpenPilot
 SG_ response_time_us : 40|16@1+ (1,0) [0|65535] "us" OpenPilot
 SG_ checksum : 56|8@1+ (1,0) [0|255] "" OpenPilot

BO_ 1780 SAFETY_STATUS: 8 SafetyController
 SG_ safety_controller_state : 0|4@1+ (1,0) [0|15] "" OpenPilot
 SG_ hardware_fault : 4|4@1+ (1,0) [0|15] "" OpenPilot
 SG_ communication_quality : 8|8@1+ (1,0) [0|255] "" OpenPilot
 SG_ last_command_age : 16|16@1+ (1,0) [0|65535] "ms" OpenPilot
 SG_ validation_count : 32|16@1+ (1,0) [0|65535] "" OpenPilot
 SG_ rejection_count : 48|8@1+ (1,0) [0|255] "" OpenPilot
 SG_ checksum : 56|8@1+ (1,0) [0|255] "" OpenPilot

BO_ 1781 EMERGENCY_STOP: 8 OpenPilot
 SG_ emergency_stop_reason : 0|8@1+ (1,0) [0|255] "" SafetyController
 SG_ stop_severity : 8|2@1+ (1,0) [0|3] "" SafetyController
 SG_ reserved : 10|6@1+ (1,0) [0|63] "" SafetyController
 SG_ timestamp_ms : 16|32@1+ (1,0) [0|4294967295] "ms" SafetyController
 SG_ checksum : 56|8@1+ (1,0) [0|255] "" SafetyController

BO_ 1782 SAFETY_CONFIG: 8 OpenPilot
 SG_ max_steering_rate : 0|16@1+ (0.1,0) [0|6553.5] "deg/s" SafetyController
 SG_ max_acceleration : 16|16@1+ (0.01,0) [0|655.35] "m/s^2" SafetyController
 SG_ max_deceleration : 32|16@1+ (0.01,0) [0|655.35] "m/s^2" SafetyController
 SG_ safety_timeout_ms : 48|8@1+ (10,0) [0|2550] "ms" SafetyController
 SG_ checksum : 56|8@1+ (1,0) [0|255] "" SafetyController

BO_ 1783 DIAGNOSTIC_REQUEST: 8 OpenPilot
 SG_ diagnostic_id : 0|8@1+ (1,0) [0|255] "" SafetyController
 SG_ request_data : 8|48@1+ (1,0) [0|281474976710655] "" SafetyController
 SG_ checksum : 56|8@1+ (1,0) [0|255] "" SafetyController

BO_ 1784 DIAGNOSTIC_RESPONSE: 8 SafetyController
 SG_ diagnostic_id : 0|8@1+ (1,0) [0|255] "" OpenPilot
 SG_ response_data : 8|48@1+ (1,0) [0|281474976710655] "" OpenPilot
 SG_ checksum : 56|8@1+ (1,0) [0|255] "" OpenPilot

BO_ 1785 FIRMWARE_VERSION: 8 SafetyController
 SG_ major_version : 0|8@1+ (1,0) [0|255] "" OpenPilot
 SG_ minor_version : 8|8@1+ (1,0) [0|255] "" OpenPilot
 SG_ patch_version : 16|8@1+ (1,0) [0|255] "" OpenPilot
 SG_ build_number : 24|16@1+ (1,0) [0|65535] "" OpenPilot
 SG_ protocol_version : 40|8@1+ (1,0) [0|255] "" OpenPilot
 SG_ hardware_id : 48|8@1+ (1,0) [0|255] "" OpenPilot
 SG_ checksum : 56|8@1+ (1,0) [0|255] "" OpenPilot

BO_ 1786 ERROR_REPORT: 8 SafetyController
 SG_ error_code : 0|16@1+ (1,0) [0|65535] "" OpenPilot
 SG_ error_data : 16|32@1+ (1,0) [0|4294967295] "" OpenPilot
 SG_ error_timestamp : 48|8@1+ (1,0) [0|255] "" OpenPilot
 SG_ checksum : 56|8@1+ (1,0) [0|255] "" OpenPilot

BO_ 1791 PROTOCOL_RESET: 8 OpenPilot
 SG_ reset_command : 0|8@1+ (1,0) [0|255] "" SafetyController
 SG_ reset_reason : 8|8@1+ (1,0) [0|255] "" SafetyController
 SG_ protocol_version : 16|8@1+ (1,0) [0|255] "" SafetyController
 SG_ reserved : 24|32@1+ (1,0) [0|4294967295] "" SafetyController
 SG_ checksum : 56|8@1+ (1,0) [0|255] "" SafetyController

CM_ BO_ 1776 "Heartbeat message from OpenPilot to Safety Controller - 100Hz";
CM_ BO_ 1777 "Heartbeat response from Safety Controller to OpenPilot - 100Hz";
CM_ BO_ 1778 "Control command validation request - sent before each control command";
CM_ BO_ 1779 "Control command validation response - must be received within 5ms";
CM_ BO_ 1780 "Safety status report from Safety Controller - 20Hz";
CM_ BO_ 1781 "Emergency stop command from OpenPilot - immediate";
CM_ BO_ 1782 "Safety configuration parameters - sent on initialization";
CM_ BO_ 1783 "Diagnostic request from OpenPilot - as needed";
CM_ BO_ 1784 "Diagnostic response from Safety Controller - as needed";
CM_ BO_ 1785 "Firmware version information - sent on initialization";
CM_ BO_ 1786 "Error report from Safety Controller - as needed";
CM_ BO_ 1791 "Protocol reset/initialization command - sent on startup";

VAL_ 1779 validation_result 0 "APPROVED" 1 "REJECTED" 2 "TIMEOUT" 3 "ERROR";
VAL_ 1779 rejection_reason 0 "NONE" 1 "STEERING_RATE" 2 "STEERING_ANGLE" 3 "ACCELERATION" 4 "JERK" 5 "TIMEOUT" 6 "CHECKSUM" 7 "PROTOCOL_ERROR";
VAL_ 1780 safety_controller_state 0 "INITIALIZING" 1 "NORMAL" 2 "WARNING" 3 "ERROR" 4 "FAULT" 5 "EMERGENCY";
VAL_ 1780 hardware_fault 0 "NONE" 1 "SENSOR" 2 "ACTUATOR" 3 "COMMUNICATION" 4 "POWER" 5 "PROCESSOR";
VAL_ 1781 emergency_stop_reason 0 "USER_REQUEST" 1 "SAFETY_VIOLATION" 2 "HARDWARE_FAULT" 3 "COMMUNICATION_LOSS" 4 "PROTOCOL_ERROR";
VAL_ 1781 stop_severity 0 "NORMAL" 1 "URGENT" 2 "IMMEDIATE" 3 "EMERGENCY";
VAL_ 1791 reset_command 0 "SOFT_RESET" 1 "HARD_RESET" 2 "PROTOCOL_INIT" 3 "FACTORY_RESET";
```

## Protocol Operation

### Initialization Sequence
```
1. OpenPilot → PROTOCOL_RESET (0x6FF)
2. SafetyController → FIRMWARE_VERSION (0x6F9)
3. OpenPilot → SAFETY_CONFIG (0x6F6)
4. SafetyController → SAFETY_STATUS (0x6F4)
5. Begin normal operation
```

### Normal Operation Cycle
```
Every 10ms (100Hz):
├── OpenPilot → SAFETY_HEARTBEAT_TX (0x6F0)
└── SafetyController → SAFETY_HEARTBEAT_RX (0x6F1)

For each control command:
├── OpenPilot → CONTROL_VALIDATION_TX (0x6F2)
├── SafetyController validates command (< 5ms)
└── SafetyController → CONTROL_VALIDATION_RX (0x6F3)

Every 50ms (20Hz):
└── SafetyController → SAFETY_STATUS (0x6F4)
```

### Emergency Procedures
```
Emergency Stop:
├── OpenPilot → EMERGENCY_STOP (0x6F5)
└── SafetyController immediately disables all controls

Communication Loss:
├── No heartbeat for >50ms
├── SafetyController disables controls
└── SafetyController → ERROR_REPORT (0x6FA)
```

## Message Definitions

### Heartbeat Messages (0x6F0, 0x6F1)

**SAFETY_HEARTBEAT_TX (0x6F0)**:
```c
struct safety_heartbeat_tx {
    uint8_t heartbeat_counter;    // Rolling counter (0-255)
    uint8_t system_status;        // 0=OK, 1=Warning, 2=Error
    uint8_t controls_enabled:1;   // Controls active flag
    uint8_t emergency_stop:1;     // Emergency stop request
    uint8_t reserved:6;           // Reserved bits
    uint32_t timestamp_ms;        // System timestamp
    uint8_t checksum;             // XOR checksum
};
```

**SAFETY_HEARTBEAT_RX (0x6F1)**:
```c
struct safety_heartbeat_rx {
    uint8_t safety_alive:1;       // Safety controller alive
    uint8_t controls_allowed:1;   // Controls permission
    uint8_t reserved:6;           // Reserved bits
    uint8_t safety_mode;          // Current safety mode
    uint8_t fault_status;         // Fault status code
    uint8_t response_counter;     // Response counter
    uint32_t timestamp_ms;        // Safety controller timestamp
    uint8_t checksum;             // XOR checksum
};
```

### Control Validation (0x6F2, 0x6F3)

**CONTROL_VALIDATION_TX (0x6F2)**:
```c
struct control_validation_tx {
    int16_t steering_angle;       // Requested steering angle (0.1 deg)
    int16_t steering_rate;        // Requested steering rate (0.1 deg/s)
    int16_t acceleration;         // Requested acceleration (0.01 m/s²)
    int8_t jerk;                  // Requested jerk (0.1 m/s³)
    uint8_t checksum;             // XOR checksum
};
```

**CONTROL_VALIDATION_RX (0x6F3)**:
```c
struct control_validation_rx {
    uint8_t validation_result:2;  // 0=Approved, 1=Rejected, 2=Timeout
    uint8_t rejection_reason:6;   // Reason for rejection
    int16_t max_steering_angle;   // Maximum allowed steering (0.1 deg)
    int16_t max_acceleration;     // Maximum allowed accel (0.01 m/s²)
    uint16_t response_time_us;    // Validation time in microseconds
    uint8_t checksum;             // XOR checksum
};
```

## Safety Limits and Constraints

### Default Safety Parameters
```c
#define MAX_STEERING_ANGLE      180.0   // degrees
#define MAX_STEERING_RATE       90.0    // degrees/second
#define MAX_ACCELERATION        2.0     // m/s²
#define MAX_DECELERATION        4.0     // m/s²
#define MAX_JERK               10.0     // m/s³
#define VALIDATION_TIMEOUT_MS   5       // milliseconds
#define HEARTBEAT_TIMEOUT_MS    50      // milliseconds
```

### Validation Rules
1. **Steering Angle**: Must be within ±MAX_STEERING_ANGLE
2. **Steering Rate**: Must be within ±MAX_STEERING_RATE
3. **Acceleration**: Must be within ±MAX_ACCELERATION
4. **Jerk**: Must be within ±MAX_JERK
5. **Response Time**: Validation must complete within 5ms
6. **Heartbeat**: Must be received every 50ms or less

## Checksum Calculation

```c
uint8_t calculate_checksum(uint8_t* data, size_t length) {
    uint8_t checksum = 0;
    for (size_t i = 0; i < length - 1; i++) {  // Exclude checksum byte
        checksum ^= data[i];
    }
    return checksum;
}

bool validate_checksum(uint8_t* data, size_t length) {
    uint8_t calculated = calculate_checksum(data, length);
    return calculated == data[length - 1];
}
```

## Error Handling

### Error Codes (0x6FA)
```c
#define ERROR_NONE                  0x0000
#define ERROR_CHECKSUM_INVALID      0x0001
#define ERROR_TIMEOUT               0x0002
#define ERROR_PROTOCOL_VIOLATION    0x0003
#define ERROR_PARAMETER_OUT_OF_RANGE 0x0004
#define ERROR_HARDWARE_FAULT        0x0005
#define ERROR_COMMUNICATION_LOSS    0x0006
#define ERROR_SAFETY_VIOLATION      0x0007
#define ERROR_EMERGENCY_STOP        0x0008
```

### Fault Recovery
1. **Communication Loss**: Immediate control disable
2. **Checksum Error**: Request retransmission
3. **Timeout**: Reject command, maintain safety state
4. **Hardware Fault**: Emergency stop, report error
5. **Protocol Violation**: Reset protocol, reinitialize

## Implementation Guidelines

### Safety Controller Requirements
1. **Response Time**: Must validate commands within 5ms
2. **Deterministic**: Same input must produce same output
3. **Fail-Safe**: Default to disable on any error
4. **Heartbeat**: Must respond to heartbeat within 10ms
5. **Persistence**: Maintain safety state across power cycles

### OpenPilot Integration
1. **Mandatory Validation**: All control commands must be validated
2. **Timeout Handling**: Disable controls if validation times out
3. **Heartbeat Monitoring**: Continuously monitor safety controller
4. **Error Reporting**: Log all safety-related errors
5. **Graceful Degradation**: Reduce performance rather than fail

## Testing and Validation

### Protocol Compliance Tests
1. **Message Format**: Verify all messages match DBC specification
2. **Timing Requirements**: Validate response times under load
3. **Error Injection**: Test fault handling and recovery
4. **Stress Testing**: High-frequency command validation
5. **Integration Testing**: Full system validation with vehicle

### Safety Validation Tests
1. **Limit Testing**: Verify safety limits are enforced
2. **Emergency Stop**: Test immediate stop functionality
3. **Communication Loss**: Verify safe behavior on disconnect
4. **Hardware Fault**: Test behavior with controller faults
5. **Protocol Errors**: Verify error handling and recovery

This brownpanda.dbc specification provides a complete, safe, and robust protocol for external safety controller integration with OpenPilot via SocketCAN.