#!/usr/bin/env python3
"""
Calibration Validation Script

Checks factory calibration vs runtime calibration for divergence.
Provides recommendations for user action.

Usage:
  python validate_calibration.py

Author: EnhancedOpenPilot
Date: 2025-12-06
"""

import json
from pathlib import Path
from openpilot.common.params import Params


def load_factory_calibration():
  """Load factory calibration if available."""
  calib_dir = Path("/data/calibration")

  if not calib_dir.exists():
    return None

  stereo_path = calib_dir / "stereo_calibration.json"
  if not stereo_path.exists():
    return None

  with open(stereo_path) as f:
    return json.load(f)


def get_runtime_params():
  """Get runtime calibration params."""
  params = Params()

  # Get divergence data from stereod
  divergence_pct = params.get("StereoDivergencePct", encoding='utf-8')
  divergence_status = params.get("StereoDivergenceStatus", encoding='utf-8')
  factory_baseline = params.get("StereoFactoryBaseline", encoding='utf-8')
  runtime_baseline = params.get("StereoRuntimeBaseline", encoding='utf-8')

  if not all([divergence_pct, divergence_status]):
    return None

  return {
    'divergence_pct': float(divergence_pct),
    'status': divergence_status,
    'factory_baseline_mm': float(factory_baseline) if factory_baseline else None,
    'runtime_baseline_mm': float(runtime_baseline) if runtime_baseline else None,
  }


def main():
  print("\n" + "=" * 70)
  print("  CALIBRATION VALIDATION REPORT")
  print("=" * 70 + "\n")

  # Check factory calibration
  factory_cal = load_factory_calibration()
  if factory_cal:
    print("✅ Factory Calibration: PRESENT")
    print(f"   Baseline: {factory_cal['baseline_mm']:.2f}mm")
    print(f"   Rotation: {factory_cal['rotation_angle_deg']:.2f}°")
  else:
    print("❌ Factory Calibration: NOT FOUND")
    print("   Using assumed values (less accurate)")
    print("   Recommendation: Run factory calibration\n")
    return

  # Check runtime calibration
  runtime_data = get_runtime_params()
  if not runtime_data:
    print("\n⏳ Runtime Calibration: NOT YET CONVERGED")
    print("   Drive for 5-10 minutes to calibrate\n")
    return

  # Report divergence
  print(f"\n📊 Calibration Divergence: {runtime_data['divergence_pct']:.1f}%")
  print(f"   Factory baseline: {runtime_data['factory_baseline_mm']:.2f}mm")
  print(f"   Runtime baseline: {runtime_data['runtime_baseline_mm']:.2f}mm")

  status = runtime_data['status']

  if status == "normal":
    print("\n✅ STATUS: NORMAL")
    print("   Calibrations agree within expected tolerance")
    print("   No action needed\n")

  elif status == "warning":
    print("\n⚠️  STATUS: WARNING")
    print("   Moderate divergence detected")
    print("   Possible causes:")
    print("   - Minor camera mounting variation")
    print("   - Environmental factors")
    print("   Recommendation: Monitor, recalibrate if persists\n")

  elif status == "error":
    print("\n❌ STATUS: ERROR")
    print("   Significant divergence detected!")
    print("   Possible causes:")
    print("   - Factory calibration incorrect")
    print("   - Camera hardware moved")
    print("   - Lens damage")
    print(f"   \ud83d\udd27 RECOMMENDED ACTION:")
    print("   1. Check camera mounting (should be 80mm ± 1mm)")
    print("   2. Re-run factory calibration")
    print("   3. Verify hardware integrity\n")

  else:  # critical
    print("\n\ud83d\udea8 STATUS: CRITICAL")
    print("   MASSIVE divergence detected!")
    print("   \ud83d\udea8 IMMEDIATE ACTION REQUIRED:")
    print("   1. DO NOT USE until recalibrated")
    print("   2. Check if cameras physically moved")
    print("   3. Re-run complete factory calibration")
    print("   4. Inspect hardware for damage\n")


if __name__ == "__main__":
  main()
