#!/usr/bin/env python3
"""Manual test script for PWM fan control.

Tests the fan control implementation without circular import issues.
"""

import time
from pathlib import Path


def test_pwm_fan():
  """Test PWM fan control using sysfs interface."""
  pwm_chip = 0
  pwm_channel = 0
  pwm_period_ns = 25000  # 40 kHz

  pwm_base = Path(f"/sys/class/pwm/pwmchip{pwm_chip}")
  pwm_path = pwm_base / f"pwm{pwm_channel}"

  print("=== PWM Fan Control Test ===")
  print(f"PWM chip: {pwm_base}")
  print(f"PWM channel: {pwm_channel}")

  # Check if PWM chip exists
  if not pwm_base.exists():
    print(f"❌ PWM chip not found at {pwm_base}")
    return False

  print(f"✅ PWM chip found")

  try:
    # Export PWM channel
    if not pwm_path.exists():
      print(f"Exporting PWM channel {pwm_channel}...")
      (pwm_base / "export").write_text(str(pwm_channel))
      time.sleep(0.2)

    if not pwm_path.exists():
      print(f"❌ Failed to export PWM channel")
      return False

    print(f"✅ PWM channel exported")

    # Set period
    print(f"Setting period to {pwm_period_ns} ns (40 kHz)...")
    (pwm_path / "period").write_text(str(pwm_period_ns))
    print(f"✅ Period set")

    # Test different fan speeds
    test_speeds = [0, 25, 50, 75, 100]
    for speed in test_speeds:
      duty_cycle_ns = int(pwm_period_ns * speed / 100.0)
      print(f"\nSetting fan speed to {speed}% (duty={duty_cycle_ns}ns)...")

      # Set duty cycle
      (pwm_path / "duty_cycle").write_text(str(duty_cycle_ns))

      # Enable/disable based on speed
      enable_val = "1" if speed > 0 else "0"
      (pwm_path / "enable").write_text(enable_val)

      print(f"✅ Fan at {speed}%")
      time.sleep(2)

    # Cleanup - turn off fan
    print("\nCleaning up...")
    (pwm_path / "duty_cycle").write_text("0")
    (pwm_path / "enable").write_text("0")
    print("✅ Fan stopped")

    return True

  except Exception as e:
    print(f"❌ Error during test: {e}")
    return False


if __name__ == "__main__":
  success = test_pwm_fan()
  exit(0 if success else 1)
