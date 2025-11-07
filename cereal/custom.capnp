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

struct EopPlateDetection {
  cameraId @0 :Text;
  confidence @1 :Float32;
  bboxX1 @2 :Float32;
  bboxY1 @3 :Float32;
  bboxX2 @4 :Float32;
  bboxY2 @5 :Float32;
  area @6 :Float32;
}

struct EopPlateOverlay {
  cameraId @0 :Text;
  frameWidth @1 :UInt16;
  frameHeight @2 :UInt16;
  timestampSof @3 :UInt64;
  zoomEnabled @4 :Bool;
  zoomFactor @5 :Float32;
  detections @6 :List(EopPlateDetection);
}

struct EopPlateDebug {
  enabled @0 :Bool;
  detectionCount @1 :UInt16;
  framesProcessed @2 :UInt32;
  platesDetected @3 :UInt32;
  avgDetectionTime @4 :Float32;
  rknnAvailable @5 :Bool;
  rgaAvailable @6 :Bool;
}

struct LoopdState {
  enabled @0 :Bool;
  recording @1 :Bool;
  activeStream @2 :Text;
  currentSegment @3 :Text;
  segmentAgeSec @4 :Float32;
  storageUsageGb @5 :Float32;
  storageCapGb @6 :Float32;
  error @7 :Text;
  segmentCount @8 :UInt16;
  lastDeletionAgoSec @9 :Float32;
  packetLagSec @10 :Float32;
}

struct RecorderStatus {
  name @0 :Text;
  running @1 :Bool;
  recording @2 :Bool;
  packetLagSec @3 :Float32;
  stream @4 :Text;
  error @5 :Text;
}

struct RecordersHealth {
  timestampMonoMs @0 :UInt64;
  storageOk @1 :Bool;
  statuses @2 :List(RecorderStatus);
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
struct CustomReserved20 {}
struct CustomReserved21 {}
struct CustomReserved22 {}
struct CustomReserved23 {}
struct CustomReserved24 {}
struct CustomReserved25 {}
struct CustomReserved26 {}
struct CustomReserved27 {}
struct CustomReserved28 {}
struct CustomReserved29 {}
struct CustomReserved30 {}
struct CustomReserved31 {}
struct CustomReserved32 {}
struct CustomReserved33 {}
struct CustomReserved34 {}
struct CustomReserved35 {}
struct CustomReserved36 {}
struct CustomReserved37 {}
struct CustomReserved38 {}
struct CustomReserved39 {}
