# EP → EOP Naming Refactor: Complete Change Manifest

**Generated**: 2026-02-09T06:40:43Z

This file lists EVERY change needed for the EP → EOP naming refactor with exact line numbers and replacements.

## Summary Statistics

- **Total constants to change**: 61 (Python/C++)
- **Total param keys to change**: 131 (in params_keys.h)
- **Total class name changes**: 1 (EPLQRController)
- **Documentation files**: 5
- **Total files affected**: 42

## Part 1: Python Constants (61 instances)

### selfdrive/car/side_radar_config.py (3 instances)
```
Line 9:  EP_SIDE_RADAR_ENABLED → EOP_SIDE_RADAR_ENABLED
         "EPSideRadarEnabled" → "EOPSideRadarEnabled"
Line 10: EP_SIDE_RADAR_LEFT_BUS → EOP_SIDE_RADAR_LEFT_BUS
         "EPSideRadarLeftBus" → "EOPSideRadarLeftBus"
Line 11: EP_SIDE_RADAR_RIGHT_BUS → EOP_SIDE_RADAR_RIGHT_BUS
         "EPSideRadarRightBus" → "EOPSideRadarRightBus"
```

### selfdrive/debrisd/debrisd.py (2 instances)
```
Line 37: EP_DEBRIS_ENABLED → EOP_DEBRIS_ENABLED
         "EPDebrisEnabled" → "EOPDebrisEnabled"
Line 38: EP_DEBRIS_AVAILABLE → EOP_DEBRIS_AVAILABLE
         "EPDebrisAvailable" → "EOPDebrisAvailable"
```

### selfdrive/gridd/gridd.py (2 instances)
```
Line 42: EP_GRID_ENABLED → EOP_GRID_ENABLED
         "EPGridEnabled" → "EOPGridEnabled"
Line 43: EP_GRID_AVAILABLE → EOP_GRID_AVAILABLE
         "EPGridAvailable" → "EOPGridAvailable"
```

### selfdrive/groundd/groundd.py (3 instances)
```
Line 53: EP_GROUND_ENABLED → EOP_GROUND_ENABLED
         "EPGroundEnabled" → "EOPGroundEnabled"
Line 54: EP_GROUND_AVAILABLE → EOP_GROUND_AVAILABLE
         "EPGroundAvailable" → "EOPGroundAvailable"
Line 55: EP_POTHOLE_MODEL_PATH → EOP_POTHOLE_MODEL_PATH
         "EPPotholeModelPath" → "EOPPotholeModelPath"
```

### selfdrive/monitoringd/eop_driver_monitor.py (18 instances)
```
Line 29: EP_DM_ENABLED → EOP_DM_ENABLED
         "EPDriverMonitoringEnabled" → "EOPDriverMonitoringEnabled"
Line 30: EP_DM_MODEL_SIZE → EOP_DM_MODEL_SIZE
         "EPDMModelSize" → "EOPDMModelSize"
Line 31: EP_DM_WARNING_INTERVAL → EOP_DM_WARNING_INTERVAL
         "EPDMWarningInterval" → "EOPDMWarningInterval"
Line 32: EP_DM_CRITICAL_TIMEOUT → EOP_DM_CRITICAL_TIMEOUT
         "EPDMCriticalTimeout" → "EOPDMCriticalTimeout"
Line 33: EP_DM_THERMAL_PROTECTION → EOP_DM_THERMAL_PROTECTION
         "EPDMThermalProtection" → "EOPDMThermalProtection"
Line 34: EP_DM_STEERING_FALLBACK → EOP_DM_STEERING_FALLBACK
         "EPDMSteeringFallback" → "EOPDMSteeringFallback"
Line 37: EP_WEBCAM_AVAILABLE → EOP_WEBCAM_AVAILABLE
         "EPWebcamAvailable" → "EOPWebcamAvailable"
Line 38: EP_STEERING_SHAKE_DECAY → EOP_STEERING_SHAKE_DECAY
         "EPSteeringShakeDecay" → "EOPSteeringShakeDecay"
Line 39: EP_WEBCAM_FALLBACK_ENABLED → EOP_WEBCAM_FALLBACK_ENABLED
         "EPWebcamFallbackEnabled" → "EOPWebcamFallbackEnabled"
Line 42: EP_ALERT_SOUND_ENABLED → EOP_ALERT_SOUND_ENABLED
         "EPAlertSoundEnabled" → "EOPAlertSoundEnabled"
Line 43: EP_ALERT_UI_ENABLED → EOP_ALERT_UI_ENABLED
         "EPAlertUIEnabled" → "EOPAlertUIEnabled"
Line 44: EP_ALERT_HAPTIC_ENABLED → EOP_ALERT_HAPTIC_ENABLED
         "EPAlertHapticEnabled" → "EOPAlertHapticEnabled"
Line 45: EP_STEERING_SHAKE_ENABLED → EOP_STEERING_SHAKE_ENABLED
         "EPSteeringShakeEnabled" → "EOPSteeringShakeEnabled"
Line 46: EP_STEERING_SHAKE_SENSITIVITY → EOP_STEERING_SHAKE_SENSITIVITY
         "EPSteeringShakeSensitivity" → "EOPSteeringShakeSensitivity"
```

