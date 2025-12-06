#!/usr/bin/env python3
"""
RightD - Right Adjacent Lane Monitoring Daemon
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
# NOTE: This temporarily imports from selfdrive.rightd until we finish refactoring
from selfdrive.rightd.rightd import RightDFinal

# Configure logging
logging.basicConfig(
  level=logging.INFO,
  format='%(asctime)s [%(levelname)s] RightD: %(message)s'
)
logger = logging.getLogger(__name__)


def main():
  """Main entry point for RightD daemon."""
  try:
    logger.info("Starting RightD daemon")

    # Use the existing working implementation
    rightd = RightDFinal()

    logger.info(f"RightD configured for device: {rightd.device_path}")
    logger.info(f"Resolution: {rightd.width}x{rightd.height}@{rightd.fps}fps")

    # Run the daemon
    rightd.run()
    return 0

  except KeyboardInterrupt:
    logger.info("RightD daemon interrupted by user")
    return 0
  except SystemExit as e:
    return e.code if isinstance(e.code, int) else 0
  except Exception as e:
    logger.error(f"RightD daemon failed with error: {e}\")\n    return 1\n\n\nif __name__ == \"__main__\":\n  exit(main())\n
