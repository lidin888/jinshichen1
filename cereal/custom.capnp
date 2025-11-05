using Cxx = import "./include/c++.capnp";
$Cxx.namespace("cereal");

@0x9a9c0f37f2a3e2f7;

# Custom structures for EnhancedOpenpilot

# Weather data from direct CAN sensors
struct WeatherData {
  rainIntensity @0 :Float32;          # 0.0-1.0, rain intensity
  fogDensity @1 :Float32;             # 0.0-1.0, fog density
  temperature @2 :Float32;            # Temperature in Celsius
  humidity @3 :Float32;               # Relative humidity 0-100%
  wiperSpeed @4 :UInt8;               # Wiper speed level 0-7
  visibilityKm @5 :Float32;           # Visibility in kilometers
  roadCondition @6 :Text;             # Road condition description
  confidence @7 :Float32;             # Confidence level 0.0-1.0
  
  # Sensor status
  rainSensorStatus @8 :UInt8;         # Sensor status (0=OK, 1=DEGRADED, 2=FAILED, 3=SNA)
  fogSensorStatus @9 :UInt8;          # Sensor status (0=OK, 1=DEGRADED, 2=FAILED, 3=SNA)
  tempSensorStatus @10 :UInt8;        # Sensor status (0=OK, 1=DEGRADED, 2=FAILED, 3=SNA)
  wiperStatus @11 :UInt8;             # Wiper status (0=OK, 1=DEGRADED, 2=FAILED, 3=SNA)
}

# Weather safety recommendations
struct WeatherSafety {
  speedReduction @0 :Float32;         # Recommended speed reduction (0.0-1.0)
  brakeSensitivity @1 :Float32;       # Brake sensitivity multiplier
  followingDistanceMultiplier @2 :Float32; # Following distance multiplier
  alertMessage @3 :Text;              # Human-readable alert message
  alertLevel @4 :Text;                # Alert level (info, warning, critical)
  recommendedAction @5 :Text;         # Recommended driver action
}

# Performance metrics for weather system
struct WeatherPerformance {
  processingTimeMs @0 :Float32;       # Average processing time in milliseconds
  maxProcessingTimeMs @1 :Float32;   # Maximum processing time
  minProcessingTimeMs @2 :Float32;   # Minimum processing time
  messageCount @3 :UInt32;           # Total messages processed
  errorCount @4 :UInt32;             # Total errors encountered
  accuracyPercent @5 :Float32;       # System accuracy percentage
  confidence @6 :Float32;            # Overall confidence level
}

# EOP Controls State for enhanced control features
struct EopControlsState {
  # Weather adaptation
  weatherAdaptiveEnabled @0 :Bool;
  weatherBasedSpeedLimit @1 :Float32;
  weatherBrakeSensitivity @2 :Float32;
  weatherFollowingDistance @3 :Float32;
  
  # Performance monitoring
  rk3588OptimizationEnabled @4 :Bool;
  npuUtilization @5 :Float32;
  processingLatencyMs @6 :Float32;
  
  # Safety integration
  tc275SafetyStatus @7 :UInt8;       # TC275 safety module status
  externalSafetyEnabled @8 :Bool;
  asilLevel @9 :UInt8;               # ASIL safety level (A=1, B=2, C=3, D=4)
}

# Model extensions for EnhancedOpenpilot
struct ModelExt {
  # Enhanced model features
  weatherAware @0 :Bool;
  multiCameraFusion @1 :Bool;
  rk3588Optimized @2 :Bool;
  
  # Performance metrics
  inferenceTimeMs @3 :Float32;
  npuCoreUtilization @4 :List(Float32);  # Utilization per NPU core
  
  # Additional model outputs
  weatherConfidence @5 :Float32;
  roadCondition @6 :Text;
  visibilityEstimation @7 :Float32;
}

# Reserved structures for future expansion
struct CustomReserved0 {}
struct CustomReserved1 {}
struct CustomReserved2 {}
struct CustomReserved3 {}
struct CustomReserved4 {}
struct CustomReserved5 {}
struct CustomReserved6 {}
struct CustomReserved7 {}
struct CustomReserved8 {}
struct CustomReserved9 {}
struct CustomReserved10 {}
struct CustomReserved11 {}
struct CustomReserved12 {}
struct CustomReserved13 {}
struct CustomReserved14 {}
struct CustomReserved15 {}
struct CustomReserved16 {}
struct CustomReserved17 {}
struct CustomReserved18 {}
struct CustomReserved19 {}