#!/usr/bin/env python3
"""
LeftD - Left Adjacent Lane Monitoring Daemon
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
    format='%(asctime)s [%(levelname)s] LeftD: %(message)s'
)
logger = logging.getLogger(__name__)


def main():
    """Main entry point for LeftD daemon."""
    try:
        logger.info("Starting LeftD daemon with unified camera HAL")
        
        # Create left camera daemon using the migrated unified implementation
        leftd = create_sidecam("left")
        
        # Configure left-specific settings
        leftd.device_path = os.getenv("LEFT_CAMERA_PATH", "/dev/video2")
        leftd.width = int(os.getenv("LEFT_CAMERA_WIDTH", "1280"))
        leftd.height = int(os.getenv("LEFT_CAMERA_HEIGHT", "720"))
        leftd.fps = int(os.getenv("LEFT_CAMERA_FPS", "20"))
        
        logger.info(f"LeftD configured for device: {leftd.device_path}")
        logger.info(f"Resolution: {leftd.width}x{leftd.height}@{leftd.fps}fps")
        
        # Run the daemon
        return leftd.run()
        
    except KeyboardInterrupt:
        logger.info("LeftD daemon interrupted by user")
        return 0
    except Exception as e:
        logger.error(f"LeftD daemon failed with error: {e}")
        return 1


if __name__ == "__main__":
    exit(main())