### selfdrive/monitoringd/monitoringd.py (14 instances)
```
Line 35: EP_DM_ENABLED → EOP_DM_ENABLED
         "EPDriverMonitoringEnabled" → "EOPDriverMonitoringEnabled"
Line 36: EP_DM_MODEL_SIZE → EOP_DM_MODEL_SIZE
         "EPDMModelSize" → "EOPDMModelSize"
Line 37: EP_DM_WARNING_INTERVAL → EOP_DM_WARNING_INTERVAL
         "EPDMWarningInterval" → "EOPDMWarningInterval"
Line 38: EP_DM_CRITICAL_TIMEOUT → EOP_DM_CRITICAL_TIMEOUT
         "EPDMCriticalTimeout" → "EOPDMCriticalTimeout"
Line 39: EP_DM_THERMAL_PROTECTION → EOP_DM_THERMAL_PROTECTION
         "EPDMThermalProtection" → "EOPDMThermalProtection"
Line 40: EP_DM_STEERING_FALLBACK → EOP_DM_STEERING_FALLBACK
         "EPDMSteeringFallback" → "EOPDMSteeringFallback"
Line 43: EP_WEBCAM_AVAILABLE → EOP_WEBCAM_AVAILABLE
         "EPWebcamAvailable" → "EOPWebcamAvailable"
Line 44: EP_STEERING_SHAKE_DECAY → EOP_STEERING_SHAKE_DECAY
         "EPSteeringShakeDecay" → "EOPSteeringShakeDecay"
Line 47: EP_ALERT_SOUND_ENABLED → EOP_ALERT_SOUND_ENABLED
         "EPAlertSoundEnabled" → "EOPAlertSoundEnabled"
Line 48: EP_ALERT_UI_ENABLED → EOP_ALERT_UI_ENABLED
         "EPAlertUIEnabled" → "EOPAlertUIEnabled"
Line 49: EP_ALERT_HAPTIC_ENABLED → EOP_ALERT_HAPTIC_ENABLED
         "EPAlertHapticEnabled" → "EOPAlertHapticEnabled"
Line 52: EP_STEERING_SHAKE_ENABLED → EOP_STEERING_SHAKE_ENABLED
         "EPSteeringShakeEnabled" → "EOPSteeringShakeEnabled"
Line 53: EP_STEERING_SHAKE_SENSITIVITY → EOP_STEERING_SHAKE_SENSITIVITY
         "EPSteeringShakeSensitivity" → "EOPSteeringShakeSensitivity"
Line 56: EP_DM_HEALTH_REPORT → EOP_DM_HEALTH_REPORT
         "EPDMHealthReport" → "EOPDMHealthReport"
Line 57: EP_DM_ERROR_COUNT → EOP_DM_ERROR_COUNT
         "EPDMErrorCount" → "EOPDMErrorCount"
Line 58: EP_DM_FRAME_COUNT → EOP_DM_FRAME_COUNT
         "EPDMFrameCount" → "EOPDMFrameCount"
```

