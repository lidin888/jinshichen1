#!/usr/bin/env python3
"""
Parameter Migration: EP* → EOP*

Migrates all EP-prefixed parameters to EOP-prefixed parameters.
This script should be run ONCE during the upgrade to maintain user settings.

Usage:
  python3 tools/migrate_ep_to_eop.py [--dry-run] [--verbose]

Options:
  --dry-run   Show what would be migrated without actually doing it
  --verbose   Show detailed migration information
"""

import argparse
from openpilot.common.params import Params

# Complete mapping of old EP* parameters to new EOP* parameters
# Generated from common/params_keys.h analysis
OLD_TO_NEW = {
    # Device parameters
    "EPDeviceLastLog": "EOPDeviceLastLog",
    "EPDeviceResetConf": "EOPDeviceResetConf",
    "EPDeviceIsRhd": "EOPDeviceIsRhd",
    "EPDeviceMonitoringDisabled": "EOPDeviceMonitoringDisabled",
    "EPDeviceBeep": "EOPDeviceBeep",
    "EPDeviceModelSelected": "EOPDeviceModelSelected",
    "EPDeviceModelList": "EOPDeviceModelList",
    "EPDeviceGoOffRoad": "EOPDeviceGoOffRoad",
    "EPDeviceAudibleAlertMode": "EOPDeviceAudibleAlertMode",
    "EPDevDelayLoggerd": "EOPDevDelayLoggerd",
    "EPDeviceAutoShutdownIn": "EOPDeviceAutoShutdownIn",

    # ALCC parameters
    "EPLatALCC": "EOPLatALCC",
    "EPALCCEnabled": "EOPALCCEnabled",
    "EPALCCAllowAlways": "EOPALCCAllowAlways",
    "EPALCCHoldAtStandstill": "EOPALCCHoldAtStandstill",
    "EPALCCBrakeMode": "EOPALCCBrakeMode",
    "EPALCCPersonalityProfile": "EOPALCCPersonalityProfile",
    "EPALCCCustomAggressiveness": "EOPALCCCustomAggressiveness",
    "EPALCCCustomSmoothFactor": "EOPALCCCustomSmoothFactor",

    # Lane change parameters
    "EPAutoLaneChange": "EOPAutoLaneChange",
    "EPLaneChangeDelay": "EOPLaneChangeDelay",
    "EPMinimumLaneWidth": "EOPMinimumLaneWidth",
    "EPOneLaneChange": "EOPOneLaneChange",
    "EPLatLCASpeed": "EOPLatLCASpeed",

    # Controller enables
    "EPDecEnabled": "EOPDecEnabled",
    "EPTSCEnabled": "EOPTSCEnabled",
    "EPTSCUseMap": "EOPTSCUseMap",
    "EPTSCUseVision": "EOPTSCUseVision",
    "EPTSCCalibrate": "EOPTSCCalibrate",
    "EPTSCTargetLatAccel": "EOPTSCTargetLatAccel",
    "EPDLPMode": "EOPDLPMode",
    "EPDLPCurvesEnabled": "EOPDLPCurvesEnabled",
    "EPSOCEnabled": "EOPSOCEnabled",
    "EPConvoyEnabled": "EOPConvoyEnabled",
    "EPLQREnabled": "EOPLQREnabled",
    "EPLCAControllerEnabled": "EOPLCAControllerEnabled",
    "EPRedControllerEnabled": "EOPRedControllerEnabled",
    "EPSOCControllerEnabled": "EOPSOCControllerEnabled",
    "EPPlateEnabled": "EOPPlateEnabled",
    "EPTJAEnabled": "EOPTJAEnabled",
    "EPTJAMaxHoldMinutes": "EOPTJAMaxHoldMinutes",

    # UI parameters
    "EPUIDisplayMode": "EOPUIDisplayMode",
    "EPUIHideHudSpeedKph": "EOPUIHideHudSpeedKph",
    "EPUIRainbow": "EOPUIRainbow",
    "EPUITheme": "EOPUITheme",
    "EPUIAccentColor": "EOPUIAccentColor",
    "EPUIBackgroundOpacity": "EOPUIBackgroundOpacity",
    "EPUIRadarTracks": "EOPUIRadarTracks",
    "EPScreenBrightness": "EOPScreenBrightness",
    "EPTouchEventNode": "EOPTouchEventNode",
    "EPAlertVolumePercent": "EOPAlertVolumePercent",

    # Trip/stats parameters
    "EPTripTotalDistance": "EOPTripTotalDistance",
    "EPTripUptimeOnroad": "EOPTripUptimeOnroad",
    "EPTripTotalDrives": "EOPTripTotalDrives",
    "EPTripTotalOnroadTime": "EOPTripTotalOnroadTime",
    "EPTripCurrentUptimeOnroad": "EOPTripCurrentUptimeOnroad",
    "EPTripCurrentTotalOnroadTime": "EOPTripCurrentTotalOnroadTime",
    "EPTripCurrentEngagementRatio": "EOPTripCurrentEngagementRatio",
    "EPTripLifetimeEngagementRatio": "EOPTripLifetimeEngagementRatio",
    "EPTripLifetimeInterventions": "EOPTripLifetimeInterventions",
    "EPTripCurrentInterventions": "EOPTripCurrentInterventions",

    # Webcam/driver monitoring parameters
    "EPWebcamEnabled": "EOPWebcamEnabled",
    "EPWebcamDevice": "EOPWebcamDevice",
    "EPWebcamResolution": "EOPWebcamResolution",
    "EPWebcamFPS": "EOPWebcamFPS",
    "EPWebcamQuality": "EOPWebcamQuality",
    "EPWebcamThermalProtection": "EOPWebcamThermalProtection",
    "EPWebcamSteeringIntegration": "EOPWebcamSteeringIntegration",
    "EPWebcamFallbackEnabled": "EOPWebcamFallbackEnabled",
    "EPWebcamHealthReport": "EOPWebcamHealthReport",
    "EPWebcamErrorCount": "EOPWebcamErrorCount",
    "EPWebcamFrameCount": "EOPWebcamFrameCount",
    "EPWebcamAvailable": "EOPWebcamAvailable",
    "EPLubanCatVariant": "EOPLubanCatVariant",
    "EPLubanCatCameraNode": "EOPLubanCatCameraNode",
    "EPLubanCatRGAEnabled": "EOPLubanCatRGAEnabled",

    # Driver monitoring
    "EPSteeringShakeEnabled": "EOPSteeringShakeEnabled",
    "EPSteeringShakeSensitivity": "EOPSteeringShakeSensitivity",
    "EPSteeringShakeDecay": "EOPSteeringShakeDecay",
    "EPDriverMonitoringEnabled": "EOPDriverMonitoringEnabled",
    "EPDMModelSize": "EOPDMModelSize",
    "EPDMWarningInterval": "EOPDMWarningInterval",
    "EPDMCriticalTimeout": "EOPDMCriticalTimeout",
    "EPDMThermalProtection": "EOPDMThermalProtection",
    "EPDMSteeringFallback": "EOPDMSteeringFallback",
    "EPAlertSoundEnabled": "EOPAlertSoundEnabled",
    "EPAlertUIEnabled": "EOPAlertUIEnabled",
    "EPAlertHapticEnabled": "EOPAlertHapticEnabled",
    "EPDMHealthReport": "EOPDMHealthReport",
    "EPDMErrorCount": "EOPDMErrorCount",
    "EPDMFrameCount": "EOPDMFrameCount",

    # Camera/hardware parameters
    "EPLeftCameraEnabled": "EOPLeftCameraEnabled",
    "EPLeftCameraAvailable": "EOPLeftCameraAvailable",
    "EPLeftCameraDevicePath": "EOPLeftCameraDevicePath",
    "EPRightCameraEnabled": "EOPRightCameraEnabled",
    "EPRightCameraAvailable": "EOPRightCameraAvailable",
    "EPRightCameraDevicePath": "EOPRightCameraDevicePath",
    "EPSideRadarEnabled": "EOPSideRadarEnabled",
    "EPSideRadarLeftBus": "EOPSideRadarLeftBus",
    "EPSideRadarRightBus": "EOPSideRadarRightBus",
    "EPSideHardwareSwap": "EOPSideHardwareSwap",

    # Vision/tracking parameters
    "EPStereoEnabled": "EOPStereoEnabled",
    "EPStereoAvailable": "EOPStereoAvailable",
    "EPTrackEnabled": "EOPTrackEnabled",
    "EPTrackAvailable": "EOPTrackAvailable",
    "EPPredictEnabled": "EOPPredictEnabled",
    "EPPredictAvailable": "EOPPredictAvailable",
    "EPGridEnabled": "EOPGridEnabled",
    "EPGridAvailable": "EOPGridAvailable",
    "EPGroundEnabled": "EOPGroundEnabled",
    "EPGroundAvailable": "EOPGroundAvailable",
    "EPDebrisEnabled": "EOPDebrisEnabled",
    "EPDebrisAvailable": "EOPDebrisAvailable",
    "EPSidedEnabled": "EOPSidedEnabled",
    "EPSidedAvailable": "EOPSidedAvailable",

    # Misc parameters
    "EPRainSensitivity": "EOPRainSensitivity",
    "EPLonExtRadar": "EOPLonExtRadar",
    "EPAutoDownloadModels": "EOPAutoDownloadModels",
    "EPPersonalityProfile": "EOPPersonalityProfile",
    "EPLatRoadEdgeDetection": "EOPLatRoadEdgeDetection",
    "EPPotholeModelPath": "EOPPotholeModelPath",
    "EPSideCamerasSwapped": "EOPSideCamerasSwapped",
}


