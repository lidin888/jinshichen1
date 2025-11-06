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