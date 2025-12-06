#!/usr/bin/env python3
"""
LeftD - Left Adjacent Lane Monitoring Daemon
Uses unified camera HAL with AXCL PCIe acceleration.
"""

import os
import sys
import logging

# Add openpilot to path if needed
if __name__ == "__main__":
  sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../..'))

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog

# Import the existing working implementation
# NOTE: This temporarily imports from selfdrive.leftd until we finish refactoring
from selfdrive.leftd.leftd import LeftDFinal

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] LeftD: %(message)s')
logger = logging.getLogger(__name__)


def main():
  """Main entry point for LeftD daemon."""
  try:
    logger.info("Starting LeftD daemon")

    # Use the existing working implementation
    leftd = LeftDFinal()

    logger.info(f"LeftD configured for device: {leftd.device_path}")
    logger.info(f"Resolution: {leftd.width}x{leftd.height}@{leftd.fps}fps")

    # Run the daemon
    leftd.run()
    return 0

  except KeyboardInterrupt:
    logger.info("LeftD daemon interrupted by user")
    return 0
  except SystemExit as e:
    return e.code if isinstance(e.code, int) else 0
  except Exception as e:
    logger.error(f"LeftD daemon failed with error: {e}")
    return 1


if __name__ == "__main__":
  exit(main())
