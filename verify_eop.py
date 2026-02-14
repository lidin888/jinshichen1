#!/usr/bin/env python3
import sys
import os
import unittest
from unittest.mock import MagicMock, patch

# Add project root to path
sys.path.append("/home/vcar/enhancedopenpilot")

# Mock openpilot dependencies that might not exist in this environment
sys.modules['cereal'] = MagicMock()
sys.modules['cereal.messaging'] = MagicMock()
sys.modules['openpilot.common.params'] = MagicMock()
sys.modules['openpilot.common.realtime'] = MagicMock()
sys.modules['openpilot.common.swaglog'] = MagicMock()
sys.modules['openpilot.selfdrive.modeld.constants'] = MagicMock()


class TestEOPComponents(unittest.TestCase):
  def test_import_eop_externald(self):
    """Test if eop_externald can be imported."""
    try:
      from selfdrive.externald import eop_externald

      print("  eop_externald imported OK")
    except ImportError as e:
      self.fail(f"Failed to import eop_externald: {e}")

  def test_import_eop_udp_parser(self):
    """Test if eop_udp_parser can be imported."""
    try:
      from selfdrive.externald import eop_udp_parser

      print("  eop_udp_parser imported OK")
    except ImportError as e:
      self.fail(f"Failed to import eop_udp_parser: {e}")


if __name__ == '__main__':
  unittest.main()
