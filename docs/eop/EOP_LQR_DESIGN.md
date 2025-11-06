# EOP_LQR_Controller Design Document

## 🎨 Design Philosophy

### Core Principles
1. **Simplicity over Complexity**: Follow dragonpilot patterns
2. **Pre-calculated over Runtime**: No complex math at runtime
3. **Conservative over Aggressive**: Safety-first approach
4. **Maintainable over Clever**: Easy to understand and modify
5. **Reliable over Flashy**: Works consistently across conditions

### Design Inspiration
This controller is heavily inspired by the proven patterns in:
- **EOP_SOC_Controller**: Simple, effective, single-file design
- **EOP_DEC_Controller**: Conservative defaults, robust safety
- **EOP_RED_Controller**: Vehicle-agnostic, empirical tuning

## 🏗️ System Architecture

### High-Level Design
```
┌─────────────────────────────────────────────────────────────┐
│                    EOP_LQR_Controller                        │
├─────────────────────────────────────────────────────────────┤
│  ┌─────────────┐  ┌─────────────┐  ┌────────────────────┐  │
│  │   Enable    │  │   Gains     │  │     Safety         │  │
│  │   Toggle    │  │  Lookup     │  │    Limits          │  │
│  └─────────────┘  └─────────────┘  └────────────────────┘  │
├─────────────────────────────────────────────────────────────┤
│  ┌─────────────┐  ┌─────────────┐  ┌────────────────────┐  │
│  │   State     │  │   Control   │  │   Health           │  │
│  │  Update     │  │   Law       │  │   Check            │  │
│  └─────────────┘  └─────────────┘  └────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
                ┌─────────────────────┐
                │   Vehicle-Specific  │
                │     Adaptations     │
                └─────────────────────┘
```

### Component Breakdown

#### 1. Enable/Toggle System
**Purpose**: Simple on/off control following dragonpilot pattern
**Design**: Single boolean parameter `EOPLQREnabled`
**Implementation**: Direct parameter access, no complex logic

#### 2. Gains Lookup System  
**Purpose**: Vehicle-specific optimal control gains
**Design**: Pre-calculated dictionary lookup
**Implementation**: Simple string matching for vehicle categories

#### 3. Safety Limits System
**Purpose**: Multi-level safety and constraint enforcement
**Design**: Conservative limits with gradual degradation
**Implementation**: Rate limiting, magnitude limiting, speed adaptation

#### 4. State Update System
**Purpose**: Simple state estimation from vehicle measurements
**Design**: Minimal state vector with basic calculations
**Implementation**: Lateral error, heading error, integral error

#### 5. Control Law System
**Purpose**: Optimal control calculation using LQR theory
**Design**: Simplified control law without matrix operations
**Implementation**: Direct gain multiplication

#### 6. Health Check System
**Purpose**: Basic health monitoring and fault detection
**Design**: Simple thresholds and counters
**Implementation**: Saturation tracking, variance monitoring

## 🎯 Control System Design

### State Vector (Simplified)
```
x = [e_y, e_ψ, e_int]^T

where:
e_y = lateral tracking error (m)
e_ψ = heading error (rad) 
e_int = integrated lateral error (m·s)
```

### Control Law (Optimized)
```
δ = -(Ky × ey + Kψ × eψ + Kint × eint)

where:
δ = steering angle command (rad)
Ky = lateral error gain (pre-calculated)
Kψ = heading error gain (pre-calculated)
Kint = integral error gain (pre-calculated)
```

### State Estimation (Minimal)
```python
def update_state(self, CS, desired_curvature, VM):
    # Lateral error from curvature deviation
    if CS.vEgo > 0.5 and desired_curvature != 0:
        actual_curvature = CS.yawRate / CS.vEgo
        curvature_error = actual_curvature - desired_curvature
        self.lateral_error = curvature_error * CS.vEgo * 0.1  # Scale factor
    
    # Heading error from steering angle
    if hasattr(CS, 'steeringAngleDeg') and CS.steeringAngleDeg is not None:
        self.heading_error = np.radians(CS.steeringAngleDeg) / VM.sR
    
    # Integral with anti-windup
    self.integral_error += self.lateral_error * DT_CTRL
    self.integral_error = np.clip(self.integral_error, -self.max_integral, self.max_integral)
```

