#!/usr/bin/env python3
"""
Factory Camera Intrinsic Calibration

Calibrates individual camera parameters (K matrix, distortion coefficients) using
checkerboard pattern. Run separately for each camera.

Usage:
  python calibrate_intrinsics.py --camera /dev/video2 --output calib_left.json
  python calibrate_intrinsics.py --camera /dev/video0 --output calib_road.json

Requirements:
  - OpenCV with camera support
  - Checkerboard pattern (9x6 inner corners, 25mm squares)
  - Well-lit environment with minimal glare

Author: EnhancedOpenPilot
Date: 2025-12-06
"""

import argparse
import cv2
import numpy as np
import json
import sys
from pathlib import Path
from typing import List, Tuple, Optional

# Checkerboard configuration
CHECKERBOARD_SIZE = (9, 6)  # Inner corners (width, height)
SQUARE_SIZE_MM = 25.0  # Size of each square in millimeters
SQUARE_SIZE_M = SQUARE_SIZE_MM / 1000.0

# Calibration parameters
MIN_IMAGES = 15  # Minimum images for calibration
TARGET_IMAGES = 30  # Target number of calibration images
MAX_REPROJECTION_ERROR = 0.5  # Maximum acceptable error in pixels


class CameraIntrinsicCalibrator:
  """Calibrate camera intrinsic parameters using checkerboard pattern."""

  def __init__(self, camera_device: str, checkerboard_size: Tuple[int, int], square_size_m: float):
    self.camera_device = camera_device
    self.checkerboard_size = checkerboard_size
    self.square_size_m = square_size_m

    # Calibration data
    self.objpoints = []  # 3D points in real world space
    self.imgpoints = []  # 2D points in image plane
    self.images = []  # Calibration images

    # Camera matrix and distortion
    self.K = None
    self.dist = None
    self.image_size = None
    self.mean_error = None

    # OpenCV termination criteria for corner refinement
    self.criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)

  def capture_calibration_images(self, num_images: int = TARGET_IMAGES) -> bool:
    """
    Capture calibration images interactively.

    Args:
        num_images: Number of images to capture

    Returns:
        True if enough images captured, False otherwise
    """
    print(f"\n📸 Starting calibration image capture from {self.camera_device}")
    print(f"Target: {num_images} images with detected checkerboard")
    print("\nInstructions:")
    print("  - Position checkerboard in view")
    print("  - Press SPACE when corners detected (green)")
    print("  - Move checkerboard to different angles/distances")
    print("  - Press ESC to finish early")
    print("  - Press Q to quit\n")

    cap = cv2.VideoCapture(self.camera_device)
    if not cap.isOpened():
      print(f"❌ Cannot open camera: {self.camera_device}")
      return False

    # Set resolution if needed
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)

    images_captured = 0

    # Prepare object points (0,0,0), (1,0,0), (2,0,0) ..., (8,5,0)
    objp = np.zeros((self.checkerboard_size[0] * self.checkerboard_size[1], 3), np.float32)
    objp[:, :2] = np.mgrid[0 : self.checkerboard_size[0], 0 : self.checkerboard_size[1]].T.reshape(-1, 2)
    objp *= self.square_size_m

    while images_captured < num_images:
      ret, frame = cap.read()
      if not ret:
        print("❌ Failed to read frame")
        break

      gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

      # Find checkerboard corners
      ret_corners, corners = cv2.findChessboardCorners(gray, self.checkerboard_size, None)

      # Draw preview
      preview = frame.copy()
      if ret_corners:
        # Refine corners
        corners_refined = cv2.cornerSubPix(gray, corners, (11, 11), (-1, -1), self.criteria)

        # Draw corners (green = detected)
        cv2.drawChessboardCorners(preview, self.checkerboard_size, corners_refined, ret_corners)
        cv2.putText(preview, "DETECTED - Press SPACE to capture", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
      else:
        cv2.putText(preview, "No checkerboard detected", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)

      # Show progress
      cv2.putText(preview, f"Images: {images_captured}/{num_images}", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

      cv2.imshow('Calibration Capture', preview)

      key = cv2.waitKey(1) & 0xFF

      if key == ord(' ') and ret_corners:
        # Capture image
        self.objpoints.append(objp)
        self.imgpoints.append(corners_refined)
        self.images.append(gray.copy())
        images_captured += 1
        print(f"✅ Captured image {images_captured}/{num_images}")

      elif key == 27:  # ESC
        print(f"\n⚠️  Finished early with {images_captured} images")
        break

      elif key == ord('q'):
        print("\n❌ Calibration cancelled")
        cap.release()
        cv2.destroyAllWindows()
        return False

    cap.release()
    cv2.destroyAllWindows()

    if images_captured < MIN_IMAGES:
      print(f"\n❌ Not enough images! Need at least {MIN_IMAGES}, got {images_captured}")
      return False

    if len(self.images) > 0:
      self.image_size = self.images[0].shape[::-1]

    print(f"\n✅ Captured {images_captured} calibration images")
    return True

  def calibrate(self) -> bool:
    """
    Run camera calibration using captured images.

    Returns:
        True if calibration successful, False otherwise
    """
    if len(self.objpoints) < MIN_IMAGES:
      print(f"❌ Need at least {MIN_IMAGES} images, got {len(self.objpoints)}")
      return False

    print("\n🔧 Running camera calibration...")
    print(f"   Images: {len(self.objpoints)}")
    print(f"   Image size: {self.image_size}")

    # Run calibration
    ret, self.K, self.dist, rvecs, tvecs = cv2.calibrateCamera(self.objpoints, self.imgpoints, self.image_size, None, None)

    if not ret:
      print("❌ Calibration failed")
      return False

    # Compute reprojection error
    total_error = 0
    for i in range(len(self.objpoints)):
      imgpoints2, _ = cv2.projectPoints(self.objpoints[i], rvecs[i], tvecs[i], self.K, self.dist)
      error = cv2.norm(self.imgpoints[i], imgpoints2, cv2.NORM_L2) / len(imgpoints2)
      total_error += error

    self.mean_error = total_error / len(self.objpoints)

    print(f"\n✅ Calibration complete!")
    print(f"   Reprojection error: {self.mean_error:.4f} pixels")

    if self.mean_error < MAX_REPROJECTION_ERROR:
      print(f"   ✅ EXCELLENT quality (<{MAX_REPROJECTION_ERROR}px)")
    elif self.mean_error < 1.0:
      print(f"   ✅ GOOD quality (<1.0px)")
    else:
      print(f"   ⚠️  ACCEPTABLE quality (>{1.0}px) - consider recalibrating")

    return True

  def save_calibration(self, output_path: str) -> None:
    """Save calibration to JSON file."""
    if self.K is None or self.dist is None:
      print("❌ No calibration data to save")
      return

    calib_data = {
      'camera_device': self.camera_device,
      'camera_matrix': {
        'fx': float(self.K[0, 0]),
        'fy': float(self.K[1, 1]),
        'cx': float(self.K[0, 2]),
        'cy': float(self.K[1, 2]),
      },
      'distortion': {
        'k1': float(self.dist[0, 0]),
        'k2': float(self.dist[0, 1]),
        'p1': float(self.dist[0, 2]),
        'p2': float(self.dist[0, 3]),
        'k3': float(self.dist[0, 4]) if len(self.dist[0]) > 4 else 0.0,
      },
      'image_size': {
        'width': int(self.image_size[0]),
        'height': int(self.image_size[1]),
      },
      'checkerboard': {
        'size': list(self.checkerboard_size),
        'square_size_mm': float(self.square_size_m * 1000),
      },
      'quality': {
        'num_images': len(self.objpoints),
        'reprojection_error_px': float(self.mean_error),
        'calibration_valid': self.mean_error < MAX_REPROJECTION_ERROR,
      },
      'calibration_date': str(Path(__file__).stat().st_mtime),
    }

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, 'w') as f:
      json.dump(calib_data, f, indent=2)

    print(f"\n💾 Calibration saved to: {output_path}")
    print(f"\n📊 Camera Matrix (K):")
    print(f"   fx = {calib_data['camera_matrix']['fx']:.2f} pixels")
    print(f"   fy = {calib_data['camera_matrix']['fy']:.2f} pixels")
    print(f"   cx = {calib_data['camera_matrix']['cx']:.2f} pixels")
    print(f"   cy = {calib_data['camera_matrix']['cy']:.2f} pixels")


def main():
  parser = argparse.ArgumentParser(description='Camera intrinsic calibration using checkerboard pattern')
  parser.add_argument('--camera', type=str, required=True, help='Camera device path (e.g., /dev/video2)')
  parser.add_argument('--output', type=str, required=True, help='Output calibration file (e.g., calib_left.json)')
  parser.add_argument('--num-images', type=int, default=TARGET_IMAGES, help=f'Number of calibration images (default: {TARGET_IMAGES})')
  parser.add_argument('--checkerboard-width', type=int, default=CHECKERBOARD_SIZE[0], help=f'Checkerboard width in corners (default: {CHECKERBOARD_SIZE[0]})')
  parser.add_argument('--checkerboard-height', type=int, default=CHECKERBOARD_SIZE[1], help=f'Checkerboard height in corners (default: {CHECKERBOARD_SIZE[1]})')
  parser.add_argument('--square-size-mm', type=float, default=SQUARE_SIZE_MM, help=f'Square size in mm (default: {SQUARE_SIZE_MM})')

  args = parser.parse_args()

  # Create calibrator
  checkerboard_size = (args.checkerboard_width, args.checkerboard_height)
  square_size_m = args.square_size_mm / 1000.0

  calibrator = CameraIntrinsicCalibrator(camera_device=args.camera, checkerboard_size=checkerboard_size, square_size_m=square_size_m)

  # Capture images
  if not calibrator.capture_calibration_images(args.num_images):
    print("\n❌ Failed to capture calibration images")
    return 1

  # Run calibration
  if not calibrator.calibrate():
    print("\n❌ Calibration failed")
    return 1

  # Save results
  calibrator.save_calibration(args.output)

  print("\n✅ Calibration complete!")
  return 0


if __name__ == "__main__":
  sys.exit(main())