def migrate_params(dry_run: bool = False, verbose: bool = False) -> tuple[int, int, int]:
    """
    Migrate EP* parameters to EOP* parameters.

    Args:
        dry_run: If True, don't actually change parameters
        verbose: If True, show detailed output

    Returns:
        (migrated_count, skipped_count, error_count)
    """
    params = Params()
    migrated = 0
    skipped = 0
    errors = 0

    print(f"{'DRY RUN: ' if dry_run else ''}Starting parameter migration EP* → EOP*")
    print(f"Total parameters to check: {len(OLD_TO_NEW)}")
    print()

    for old_key, new_key in sorted(OLD_TO_NEW.items()):
        try:
            # Check if old parameter exists
            value = params.get(old_key)

            if value is None:
                if verbose:
                    print(f"⏭️  Skip: {old_key} (not set)")
                skipped += 1
                continue

            # Check if new parameter already exists
            existing_new = params.get(new_key)
            if existing_new is not None:
                if verbose:
                    print(f"⚠️  Skip: {old_key} → {new_key} (new key already exists)")
                skipped += 1
                continue

            # Perform migration
            if not dry_run:
                params.put(new_key, value)
                params.delete(old_key)

            print(f"✅ {'Would migrate' if dry_run else 'Migrated'}: {old_key} → {new_key}")
            migrated += 1

        except Exception as e:
            print(f"❌ Error migrating {old_key}: {e}")
            errors += 1

    print()
    print("=" * 60)
    print(f"{'DRY RUN ' if dry_run else ''}MIGRATION SUMMARY")
    print("=" * 60)
    print(f"✅ Migrated:     {migrated}")
    print(f"⏭️  Skipped:      {skipped}")
    print(f"❌ Errors:       {errors}")
    print(f"📊 Total checked: {len(OLD_TO_NEW)}")
    print()

    if dry_run:
        print("This was a DRY RUN - no parameters were actually changed.")
        print("Run without --dry-run to perform the migration.")
    else:
        print("Migration complete! Your settings have been preserved.")
        print("Old EP* parameters have been deleted.")

    return migrated, skipped, errors


def main():
    parser = argparse.ArgumentParser(
        description="Migrate EP* parameters to EOP* parameters",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Preview what would be migrated
  python3 tools/migrate_ep_to_eop.py --dry-run --verbose

  # Perform the migration
  python3 tools/migrate_ep_to_eop.py

  # Perform migration with detailed output
  python3 tools/migrate_ep_to_eop.py --verbose
"""
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be migrated without actually doing it"
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Show detailed migration information including skipped parameters"
    )

    args = parser.parse_args()

    try:
        migrated, skipped, errors = migrate_params(
            dry_run=args.dry_run,
            verbose=args.verbose
        )

        # Exit with error code if there were errors
        if errors > 0:
            exit(1)

        # Exit with success
        exit(0)

    except Exception as e:
        print(f"\n❌ Fatal error during migration: {e}")
        exit(1)


if __name__ == "__main__":
    main()
