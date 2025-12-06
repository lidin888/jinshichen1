#!/usr/bin/env python3
"""
RightD - Right Adjacent Lane Monitoring Daemon  
Migrated to unified Camera HAL with AXCL PCIe acceleration.
"""

import os
import sys
import logging
from pathlib import Path

# Add openpilot to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../..'))

from selfdrive.sidecam.sidecam_migrated import create_sidecam

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] RightD: %(message)s'
)
logger = logging.getLogger(__name__)


def main():
    """Main entry point for RightD daemon."""
    try:
        logger.info("Starting RightD daemon with unified camera HAL")
        
        # Create right camera daemon using the migrated unified implementation
        rightd = create_sidecam("right")
        
        # Configure right-specific settings
        rightd.device_path = os.getenv("RIGHT_CAMERA_PATH", "/dev/video3")
        rightd.width = int(os.getenv("RIGHT_CAMERA_WIDTH", "1280"))
        rightd.height = int(os.getenv("RIGHT_CAMERA_HEIGHT", "720"))
        rightd.fps = int(os.getenv("RIGHT_CAMERA_FPS", "20"))
        
        logger.info(f"RightD configured for device: {rightd.device_path}")
        logger.info(f"Resolution: {rightd.width}x{rightd.height}@{rightd.fps}fps")
        
        # Run the daemon
        return rightd.run()
        
    except KeyboardInterrupt:
        logger.info("RightD daemon interrupted by user")
        return 0
    except Exception as e:
        logger.error(f"RightD daemon failed with error: {e}")
        return 1


if __name__ == "__main__":
    exit(main())