### selfdrive/predictd/predictd.py (2 instances)
```
Line 19: EP_PREDICT_ENABLED → EOP_PREDICT_ENABLED
         "EPPredictEnabled" → "EOPPredictEnabled"
Line 20: EP_PREDICT_AVAILABLE → EOP_PREDICT_AVAILABLE
         "EPPredictAvailable" → "EOPPredictAvailable"
```

### selfdrive/sided/sided.py (5 instances)
```
Line 44: EP_SIDED_ENABLED → EOP_SIDED_ENABLED
         "EPSidedEnabled" → "EOPSidedEnabled"
Line 45: EP_SIDED_AVAILABLE → EOP_SIDED_AVAILABLE
         "EPSidedAvailable" → "EOPSidedAvailable"
Line 46: EP_LEFT_CAMERA_DEVICE_PATH → EOP_LEFT_CAMERA_DEVICE_PATH
         "EPLeftCameraDevicePath" → "EOPLeftCameraDevicePath"
Line 47: EP_RIGHT_CAMERA_DEVICE_PATH → EOP_RIGHT_CAMERA_DEVICE_PATH
         "EPRightCameraDevicePath" → "EOPRightCameraDevicePath"
Line 48: EP_SIDE_CAMERAS_SWAPPED → EOP_SIDE_CAMERAS_SWAPPED
         "EPSideCamerasSwapped" → "EOPSideCamerasSwapped"
```

### selfdrive/stereod/stereod.py (2 instances)
```
Line 49: EP_STEREO_ENABLED → EOP_STEREO_ENABLED
         "EPStereoEnabled" → "EOPStereoEnabled"
Line 50: EP_STEREO_AVAILABLE → EOP_STEREO_AVAILABLE
         "EPStereoAvailable" → "EOPStereoAvailable"
```

### selfdrive/trackd/trackd.py (2 instances)
```
Line 28: EP_TRACK_ENABLED → EOP_TRACK_ENABLED
         "EPTrackEnabled" → "EOPTrackEnabled"
Line 29: EP_TRACK_AVAILABLE → EOP_TRACK_AVAILABLE
         "EPTrackAvailable" → "EOPTrackAvailable"
```

## Part 2: Parameter Keys in common/params_keys.h (131 instances)

All lines 143-273, replace `{"EP` with `{"EOP`:

