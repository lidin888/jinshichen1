#!/usr/bin/env python3
"""
Factory Calibration Wizard - Guided Workflow

Interactive tool that guides you through the complete camera calibration process:
1. Camera intrinsic calibration (4 cameras)
2. Stereo extrinsic calibration (stereo pair)
3. Deployment to device

Usage:
  python calibrate.py

Author: EnhancedOpenPilot
Date: 2025-12-06
"""

    print("=" * 70 + "\n")

  def run_command(self, cmd: list) -> bool:
    """Run command and return success status."""
    try:
      result = subprocess.run(cmd, check=True)
      return result.returncode == 0
    except subprocess.CalledProcessError:
      return False
    except KeyboardInterrupt:
      print("\n\n⚠️  Cancelled by user")
      return False

  def step1_generate_pattern(self):
    """Step 1: Generate checkerboard pattern."""
    self.print_header("STEP 1: Generate Calibration Pattern")

    print("This will create a checkerboard pattern for calibration.")
    print("\nPattern specifications:")
    print("  - Size: 10×7 squares (9×6 inner corners)")
    print("  - Square size: 25mm")
    print("  - Output: checkerboard.pdf\n")

    response = input("Generate pattern? [Y/n]: ").strip().lower()
    if response in ['n', 'no']:
      print("⏭️  Skipping pattern generation")
      return

    pattern_path = self.output_dir / "checkerboard.pdf"
    cmd = [sys.executable, str(self.script_dir / "generate_pattern.py"), "--output", str(pattern_path), "--width", "10", "--height", "7", "--square-mm", "25"]

    if self.run_command(cmd):
      print(f"\n✅ Pattern generated: {pattern_path}")
      print("\n📋 PRINT INSTRUCTIONS:")
      print("  1. Print at 300 DPI (NO SCALING!)")
      print("  2. Verify square size: 25mm ±0.5mm")
      print("  3. Mount on flat rigid surface (foam board)")
      print("  4. Laminate for durability")
      input("\n👆 Press Enter when pattern is ready...")
    else:
      print("\n❌ Pattern generation failed")
      sys.exit(1)

  def step2_camera_intrinsics(self):
    """Step 2: Calibrate camera intrinsics."""
    self.print_header("STEP 2: Camera Intrinsic Calibration")

    print("Calibrate each camera's internal parameters:")
    print("  - Focal length (fx, fy)")
    print("  - Principal point (cx, cy)")
    print("  - Lens distortion (k1, k2, k3, p1, p2)\n")

    for name, device in self.cameras.items():
      print(f"\n{'─' * 70}")
      print(f"📷 Calibrating: {name.upper()} ({device})")
      print(f"{'─' * 70}\n")

      response = input(f"Calibrate {name}? [Y/n]: ").strip().lower()
      if response in ['n', 'no']:
        print(f"⏭️  Skipping {name}")
        continue

      output_file = self.output_dir / f"{name}_intrinsic.json"
      cmd = [sys.executable, str(self.script_dir / "step1_camera_intrinsics.py"), "--camera", device, "--output", str(output_file), "--num-images", "30"]

      if self.run_command(cmd):
        self.calibration_files[name] = output_file
        print(f"\n✅ {name} calibrated: {output_file}")
      else:
        print(f"\n❌ {name} calibration failed")
        response = input("Continue anyway? [y/N]: ").strip().lower()
        if response not in ['y', 'yes']:
          sys.exit(1)

    print("\n✅ All camera intrinsics calibrated!")

  def step3_stereo_extrinsics(self):
    """Step 3: Calibrate stereo extrinsics."""
    self.print_header("STEP 3: Stereo Extrinsic Calibration")

    print("Calibrate stereo pair geometry:")
    print("  - Rotation matrix R (3×3)")
    print("  - Translation vector T (3×1)")
    print("  - Baseline (distance between cameras)\n")

    # Check if stereo intrinsics exist
    if 'stereo_left' not in self.calibration_files or 'stereo_right' not in self.calibration_files:
      print("❌ Missing stereo camera intrinsics!")
      print("   You need to calibrate both stereo_left and stereo_right first.")
      return

    response = input("Calibrate stereo extrinsics? [Y/n]: ").strip().lower()
    if response in ['n', 'no']:
      print("⏭️  Skipping stereo extrinsics")
      return

    output_file = self.output_dir / "stereo_extrinsic.json"
    cmd = [
      sys.executable,
      str(self.script_dir / "step2_stereo_extrinsics.py"),
      "--left-camera",
      self.cameras['stereo_left'],
      "--right-camera",
      self.cameras['stereo_right'],
      "--left-calib",
      str(self.calibration_files['stereo_left']),
      "--right-calib",
      str(self.calibration_files['stereo_right']),
      "--output",
      str(output_file),
      "--num-pairs",
      "30",
    ]

    if self.run_command(cmd):
      self.calibration_files['stereo'] = output_file
      print(f"\n✅ Stereo extrinsics calibrated: {output_file}")
    else:
      print("\n❌ Stereo calibration failed")

  def step4_deploy(self):
    """Step 4: Deploy calibration to device."""
    self.print_header("STEP 4: Deploy Calibration")

    print("Deploy calibration files to /data/calibration/ on device.\n")

    # Show deployment mapping
    print("📋 File deployment mapping:")
    mapping = {
      'road_intrinsic.json': 'camera_intrinsics_video0.json',
      'wide_intrinsic.json': 'camera_intrinsics_video1.json',
      'stereo_left_intrinsic.json': 'camera_intrinsics_video2.json',
      'stereo_right_intrinsic.json': 'camera_intrinsics_video3.json',
      'stereo_extrinsic.json': 'stereo_calibration.json',
    }

    for src, dst in mapping.items():
      status = "✅" if (self.output_dir / src).exists() else "❌"
      print(f"  {status} {src:30s} → {dst}")

    print("\n📝 Manual deployment steps:")
    print("  1. ssh comma@<device-ip>")
    print("  2. mkdir -p /data/calibration")
    print("  3. Copy files with correct names:")

    for src, dst in mapping.items():
      src_path = self.output_dir / src

      self.print_header("🎉 CALIBRATION COMPLETE!")
      print("All calibration steps finished successfully.\n")
      print("📁 Calibration files saved to:", self.output_dir.absolute())
      print("\n👉 Next: Deploy calibration to your device")
      print("   See deployment instructions above.\n")

    except KeyboardInterrupt:
      print("\n\n⚠️  Calibration interrupted by user")
      sys.exit(1)
    except Exception as e:
      print(f"\n❌ Calibration failed: {e}")
      sys.exit(1)


def main():
  wizard = CalibrationWizard()
  wizard.run()


if __name__ == "__main__":
  main()
