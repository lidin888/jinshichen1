@0x8f2a3e2f79a9c0f3;

using Cxx = import "./include/c++.capnp";
$Cxx.namespace("cereal");

# Safety monitoring message definitions for TC275 safety module

struct SafetyMonitoring {
  # Overall safety status
  status @0 :UInt8;  # Tc275SafetyStatus enum value
  asilLevel @1 :UInt8;  # AsilSafetyLevel enum value
  timestamp @2 :Float64;
  monitoringActive @3 :Bool;
  
  # Safety decisions
  decisions @4 :List(SafetyDecision);
  
  # System metrics
  totalDecisions @5 :UInt32;
  avgLatency @6 :Float32;
  maxLatency @7 :Float32;
  safetyResponseScore @8 :Float32;  # 0-100
  confidenceLevel @9 :Float32;  # 0.0-1.0
  
  # Health metrics
  cpuUtilization @10 :Float32;
  memoryUsage @11 :Float32;
  temperature @12 :Float32;
  voltage @13 :Float32;
  communicationErrors @14 :UInt32;
  lastHeartbeat @15 :Float64;
  uptime @16 :Float64;
  
  # Critical issues
  criticalIssues @17 :List(SafetyIssue);
  
  # Performance counters
  messagesProcessed @18 :UInt64;
  errorsDetected @19 :UInt64;
  alertsGenerated @20 :UInt64;
  
  # RK3588-specific metrics
  npuUtilization @21 :Float32;
  canBusUtilization @22 :Float32;
  interruptRate @23 :Float32;
}

struct SafetyDecision {
  type @0 :Text;  # 'allow', 'deny', 'limit', 'monitor'
  reason @1 :Text;
  severity @2 :UInt8;  # 1-10 scale
  timestamp @3 :Float64;
  latencyMs @4 :Float32;
  parameters @5 :List(SafetyParameter);
}

struct SafetyParameter {
  name @0 :Text;
  value @1 :Text;
  type @2 :Text;  # 'string', 'number', 'boolean'
}

struct SafetyIssue {
  severity @0 :UInt8;  # 1-10 scale
  category @1 :Text;  # 'latency', 'health', 'communication', 'decision'
  description @2 :Text;
  timestamp @3 :Float64;
  recommendation @4 :Text;
}

struct SafetyHealth {
  # Health status
  status @0 :UInt8;  # HealthStatus enum
  timestamp @1 :Float64;
  
  # System health metrics
  cpuUtilization @2 :Float32;
  memoryUsage @3 :Float32;
  temperature @4 :Float32;
  voltage @5 :Float32;
  communicationErrors @6 :UInt32;
  lastHeartbeat @7 :Float64;
  uptime @8 :Float64;
  
  # Performance metrics
  avgResponseTime @9 :Float32;
  maxResponseTime @10 :Float32;
  messageThroughput @11 :Float32;
  errorRate @12 :Float32;
  
  # Hardware metrics
  hardwareStatus @13 :UInt8;  # HardwareStatus enum
  sensorStatus @14 :List(SensorStatus);
  actuatorStatus @15 :List(ActuatorStatus);
}

struct SensorStatus {
  sensorId @0 :Text;
  status @1 :UInt8;  # SensorStatus enum
  value @2 :Float32;
  confidence @3 :Float32;
  lastUpdate @4 :Float64;
}

struct ActuatorStatus {
  actuatorId @0 :Text;
  status @1 :UInt8;  # ActuatorStatus enum
  position @2 :Float32;
  current @3 :Float32;
  temperature @4 :Float32;
  lastCommand @5 :Float64;
}

struct SafetyAnalysis {
  # Analysis results
  overallAssessment @0 :Text;
  safetyResponseScore @1 :Float32;
  confidenceLevel @2 :Float32;
  healthStatus @3 :Text;
  
  # Decision analysis
  totalDecisions @4 :UInt32;
  decisionBreakdown @5 :List(DecisionCount);
  avgLatency @6 :Float32;
  latencyPercentiles @7 :LatencyPercentiles;
  
  # Pattern analysis
  patterns @8 :List(DecisionPattern);
  anomalies @9 :List(SafetyAnomaly);
  
  # Critical issues
  criticalIssues @10 :List(SafetyIssue);
  
  # Recommendations
  recommendations @11 :List(SafetyRecommendation);
  
  # Trend analysis
  trends @12 :List(SafetyTrend);
}