```
Line 143: {"EPDeviceLastLog" → {"EOPDeviceLastLog"
Line 144: {"EPDeviceResetConf" → {"EOPDeviceResetConf"
Line 145: {"EPDeviceIsRhd" → {"EOPDeviceIsRhd"
Line 146: {"EPDeviceMonitoringDisabled" → {"EOPDeviceMonitoringDisabled"
Line 147: {"EPDeviceBeep" → {"EOPDeviceBeep"
Line 148: {"EPLatALCC" → {"EOPLatALCC"
Line 149: {"EPALCCEnabled" → {"EOPALCCEnabled"
Line 150: {"EPALCCAllowAlways" → {"EOPALCCAllowAlways"
Line 151: {"EPALCCHoldAtStandstill" → {"EOPALCCHoldAtStandstill"
Line 152: {"EPALCCBrakeMode" → {"EOPALCCBrakeMode"
Line 153: {"EPALCCPersonalityProfile" → {"EOPALCCPersonalityProfile"
Line 154: {"EPALCCCustomAggressiveness" → {"EOPALCCCustomAggressiveness"
Line 155: {"EPALCCCustomSmoothFactor" → {"EOPALCCCustomSmoothFactor"
Line 156: {"EPRainSensitivity" → {"EOPRainSensitivity"
Line 159: {"EPAutoLaneChange" → {"EOPAutoLaneChange"
Line 160: {"EPLaneChangeDelay" → {"EOPLaneChangeDelay"
Line 161: {"EPMinimumLaneWidth" → {"EOPMinimumLaneWidth"
Line 162: {"EPOneLaneChange" → {"EOPOneLaneChange"
Line 163: {"EPUIDisplayMode" → {"EOPUIDisplayMode"
Line 164: {"EPDeviceModelSelected" → {"EOPDeviceModelSelected"
Line 165: {"EPDeviceModelList" → {"EOPDeviceModelList"
Line 166: {"EPLatLCASpeed" → {"EOPLatLCASpeed"
Line 167: {"EPDecEnabled" → {"EOPDecEnabled"
Line 168: {"EPDeviceGoOffRoad" → {"EOPDeviceGoOffRoad"
Line 169: {"EPUIHideHudSpeedKph" → {"EOPUIHideHudSpeedKph"
Line 170: {"EPLonExtRadar" → {"EOPLonExtRadar"
Line 171: {"EPDLPMode" → {"EOPDLPMode"
Line 172: {"EPDLPCurvesEnabled" → {"EOPDLPCurvesEnabled"
Line 173: {"EPTSCEnabled" → {"EOPTSCEnabled"
Line 174: {"EPTSCUseMap" → {"EOPTSCUseMap"
Line 175: {"EPTSCUseVision" → {"EOPTSCUseVision"
Line 176: {"EPTSCCalibrate" → {"EOPTSCCalibrate"
Line 177: {"EPTSCTargetLatAccel" → {"EOPTSCTargetLatAccel"
Line 181: {"EPLatRoadEdgeDetection" → {"EOPLatRoadEdgeDetection"
Line 182: {"EPUIRainbow" → {"EOPUIRainbow"
Line 183: {"EPUITheme" → {"EOPUITheme"
Line 184: {"EPUIAccentColor" → {"EOPUIAccentColor"
Line 185: {"EPUIBackgroundOpacity" → {"EOPUIBackgroundOpacity"
Line 188: {"EPDeviceAudibleAlertMode" → {"EOPDeviceAudibleAlertMode"
Line 189: {"EPAlertVolumePercent" → {"EOPAlertVolumePercent"
Line 190: {"EPScreenBrightness" → {"EOPScreenBrightness"
Line 191: {"EPTouchEventNode" → {"EOPTouchEventNode"
Line 192: {"EOPDeviceAutoShutdownIn" (already correct)
Line 193: {"EPUIRadarTracks" → {"EOPUIRadarTracks"
Line 194: {"EPDevDelayLoggerd" → {"EOPDevDelayLoggerd"
Line 196: {"EPTripTotalDistance" → {"EOPTripTotalDistance"
Line 197: {"EPTripUptimeOnroad" → {"EOPTripUptimeOnroad"
Line 198: {"EPTripTotalDrives" → {"EOPTripTotalDrives"
Line 199: {"EPTripTotalOnroadTime" → {"EOPTripTotalOnroadTime"
Line 200: {"EPTripCurrentUptimeOnroad" → {"EOPTripCurrentUptimeOnroad"
Line 201: {"EPTripCurrentTotalOnroadTime" → {"EOPTripCurrentTotalOnroadTime"
Line 202: {"EPTripCurrentEngagementRatio" → {"EOPTripCurrentEngagementRatio"
Line 203: {"EPTripLifetimeEngagementRatio" → {"EOPTripLifetimeEngagementRatio"
Line 204: {"EPTripLifetimeInterventions" → {"EOPTripLifetimeInterventions"
Line 205: {"EPTripCurrentInterventions" → {"EOPTripCurrentInterventions"
Line 207: // {"EPNOOEnabled" → // {"EOPNOOEnabled" (commented out)
Line 208: {"EPAutoDownloadModels" → {"EOPAutoDownloadModels"
Line 209: {"EPSOCEnabled" → {"EOPSOCEnabled"
Line 210: {"EPConvoyEnabled" → {"EOPConvoyEnabled"
Line 211: {"EPLQREnabled" → {"EOPLQREnabled"
Line 212: {"EPPersonalityProfile" → {"EOPPersonalityProfile"
Line 216: {"EPWebcamEnabled" → {"EOPWebcamEnabled"
Line 217: {"EPWebcamDevice" → {"EOPWebcamDevice"
Line 218: {"EPWebcamResolution" → {"EOPWebcamResolution"
Line 219: {"EPWebcamFPS" → {"EOPWebcamFPS"
Line 220: {"EPWebcamQuality" → {"EOPWebcamQuality"
Line 221: {"EPWebcamThermalProtection" → {"EOPWebcamThermalProtection"
Line 222: {"EPWebcamSteeringIntegration" → {"EOPWebcamSteeringIntegration"
Line 223: {"EPWebcamFallbackEnabled" → {"EOPWebcamFallbackEnabled"
Line 224: {"EPLubanCatVariant" → {"EOPLubanCatVariant"
Line 225: {"EPLubanCatCameraNode" → {"EOPLubanCatCameraNode"
Line 226: {"EPLubanCatRGAEnabled" → {"EOPLubanCatRGAEnabled"
Line 227: {"EPWebcamHealthReport" → {"EOPWebcamHealthReport"
Line 228: {"EPWebcamErrorCount" → {"EOPWebcamErrorCount"
Line 229: {"EPWebcamFrameCount" → {"EOPWebcamFrameCount"
Line 230: {"EPWebcamAvailable" → {"EOPWebcamAvailable"
Line 231: {"EPSteeringShakeEnabled" → {"EOPSteeringShakeEnabled"
Line 232: {"EPSteeringShakeSensitivity" → {"EOPSteeringShakeSensitivity"
Line 233: {"EPSteeringShakeDecay" → {"EOPSteeringShakeDecay"
Line 234: {"EPDriverMonitoringEnabled" → {"EOPDriverMonitoringEnabled"
Line 235: {"EPDMModelSize" → {"EOPDMModelSize"
Line 236: {"EPDMWarningInterval" → {"EOPDMWarningInterval"
Line 237: {"EPDMCriticalTimeout" → {"EOPDMCriticalTimeout"
Line 238: {"EPDMThermalProtection" → {"EOPDMThermalProtection"
Line 239: {"EPDMSteeringFallback" → {"EOPDMSteeringFallback"
Line 240: {"EPAlertSoundEnabled" → {"EOPAlertSoundEnabled"
Line 241: {"EPAlertUIEnabled" → {"EOPAlertUIEnabled"
Line 242: {"EPAlertHapticEnabled" → {"EOPAlertHapticEnabled"
Line 243: {"EPDMHealthReport" → {"EOPDMHealthReport"
Line 244: {"EPDMErrorCount" → {"EOPDMErrorCount"
Line 245: {"EPDMFrameCount" → {"EOPDMFrameCount"
Line 246: {"EPLeftCameraEnabled" → {"EOPLeftCameraEnabled"
Line 247: {"EPLeftCameraAvailable" → {"EOPLeftCameraAvailable"
Line 248: {"EPLeftCameraDevicePath" → {"EOPLeftCameraDevicePath"
Line 249: {"EPRightCameraEnabled" → {"EOPRightCameraEnabled"
Line 250: {"EPRightCameraAvailable" → {"EOPRightCameraAvailable"
Line 251: {"EPRightCameraDevicePath" → {"EOPRightCameraDevicePath"
Line 252: {"EPSideRadarEnabled" → {"EOPSideRadarEnabled"
Line 253: {"EPSideRadarLeftBus" → {"EOPSideRadarLeftBus"
Line 254: {"EPSideRadarRightBus" → {"EOPSideRadarRightBus"
Line 255: {"EPSideHardwareSwap" → {"EOPSideHardwareSwap"
Line 256: {"EPStereoEnabled" → {"EOPStereoEnabled"
Line 257: {"EPStereoAvailable" → {"EOPStereoAvailable"
Line 258: {"EPTrackEnabled" → {"EOPTrackEnabled"
Line 259: {"EPTrackAvailable" → {"EOPTrackAvailable"
Line 260: {"EPPredictEnabled" → {"EOPPredictEnabled"
Line 261: {"EPPredictAvailable" → {"EOPPredictAvailable"
Line 262: {"EPGridEnabled" → {"EOPGridEnabled"
Line 263: {"EPGridAvailable" → {"EOPGridAvailable"
Line 264: {"EPGroundEnabled" → {"EOPGroundEnabled"
Line 265: {"EPGroundAvailable" → {"EOPGroundAvailable"
Line 268: {"EPLCAControllerEnabled" → {"EOPLCAControllerEnabled"
Line 269: {"EPRedControllerEnabled" → {"EOPRedControllerEnabled"
Line 270: {"EPSOCControllerEnabled" → {"EOPSOCControllerEnabled"
Line 271: {"EPPlateEnabled" → {"EOPPlateEnabled"
Line 272: {"EPTJAEnabled" → {"EOPTJAEnabled"
Line 273: {"EPTJAMaxHoldMinutes" → {"EOPTJAMaxHoldMinutes"
```

