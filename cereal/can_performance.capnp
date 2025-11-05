using Cxx = import "./include/c++.capnp";
$Cxx.namespace("cereal");

@0x8f3c2a1b4d5e6f78;

# CAN Performance Monitoring Messages
# Following lubancat reference patterns for high-performance CAN

struct CanPerformance @0xa1b2c3d4e5f6789ab {
  # Overall system status
  timestamp @0 :UInt64;  # nanoseconds
  valid @1 :Bool;
  
  # Bus-level performance metrics
  busMetrics @2 :List(BusMetric);
  
  # Message-level performance metrics (top messages by frequency)
  messageMetrics @3 :List(MessageMetric);
  
  # System-wide statistics
  totalMessages @4 :UInt64;
  totalBytes @5 :UInt64;
  totalErrors @6 :UInt32;
  monitoringDuration @7 :Float32;  # seconds
  
  struct BusMetric {
    busId @0 :UInt8;
    totalMessages @1 :UInt64;
    totalBytes @2 :UInt64;
    busUtilization @3 :Float32;  # percentage (0-100)
    errorRate @4 :Float32;  # percentage (0-100)
    messagesPerSecond @5 :Float32;
    bytesPerSecond @6 :Float32;
    
    # Latency metrics
    minLatency @7 :Float32;  # seconds
    maxLatency @8 :Float32;  # seconds
    avgLatency @9 :Float32;  # seconds
    
    # RK3588-specific metrics
    interruptRate @10 :Float32;  # interrupts per second
    canCoreResets @11 :UInt32;
    canfdEnabled @12 :Bool;
  }
  
  struct MessageMetric {
    address @0 :UInt32;
    busId @1 :UInt8;
    messageCount @2 :UInt64;
    totalBytes @3 :UInt64;
    frequency @4 :Float32;  # Hz
    
    # Latency metrics
    minLatency @5 :Float32;  # seconds
    maxLatency @6 :Float32;  # seconds
    avgLatency @7 :Float32;  # seconds
    
    # Error tracking
    errorCount @8 :UInt32;
    
    # Message identification
    messageName @9 :Text;
    dbcName @10 :Text;
  }
}

struct RK3588CanPerformance @0xb2c3d4e5f6a789bcd {
  timestamp @0 :UInt64;  # nanoseconds
  valid @1 :Bool;
  
  # Hardware state information
  hardwareStates @2 :List(HardwareState);
  
  # Core-specific metrics
  coreMetrics @3 :List(CoreMetric);
  
  # System-wide hardware statistics
  totalInterrupts @4 :UInt64;
  totalHardwareErrors @5 :UInt32;
  totalCoreResets @6 :UInt32;
  
  struct HardwareState {
    coreId @0 :UInt8;
    
    # CAN configuration
    canSpeed @1 :UInt16;  # kbps
    canfdSpeed @2 :UInt16;  # kbps
    canfdEnabled @3 :Bool;
    canfdNonIso @4 :Bool;
    
    # Error counters
    busOffCount @5 :UInt32;
    errorPassiveCount @6 :UInt32;
    warningLevelCount @7 :UInt32;
    
    # Hardware register states
    canCtrlReg @8 :UInt32;
    canStatusReg @9 :UInt32;
    canErrorReg @10 :UInt32;
    canInterruptReg @11 :UInt32;
  }
  
  struct CoreMetric {
    coreId @0 :UInt8;
    
    # Performance metrics
    resetCount @1 :UInt32;
    interruptRate @2 :Float32;  # interrupts per second
    errorCount @3 :UInt32;
    
    # FIFO statistics
    rxFifoOverflows @4 :UInt32;
    txFifoUnderflows @5 :UInt32;
    
    # CAN error counters
    bitErrorCount @6 :UInt32;
    stuffErrorCount @7 :UInt32;
    crcErrorCount @8 :UInt32;
    formErrorCount @9 :UInt32;
    ackErrorCount @10 :UInt32;
    
    # Timing information
    lastInterruptTime @11 :UInt64;  # nanoseconds
    interruptHistory @12 :List(Float32);  # recent interrupt timestamps
  }
}

struct CanLatency @0xc3d4e5f6a8b9cdef {
  timestamp @0 :UInt64;  # nanoseconds
  valid @1 :Bool;
  
  # Overall latency statistics
  totalSamples @2 :UInt64;
  precisionViolations @3 :UInt32;  # samples exceeding target precision
  targetPrecisionNs @4 :UInt32;  # target precision in nanoseconds
  
  # Per-message latency data
  messageLatencies @5 :List(MessageLatency);
  
  # System-wide latency statistics
  minLatencyNs @6 :UInt64;
  maxLatencyNs @7 :UInt64;
  avgLatencyNs @8 :UInt64;
  stdLatencyNs @9 :Float32;
  
  struct MessageLatency {
    messageAddress @0 :UInt32;
    busId @1 :UInt8;
    
    # Sample statistics
    sampleCount @2 :UInt64;
    minLatencyNs @3 :UInt64;
    maxLatencyNs @4 :UInt64;
    avgLatencyNs @5 :UInt64;
    stdLatencyNs @6 :Float32;
    
    # Latency percentiles
    p50LatencyNs @7 :UInt64;
    p90LatencyNs @8 :UInt64;
    p95LatencyNs @9 :UInt64;
    p99LatencyNs @10 :UInt64;
    p999LatencyNs @11 :UInt64;
    
    # Jitter analysis
    jitterNs @12 :Float32;
    
    # Recent samples for detailed analysis
    recentSamples @13 :List(UInt64);  # last 10 latency samples (ns)
  }
}

# Alert messages for performance monitoring
struct CanPerformanceAlert @0xd4e5f6a8b9cdef01 {
  timestamp @0 :UInt64;  # nanoseconds
  alertType @1 :AlertType;
  severity @2 :Severity;
  
  # Alert details
  messageAddress @3 :UInt32;
  busId @4 :UInt8;
  
  # Measured values
  currentValue @5 :Float32;
  thresholdValue @6 :Float32;
  
  # Alert description
  description @7 :Text;
  
  enum AlertType {
    latencyViolation @0;
    busUtilizationHigh @1;
    errorRateHigh @2;
    messageFrequencyAnomaly @3;
    hardwareError @4;
    canBusOff @5;
    rxFifoOverflow @6;
    txFifoUnderflow @7;
    canCoreReset @8;
  }
  
  enum Severity {
    info @0;
    warning @1;
    error @2;
    critical @3;
  }
}

# Configuration message for performance monitoring
struct CanPerformanceConfig @0xe5f6a8b9cdef0123 {
  # Bus configuration
  busCount @0 :UInt8;
  canSpeeds @1 :List(UInt16);  # kbps
  
  # Monitoring configuration
  performanceWindow @2 :Float32;  # seconds
  updateRateHz @3 :UInt8;
  
  # Latency configuration
  targetPrecisionNs @4 :UInt32;
  alertThresholdMs @5 :Float32;
  
  # RK3588-specific
  canControllerIds @6 :List(UInt8);
  hardwarePollingRate @7 :UInt8;  # Hz
  
  # UI configuration
  enableUi @8 :Bool;
  useDarkTheme @9 :Bool;
  maxMessagesDisplay @10 :UInt16;
}