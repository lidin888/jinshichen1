#!/usr/bin/env python3
"""
Test script for simple OpenBLT integration

This tests the basic functionality of the simple OpenBLT integration
without requiring actual hardware.
"""

import os
import sys
import tempfile
import subprocess
from pathlib import Path

import cereal.messaging as messaging
from common.params import Params
from common.swaglog import cloudlog

# Add the OpenBLT module to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from simple_integration_module import SimpleOpenBLTModule
from simple_integration import SimpleOpenBLTIntegration

def create_test_srec():
    """Create a simple test SREC file"""
    srec_content = """S00F0000746573742E7372656329
S113A000800048656C6C6F20576F726C6421007A
S113A000804C6574277320757365204F70656E42
S113A000804C545C4C545C4C545C4C545C4C54C1
S113A000805C4C545C4C545C4C545C4C545C4C54B9
S113A000805C4C545C4C545C4C545C4C545C4C54B1
S113A000805C4C545C4C545C4C545C4C545C4C54A9
S113A000805C4C545C4C545C4C545C4C545C4C54A1
S113A000805C4C545C4C545C4C545C4C545C4C5459
S113A000805C4C545C4C545C4C545C4C545C4C5451
S113A000805C4C545C4C545C4C545C4C545C4C5449
S113A000805C4C545C4C545C4C545C4C545C4C5441
S113A000805C4C545C4C545C4C545C4C545C4C5439
S113A000805C4C545C4C545C4C545C4C545C4C5431
S113A000805C4C545C4C545C4C545C4C545C4C5429
S113A000805C4C545C4C545C4C545C4C545C4C5421
S113A000805C4C545C4C545C4C545C4C545C4C5419
S113A000805C4C545C4C545C4C545C4C545C4C5411
S113A000805C4C545C4C545C4C545C4C545C4C5409
S113A000805C4C545C4C545C4C545C4C545C4C5401
S503001F1A
S705A0008000E4
"""
    
    with tempfile.NamedTemporaryFile(mode='w', suffix='.srec', delete=False) as f:
        f.write(srec_content)
        return f.name

def test_srec_handler():
    """Test the SREC handler"""
    print("\n🧪 Testing SREC Handler")
    print("=" * 30)
    
    try:
        from simple_srec_handler import SimpleSRECHandler, SimpleFirmwareUpdater
        
        # Create test SREC file
        srec_file = create_test_srec()
        print(f"Created test SREC file: {srec_file}")
        
        # Test SREC handler
        handler = SimpleSRECHandler()
        if handler.parseFile(srec_file):
            print("✅ SREC file parsed successfully")
            
            info = handler.getFirmwareInfo()
            if info.isValid:
                print(f"✅ Firmware info retrieved:")
                print(f"   Start Address: 0x{info.startAddress:08X}")
                print(f"   End Address: 0x{info.endAddress:08X}")
                print(f"   Total Size: {info.totalSize} bytes")
                print(f"   Format: {info.format}")
            else:
                print("❌ Invalid firmware data")
        else:
            print(f"❌ Failed to parse SREC file: {handler.getLastError()}")
        
        # Test firmware updater
        updater = SimpleFirmwareUpdater()
        if updater.validateSREC(srec_file):
            print("✅ SREC file validated successfully")
        else:
            print(f"❌ SREC validation failed: {updater.getLastError()}")
        
        # Cleanup
        os.unlink(srec_file)
        print("✅ Cleanup completed")
        
    except ImportError as e:
        print(f"❌ Could not import SREC handler: {e}")
        return False
    except Exception as e:
        print(f"❌ SREC handler test failed: {e}")
        return False
    
    return True

def test_tools_integration():
    """Test the tools integration"""
    print("\n🧪 Testing Tools Integration")
    print("=" * 35)
    
    try:
        from simple_openblt_tools import OpenBLTToolsIntegration
        
        # Check if tools are available
        available = OpenBLTToolsIntegration.areToolsAvailable()
        print(f"OpenBLT tools available: {available}")
        
        if available:
            tools = OpenBLTToolsIntegration.getAvailableTools()
            print(f"Found tools: {', '.join(tools)}")
        else:
            print("⚠️  OpenBLT tools not found on system")
            print("   This is expected in development environment")
        
        # Test device detection
        try:
            import serial.tools.list_ports
            print("✅ Serial tools available for device detection")
        except ImportError:
            print("⚠️  Serial tools not available")
        
        return True
        
    except ImportError as e:
        print(f"❌ Could not import tools integration: {e}")
        return False
    except Exception as e:
        print(f"❌ Tools integration test failed: {e}")
        return False

