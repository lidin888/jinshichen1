using Cxx = import "./include/c++.capnp";
$Cxx.namespace("cereal");

@0x9a9c0f37f2a3e2f7;

# Custom structures for EnhancedOpenpilot

# EOP Controls State for enhanced control features
struct EopControlsState {
  
  # Performance monitoring
  rk3588OptimizationEnabled @0 :Bool;
  npuUtilization @1 :Float32;
  processingLatencyMs @2 :Float32;
  
  # Safety integration
  tc275SafetyStatus @3 :UInt8;       # TC275 safety module status
  externalSafetyEnabled @4 :Bool;
  asilLevel @5 :UInt8;               # ASIL safety level (A=1, B=2, C=3, D=4)
}

# Model extensions for EnhancedOpenpilot
struct ModelExt {
  # Enhanced model features
  multiCameraFusion @0 :Bool;
  rk3588Optimized @1 :Bool;
  
  # Performance metrics
  inferenceTimeMs @2 :Float32;
  npuCoreUtilization @3 :List(Float32);  # Utilization per NPU core
  
  # Additional model outputs
  roadCondition @4 :Text;
}

struct LiveMapDataSP {
  speedLimitValid @0 :Bool;
  speedLimit @1 :Float32;
  speedLimitAheadValid @2 :Bool;
  speedLimitAhead @3 :Float32;
  speedLimitAheadDistance @4 :Float32;
  roadName @5 :Text;
}

# Reserved structures for future expansion
struct CustomReserved0 {}
struct CustomReserved1 {}
struct CustomReserved2 {}
struct CustomReserved3 {}
struct CustomReserved4 {}

# OpenBLT Firmware Update System
struct OpenbltState {
  state @0 :OpenbltStateEnum;
  updateInProgress @1 :Bool;
  progress @2 :UInt8;          # 0-100 percentage
  status @3 :Text;
  error @4 :Text;
  deviceType @5 :Text;
  currentVersion @6 :Text;
  updateVersion @7 :Text;
  
  enum OpenbltStateEnum {
    idle @0;
    connecting @1;
    checkingUpdates @2;
    downloading @3;
    validating @4;
    programming @5;
    verifying @6;
    completed @7;
    error @8;
    rollingBack @9;
  }
}

struct OpenbltDevices {
  devices @0 :List(Text);  # List of connected device types
}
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