struct DecisionCount {
  type @0 :Text;
  count @1 :UInt32;
  percentage @2 :Float32;
}

struct LatencyPercentiles {
  p50 @0 :Float32;
  p90 @1 :Float32;
  p95 @2 :Float32;
  p99 @3 :Float32;
  p999 @4 :Float32;
}

struct DecisionPattern {
  patternType @0 :Text;
  frequency @1 :Float32;
  confidence @2 :Float32;
  description @3 :Text;
  impactAssessment @4 :Text;
  examples @5 :List(Text);
}

struct SafetyAnomaly {
  type @0 :Text;
  severity @1 :UInt8;
  timestamp @2 :Float64;
  description @3 :Text;
  parameters @4 :List(SafetyParameter);
}

struct SafetyRecommendation {
  priority @0 :UInt8;  # 1-10 scale
  category @1 :Text;
  description @2 :Text;
  implementation @3 :Text;
  expectedImpact @4 :Text;
}

struct SafetyTrend {
  metric @0 :Text;
  direction @1 :Text;  # 'increasing', 'decreasing', 'stable'
  rate @2 :Float32;
  confidence @3 :Float32;
  timeframe @4 :Text;
  significance @5 :Text;
}

# Enums for safety monitoring
struct SafetyEnums {
  # TC275 Safety Status
  tc275SafetyStatus @0 :Tc275SafetyStatus;
  
  # ASIL Safety Levels
  asilSafetyLevel @1 :AsilSafetyLevel;
  
  # Health Status
  healthStatus @2 :HealthStatus;
  
  # Hardware Status
  hardwareStatus @3 :HardwareStatus;
}

enum Tc275SafetyStatus: UInt8 {
  unknown @0;
  initializing @1;
  operational @2;
  degraded @3;
  fault @4;
  safeState @5;
  diagnostic @6;
  bootloader @7;
}

enum AsilSafetyLevel: UInt8 {
  qm @0;        # Quality Management
  asilA @1;
  asilB @2;
  asilC @3;
  asilD @4;
}

enum HealthStatus: UInt8 {
  unknown @0;
  excellent @1;
  good @2;
  fair @3;
  poor @4;
  critical @5;
}

enum HardwareStatus: UInt8 {
  unknown @0;
  operational @1;
  degraded @2;
  failed @3;
  disconnected @4;
}

# Real-time monitoring data
struct SafetyMonitoringRealtime {
  timestamp @0 :Float64;
  
  # Current status
  currentStatus @1 :UInt8;
  currentAsilLevel @2 :UInt8;
  
  # Live metrics
  decisionsPerSecond @3 :Float32;
  avgLatencyMs @4 :Float32;
  maxLatencyMs @5 :Float32;
  
  # Health indicators
  healthScore @6 :Float32;
  confidenceLevel @7 :Float32;
  
  # Alert status
  activeAlerts @8 :UInt32;
  alertRate @9 :Float32;
  
  # Performance counters
  messagesProcessed @10 :UInt64;
  errorsPerSecond @11 :Float32;
  
  # System load
  systemLoad @12 :Float32;
  canBusLoad @13 :Float32;
  
  # Trend indicators
  statusTrend @14 :Text;
  latencyTrend @15 :Text;
  healthTrend @16 :Text;
}

# Configuration and control messages
struct SafetyConfig {
  # Monitoring configuration
  monitoringEnabled @0 :Bool;
  monitoringInterval @1 :Float32;
  decisionHistorySize @2 :UInt32;
  
  # Alert configuration
  alertThresholds @3 :List(AlertThreshold);
  notificationEnabled @4 :Bool;
  
  # Analysis configuration
  analysisEnabled @5 :Bool;
  analysisWindow @6 :Float32;
  autoReportEnabled @7 :Bool;
  reportInterval @8 :Float32;
  
  # Visualization configuration
  visualizationEnabled @9 :Bool;
  updateRate @10 :UInt32;
  
  # Performance configuration
  performanceMode @11 :UInt8;  # PerformanceMode enum
  rk3588Optimizations @12 :Bool;
}

struct AlertThreshold {
  metric @0 :Text;
  warningLevel @1 :Float32;
  criticalLevel @2 :Float32;
  enabled @3 :Bool;
}

enum PerformanceMode: UInt8 {
  normal @0;
  highPerformance @1;
  lowPower @2;
  monitoringOnly @3;
}