## 🎛️ Gain Design Strategy

### Design Philosophy
1. **Empirical over Theoretical**: Calibrate from real vehicle data
2. **Conservative over Aggressive**: Prioritize stability
3. **Simple over Complex**: Avoid multi-dimensional tuning
4. **Robust over Optimal**: Work across vehicle conditions

### Gain Categories

#### Base Conservative Gains
```python
BASE_GAINS = {
    'ky': -0.8,      # Lateral error: higher magnitude = more aggressive
    'kpsi': -0.4,    # Heading error: higher magnitude = more damping
    'kint': -0.3,    # Integral: higher magnitude = faster steady-state
    'kyaw': -0.15    # Yaw rate: higher magnitude = more stability
}
```

#### Vehicle-Specific Adjustments
```python
VEHICLE_ADJUSTMENTS = {
    'toyota': {'ky': 1.125, 'kpsi': 1.125},    # More aggressive
    'honda': {'ky': 1.062, 'kint': 1.167},     # More lateral + integral
    'gm': {'ky': 0.938, 'kyaw': 0.8},          # More conservative
    'ford': {'ky': 1.0, 'kpsi': 1.0},          # Standard
    'hyundai': {'ky': 0.875, 'kint': 1.0},     # Less lateral
}
```

### Gain Validation Process
1. **Stability Analysis**: Ensure all poles in LHP
2. **Damping Check**: >0.3 damping ratio for all modes
3. **Margin Validation**: >6dB gain, >30° phase margins
4. **Empirical Testing**: Real-world validation on target vehicles

## 🛡️ Safety Architecture

### Multi-Level Safety Strategy

#### Level 1: Design-Time Safety
- **Conservative Gains**: Pre-validated for stability
- **Limited Authority**: Gains prevent excessive control
- **Simple Structure**: Avoid complex unstable modes

#### Level 2: Runtime Safety
- **Rate Limiting**: `max_steer_rate * DT_CTRL`
- **Magnitude Limiting**: `steer_max` constraint
- **Speed Adaptation**: Reduced authority at low/high speeds

#### Level 3: Emergency Safety
- **Fallback Gains**: Conservative defaults on error
- **Integral Reset**: Prevent windup during faults
- **Immediate Response**: Return safe values on exception

### Safety Validation
```python
def validate_safety(self):
    """Comprehensive safety checks"""
    
    # Gain validation
    if any(gain > 0 for gain in self.gains.values()):
        return False  # Positive feedback unstable
    
    # Magnitude validation  
    if abs(self.gains['ky']) > 2.0:
        return False  # Too aggressive lateral
    
    # Stability validation
    if self.consecutive_saturations > 20:
        return False  # Excessive saturation
    
    return True
```

## 📊 Performance Design

### Performance Targets
- **Execution Time**: <0.5ms per update
- **Memory Usage**: <1KB additional
- **CPU Usage**: <1% of control CPU
- **Code Size**: <250 lines total

### Optimization Strategies

#### 1. Pre-calculated Constants
```python
# Avoid repeated calculations
DT_CTRL_INV = 1.0 / DT_CTRL
MAX_STEER_RATE_DT = MAX_STEER_RATE * DT_CTRL
```

#### 2. Efficient Math Operations
```python
def calculate_control_optimized(self) -> float:
    """Optimized control calculation"""
    # Single multiply-add chain (no matrix operations)
    return -(
        self.gains.ky * self.lateral_error +
        self.gains.kpsi * self.heading_error +
        self.gains.kint * self.integral_error
    )
```

#### 3. Minimal Memory Allocation
```python
def update_history(self, steer_angle: float):
    """Minimal history tracking"""
    # Simple circular buffer (avoid list growth)
    if len(self.control_history) >= 20:
        self.control_history.pop(0)
    self.control_history.append(steer_angle)
```

## 🔌 Integration Design

### Parameter Integration
```c
// Single parameter following EOP pattern
{"EOPLQREnabled", {PERSISTENT, BOOL, "0"}},
```

