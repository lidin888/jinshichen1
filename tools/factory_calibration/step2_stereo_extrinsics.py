#!/usr/bin/env python3
"""
Factory Stereo Extrinsic Calibration

Calibrates stereo pair extrinsics (R, T, baseline) using synchronized
checkerboard images from both cameras. Requires pre-calibrated intrinsics.

Usage:
  python calibrate_stereo.py \
    --left-camera /dev/video2 \
    --right-camera /dev/video3 \
    --left-calib calib_left.json \
    --right-calib calib_right.json \
    --output stereo_calib.json

Author: EnhancedOpenPilot
Date: 2025-12-06
"""

import argparse
import cv2
import numpy as np
import json
import sys
from pathlib import Path
from typing import Tuple, List

# Checkerboard configuration (should match intrinsic calibration)
CHECKERBOARD_SIZE = (9, 6)
SQUARE_SIZE_MM = 25.0
SQUARE_SIZE_M = SQUARE_SIZE_MM / 1000.0

# Calibration parameters
MIN_STEREO_PAIRS = 15
TARGET_STEREO_PAIRS = 30


class StereoExtrinsicCalibrator:
  """Calibrate stereo camera extrinsics (R, T, baseline)."""

  def __init__(
    self, left_camera: str, right_camera: str, left_calib_path: str, right_calib_path: str, checkerboard_size: Tuple[int, int], square_size_m: float
  ):
    self.left_camera = left_camera
    self.right_camera = right_camera
    self.checkerboard_size = checkerboard_size
    self.square_size_m = square_size_m

    # Load intrinsics
    self.K1, self.dist1, self.size1 = self._load_intrinsics(left_calib_path)
    self.K2, self.dist2, self.size2 = self._load_intrinsics(right_calib_path)

    # Stereo calibration data
    self.objpoints = []
    self.imgpoints_left = []
    self.imgpoints_right = []

    # Stereo parameters
    self.R = None
    self.T = None
    self.E = None
    self.F = None
    self.baseline_m = None

    # Termination criteria
    self.criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 100, 1e-5)

  def _load_intrinsics(self, calib_path: str) -> Tuple[np.ndarray, np.ndarray, Tuple[int, int]]:
    """Load camera intrinsics from JSON."""
    with open(calib_path) as f:
      calib = json.load(f)

    K = np.array([[calib['camera_matrix']['fx'], 0, calib['camera_matrix']['cx']], [0, calib['camera_matrix']['fy'], calib['camera_matrix']['cy']], [0, 0, 1]])

    dist = np.array(
      [calib['distortion']['k1'], calib['distortion']['k2'], calib['distortion']['p1'], calib['distortion']['p2'], calib['distortion'].get('k3', 0.0)]
    )

    size = (calib['image_size']['width'], calib['image_size']['height'])

    return K, dist, size

  def capture_stereo_pairs(self, num_pairs: int = TARGET_STEREO_PAIRS) -> bool:
    """Capture synchronized stereo image pairs."""
    print(f"\n📸 Starting stereo calibration capture")
    print(f"   Left camera: {self.left_camera}")
    print(f"   Right camera: {self.right_camera}")
    print(f"   Target: {num_pairs} synchronized pairs\n")
    print("Instructions:")
    print("  - Position checkerboard visible to BOTH cameras")
    print("  - Press SPACE when corners detected in BOTH views")
    print("  - Move checkerboard to different positions")
    print("  - Press ESC to finish early\n")

    # Open both cameras
    cap_left = cv2.VideoCapture(self.left_camera)
    cap_right = cv2.VideoCapture(self.right_camera)

    if not cap_left.isOpened() or not cap_right.isOpened():
      print("❌ Cannot open stereo cameras")
      return False

    pairs_captured = 0

    # Prepare object points
    objp = np.zeros((self.checkerboard_size[0] * self.checkerboard_size[1], 3), np.float32)
    objp[:, :2] = np.mgrid[0 : self.checkerboard_size[0], 0 : self.checkerboard_size[1]].T.reshape(-1, 2)
    objp *= self.square_size_m

    while pairs_captured < num_pairs:
      ret_l, frame_l = cap_left.read()
      ret_r, frame_r = cap_right.read()

      if not (ret_l and ret_r):
        print("❌ Failed to read stereo frames")
        break

      gray_l = cv2.cvtColor(frame_l, cv2.COLOR_BGR2GRAY)
      gray_r = cv2.cvtColor(frame_r, cv2.COLOR_BGR2GRAY)

      # Find corners in both images
      ret_l_corners, corners_l = cv2.findChessboardCorners(gray_l, self.checkerboard_size, None)
      ret_r_corners, corners_r = cv2.findChessboardCorners(gray_r, self.checkerboard_size, None)

      # Draw previews
      preview_l = frame_l.copy()
      preview_r = frame_r.copy()

      both_detected = ret_l_corners and ret_r_corners

      if ret_l_corners:
        corners_l_refined = cv2.cornerSubPix(gray_l, corners_l, (11, 11), (-1, -1), self.criteria)
        cv2.drawChessboardCorners(preview_l, self.checkerboard_size, corners_l_refined, ret_l_corners)

      if ret_r_corners:
        corners_r_refined = cv2.cornerSubPix(gray_r, corners_r, (11, 11), (-1, -1), self.criteria)
        cv2.drawChessboardCorners(preview_r, self.checkerboard_size, corners_r_refined, ret_r_corners)

      # Status text
      if both_detected:
        status = "BOTH DETECTED - Press SPACE"
        color = (0, 255, 0)
      else:
        status = "Checkerboard must be visible in BOTH cameras"
        color = (0, 0, 255)

      cv2.putText(preview_l, f"LEFT - {status}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
      cv2.putText(preview_r, f"RIGHT - {status}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
      cv2.putText(preview_l, f"Pairs: {pairs_captured}/{num_pairs}", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
      cv2.putText(preview_r, f"Pairs: {pairs_captured}/{num_pairs}", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

      # Show side by side
      combined = np.hstack([preview_l, preview_r])
      cv2.imshow('Stereo Calibration', combined)

      key = cv2.waitKey(1) & 0xFF

      if key == ord(' ') and both_detected:
        self.objpoints.append(objp)
        self.imgpoints_left.append(corners_l_refined)
        self.imgpoints_right.append(corners_r_refined)
        pairs_captured += 1
        print(f"✅ Captured pair {pairs_captured}/{num_pairs}")

      elif key == 27:  # ESC
        print(f"\n⚠️  Finished early with {pairs_captured} pairs")
        break

      elif key == ord('q'):
        print("\n❌ Calibration cancelled")
        cap_left.release()
        cap_right.release()
        cv2.destroyAllWindows()
        return False

    cap_left.release()
    cap_right.release()
    cv2.destroyAllWindows()

    if pairs_captured < MIN_STEREO_PAIRS:
      print(f"\n❌ Not enough pairs! Need at least {MIN_STEREO_PAIRS}, got {pairs_captured}")
      return False

    print(f"\n✅ Captured {pairs_captured} stereo pairs")
    return True

  def calibrate(self) -> bool:
    """Run stereo calibration."""
    if len(self.objpoints) < MIN_STEREO_PAIRS:
      print(f"❌ Need at least {MIN_STEREO_PAIRS} pairs")
      return False

    print("\n🔧 Running stereo calibration...")
    print(f"   Pairs: {len(self.objpoints)}")

    # Stereo calibration flags
    flags = cv2.CALIB_FIX_INTRINSIC  # Use pre-calibrated intrinsics

    ret, K1, d1, K2, d2, self.R, self.T, self.E, self.F = cv2.stereoCalibrate(
      self.objpoints, self.imgpoints_left, self.imgpoints_right, self.K1, self.dist1, self.K2, self.dist2, self.size1, criteria=self.criteria, flags=flags
    )

    if not ret:
      print("❌ Stereo calibration failed")
      return False

    # Compute baseline
    self.baseline_m = float(np.linalg.norm(self.T))

    print(f"\n✅ Stereo calibration complete!")
    print(f"   Baseline: {self.baseline_m * 1000:.2f} mm")
    print(f"   Translation T: [{self.T[0, 0]:.4f}, {self.T[1, 0]:.4f}, {self.T[2, 0]:.4f}]")

    # Check if cameras are approximately parallel
    R_deg = np.degrees(np.arccos((np.trace(self.R) - 1) / 2))
    print(f"   Rotation angle: {R_deg:.2f}°")

    if R_deg < 5.0:
      print("   ✅ Cameras well-aligned (< 5°)")
    else:
      print(f"   ⚠️  Cameras have {R_deg:.2f}° rotation (consider realignment)")

    return True

  def save_calibration(self, output_path: str) -> None:
    """Save stereo calibration to JSON."""
    if self.R is None or self.T is None:
      print("❌ No calibration data to save")
      return

    stereo_data = {
      'left_camera': self.left_camera,
      'right_camera': self.right_camera,
      'rotation_matrix': self.R.tolist(),
      'translation_vector': self.T.tolist(),
      'essential_matrix': self.E.tolist(),
      'fundamental_matrix': self.F.tolist(),
      'baseline_m': float(self.baseline_m),
      'baseline_mm': float(self.baseline_m * 1000),
      'rotation_angle_deg': float(np.degrees(np.arccos((np.trace(self.R) - 1) / 2))),
      'quality': {
        'num_pairs': len(self.objpoints),
        'calibration_valid': True,
      },
    }

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, 'w') as f:
      json.dump(stereo_data, f, indent=2)

    print(f"\n💾 Stereo calibration saved to: {output_path}")


def main():
  parser = argparse.ArgumentParser(description='Stereo extrinsic calibration using checkerboard pattern')
  parser.add_argument('--left-camera', type=str, required=True, help='Left camera device path (e.g., /dev/video2)')
  parser.add_argument('--right-camera', type=str, required=True, help='Right camera device path (e.g., /dev/video3)')
  parser.add_argument('--left-calib', type=str, required=True, help='Left camera intrinsic calibration JSON')
  parser.add_argument('--right-calib', type=str, required=True, help='Right camera intrinsic calibration JSON')
  parser.add_argument('--output', type=str, required=True, help='Output stereo calibration file')
  parser.add_argument('--num-pairs', type=int, default=TARGET_STEREO_PAIRS, help=f'Number of stereo pairs (default: {TARGET_STEREO_PAIRS})')

  args = parser.parse_args()

  # Create calibrator
  calibrator = StereoExtrinsicCalibrator(
    left_camera=args.left_camera,
    right_camera=args.right_camera,
    left_calib_path=args.left_calib,
    right_calib_path=args.right_calib,
    checkerboard_size=CHECKERBOARD_SIZE,
    square_size_m=SQUARE_SIZE_M,
  )

  # Capture stereo pairs
  if not calibrator.capture_stereo_pairs(args.num_pairs):
    print("\n❌ Failed to capture stereo pairs")
    return 1

  # Run calibration
  if not calibrator.calibrate():
    print("\n❌ Stereo calibration failed")
    return 1

  # Save results
  calibrator.save_calibration(args.output)

  print("\n✅ Stereo calibration complete!")
  return 0


if __name__ == "__main__":
  sys.exit(main())