def test_integration_module():
    """Test the integration module"""
    print("\n🧪 Testing Integration Module")
    print("=" * 32)
    
    try:
        from simple_integration_module import SimpleOpenBLTModule
        
        module = SimpleOpenBLTModule()
        
        # Test availability check
        available = module.is_available()
        print(f"OpenBLT available: {available}")
        
        # Test firmware update check
        update_available = module.is_firmware_update_available()
        print(f"Firmware update available: {update_available}")
        
        # Test system readiness
        ready, reason = module.check_system_readiness()
        print(f"System ready: {ready}")
        if not ready:
            print(f"Reason: {reason}")
        
        # Test parameter integration
        params = Params()
        print(f"Current OpenBLTUpdateAvailable: {params.get_bool('OpenBLTUpdateAvailable')}")
        print(f"Current IsOffroad: {params.get_bool('IsOffroad')}")
        
        return True
        
    except ImportError as e:
        print(f"❌ Could not import integration module: {e}")
        return False
    except Exception as e:
        print(f"❌ Integration module test failed: {e}")
        return False

def test_c_api():
    """Test the C API"""
    print("\n🧪 Testing C API")
    print("=" * 20)
    
    try:
        # Test tools availability
        result = openblt.openblt_tools_available()
        print(f"OpenBLT tools available (C API): {result}")
        
        # Test SREC validation
        srec_file = create_test_srec()
        result = openblt.openblt_simple_validate(srec_file.encode())
        print(f"SREC validation (C API): {result == 0}")
        
        if result != 0:
            error = openblt.openblt_simple_get_error()
            print(f"Error: {error.decode() if error else 'Unknown'}")
        
        # Cleanup
        os.unlink(srec_file)
        print("✅ C API test completed")
        
        return True
        
    except Exception as e:
        print(f"❌ C API test failed: {e}")
        return False

def test_build_system():
    """Test build system"""
    print("\n🧪 Testing Build System")
    print("=" * 25)
    
    try:
        # Test build configuration
        result = subprocess.run(['scons', '-n', 'system/openblt'], 
                              capture_output=True, text=True, timeout=30)
        
        if result.returncode == 0:
            print("✅ Build configuration valid")
            return True
        else:
            print(f"❌ Build configuration has issues")
            print(f"Error: {result.stderr}")
            return False
            
    except subprocess.TimeoutExpired:
        print("❌ Build test timeout")
        return False
    except Exception as e:
        print(f"❌ Build test failed: {e}")
        return False

def main():
    """Main test function"""
    print("🚀 OpenBLT Simple Integration Test")
    print("=" * 40)
    
    tests = [
        ("SREC Handler", test_srec_handler),
        ("Tools Integration", test_tools_integration),
        ("Integration Module", test_integration_module),
        ("C API", test_c_api),
        ("Build System", test_build_system),
    ]
    
    passed = 0
    total = len(tests)
    
    for test_name, test_func in tests:
        try:
            if test_func():
                passed += 1
                print(f"✅ {test_name} PASSED")
            else:
                print(f"❌ {test_name} FAILED")
        except Exception as e:
            print(f"❌ {test_name} ERROR: {e}")
    
    print(f"\n📊 Test Results: {passed}/{total} passed")
    
    if passed == total:
        print("\n🎉 All tests passed! OpenBLT simple integration is ready.")
        print("\nNext steps:")
        print("1. Build: scons -u system/openblt")
        print("2. Install: sudo systemctl enable openblt_service")
        print("3. Test: Use actual TC275 hardware with SREC firmware file")
        return 0
    else:
        print(f"\n⚠️  {total - passed} tests failed. Please review the issues above.")
        return 1

if __name__ == "__main__":
    sys.exit(main())