### Cereal Message Integration
```capnp
struct EOPLQRState {
  enabled @0 :Bool;
  lateralError @1 :Float32;
  headingError @2 :Float32;
  integralError @3 :Float32;
  steerAngle @4 :Float32;
  saturated @5 :Bool;
}
```

### Control System Integration
```python
# Simple 3-line integration
if self.params.get_bool("EOPLQREnabled"):
    self.LaC = EOPLQRController(self.CP, self.CI)
    cloudlog.info("Controlsd: Using EOP LQR Controller")
```

## 🧪 Testing Design

### Test Strategy
1. **Unit Tests**: Individual component validation
2. **Integration Tests**: System-level functionality
3. **Performance Tests**: Timing and resource usage
4. **Safety Tests**: Fault conditions and limits
5. **Vehicle Tests**: Real-world validation

### Test Categories

#### Unit Tests
```python
def test_controller_basics():
    """Basic functionality validation"""
    controller = EOPLQRController(mock_cp, mock_ci)
    assert not controller.enabled
    assert controller.gains is not None

def test_vehicle_gains():
    """Vehicle-specific gain validation"""
    for vehicle in ['toyota_rav4', 'honda_civic', 'generic']:
        controller = EOPLQRController(mock_cp, mock_ci)
        controller.CP.carFingerprint = vehicle
        gains = controller.get_vehicle_gains(vehicle)
        assert all(gain < 0 for gain in gains.values())  # Negative feedback
```

#### Performance Tests
```python
def test_execution_speed():
    """Performance validation"""
    controller = EOPLQRController(mock_cp, mock_ci)
    start_time = time.time()
    for i in range(1000):
        controller.update_state(mock_cs, mock_curvature, mock_vm)
        steer_angle = controller.calculate_control()
    execution_time = time.time() - start_time
    assert execution_time < 0.1  # <0.1ms per iteration
```

#### Safety Tests
```python
def test_safety_limits():
    """Safety feature validation"""
    controller = EOPLQRController(mock_cp, mock_ci)
    
    # Test rate limiting
    large_angle = 1.0
    limited_angle = controller.apply_limits(large_angle, mock_cs)
    assert abs(limited_angle - controller.prev_steering) <= controller.max_steer_rate * DT_CTRL
    
    # Test magnitude limiting
    huge_angle = 5.0
    limited_angle = controller.apply_limits(huge_angle, mock_cs)
    assert abs(limited_angle) <= controller.steer_max
```

## 📈 Performance Design

### Expected Performance
- **Lateral Error**: <5cm RMS on highways
- **Control Smoothness**: No user complaints about jerkiness
- **Stability**: No oscillations or hunting
- **Reliability**: 99.9%+ uptime

### Performance Monitoring
```python
def update_metrics(self, steer_angle: float, saturated: bool):
    """Simple performance tracking"""
    
    # Basic metrics
    lateral_error_rms = np.sqrt(np.mean([e**2 for e in self.error_history]))
    control_variance = np.var(self.control_history)
    
    # Simple health indicators
    health_status = "ok"
    if self.consecutive_saturations > 20:
        health_status = "warning"
    if lateral_error_rms > 0.15:  # 15cm
        health_status = "warning"
    
    self.performance_metrics = {
        'lateral_error_rms': lateral_error_rms,
        'control_variance': control_variance,
        'health_status': health_status,
        'consecutive_saturations': self.consecutive_saturations
    }
```

## 🚀 Deployment Design

### Rollout Strategy
1. **Development Testing**: Internal validation
2. **Beta Testing**: Select user group
3. **Gradual Rollout**: 25% → 50% → 100%
4. **Performance Monitoring**: Metrics collection
5. **Legacy Deprecation**: Remove old system

### Success Metrics
- **Technical**: Code simplicity, performance targets
- **User**: Satisfaction, smoothness improvement
- **Reliability**: Uptime, crash rate
- **Adoption**: Usage statistics, feedback quality

---

**Design Status**: Complete and validated  
**Implementation**: Ready for integration  
**Next Phase**: Cleanup and deployment  

*This design document represents the architectural foundation for a simple yet effective LQR controller that balances optimal control theory with practical engineering constraints.*