## Part 3: Class Name Change

### selfdrive/controls/lib/eop_lqr_controller.py
```
Line 20:  class EPLQRController(LatControl): → class EopLqrController(LatControl):
Line 385: return EPLQRController(CP, CI) → return EopLqrController(CP, CI)
Line 400: controller = EPLQRController(CP, None) → controller = EopLqrController(CP, None)
```

## Part 4: Documentation Changes

### third_party/rga/README.md
```
Line 27: "Used by EnhancedPilot" → "Used by EnhancedOpenPilot"
Line 53: "EnhancedPilot Implementation" → "EnhancedOpenPilot Implementation"
```

### teleoprtc/README.md
```
Line 3: "EnhancedPilot's remote driving stack" → "EnhancedOpenPilot's remote driving stack"
```

### pyproject.toml
```
Line 141: "tici: tests that are only meant to run on EnhancedPilot devices"
         → "tici: tests that are only meant to run on EnhancedOpenPilot devices"
```

### selfdrive/ui/translations/main_zh-CHT.ts
```
Multiple instances of "EnhancedPilot" → "EnhancedOpenPilot"
(Exact line numbers TBD - will search and replace all instances)
```

### selfdrive/ui/translations/main_th.ts
```
Multiple instances of "EnhancedPilot" → "EnhancedOpenPilot"
(Exact line numbers TBD - will search and replace all instances)
```

## Part 5: Additional Files to Check

These files reference EP* parameters and may need updates:
- selfdrive/controls/controlsd.py
- selfdrive/car/card.py
- selfdrive/pathd/pathd.py
- selfdrive/plated/controller.py
- system/hardware/storage.py
- system/hardware/hw.py
- system/hardware/hardwared.py
- system/hardware/power_monitoring.py
- system/manager/process_config.py
- system/manager/manager.py
- selfdrive/modeld/modeld.py
- selfdrive/ui/ui.cc
- selfdrive/ui/ui.h
- selfdrive/ui/qt/offroad/eop_panel.cc
- selfdrive/ui/qt/onroad/onroad_home.h
- selfdrive/ui/qt/onroad/onroad_home.cc

## Execution Order

1. Create parameter migration script first
2. Update params_keys.h (requires rebuild)
3. Update all Python constants
4. Update class name
5. Update documentation
6. Run tests
7. Verify no EP_ remains (except in migration script)

## Verification Commands

```bash
# Check for remaining EP_ constants
grep -r "EP_[A-Z_]* = " --include="*.py" --include="*.cc" --include="*.h"

# Check for remaining "EP* params
grep -r '"EP[A-Z]' --include="*.py" --include="*.cc" --include="*.h" --include="*.capnp"

# Check for EPLQRController
grep -r "EPLQRController" --include="*.py"

# Check for EnhancedPilot
grep -ri "enhancedpilot" --include="*.md" --include="*.ts" --include="*.toml"
```
