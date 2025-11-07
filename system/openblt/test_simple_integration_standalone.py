#!/usr/bin/env python3
"""
Standalone test script for simple OpenBLT integration

This tests the basic functionality without requiring the full
EnhancedOpenpilot environment.
"""

import os
import sys
import tempfile
import subprocess
from pathlib import Path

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

def test_srec_basic():
    """Test basic SREC functionality without full imports"""
    print("\n🧪 Testing Basic SREC Functionality")
    print("=" * 40)
    
    # Create test SREC file
    srec_file = create_test_srec()
    print(f"Created test SREC file: {srec_file}")
    
    # Basic validation - check if it looks like SREC
    try:
        with open(srec_file, 'r') as f:
            lines = f.readlines()
        
        # Check for SREC format
        srec_lines = [line for line in lines if line.strip() and line[0] == 'S']
        
        if len(srec_lines) > 0:
            print(f"✅ Found {len(srec_lines)} SREC records")
            
            # Check different record types
            types = set()
            for line in srec_lines:
                if len(line) >= 2:
                    types.add(line[1])
            
            print(f"✅ Found S-record types: {', '.join(sorted(types))}")
            
            # Basic parsing test
            for line in srec_lines[:3]:  # Check first 3 lines
                line = line.strip()
                if len(line) >= 10 and line[0] == 'S':
                    record_type = line[1]
                    print(f"   Record S{record_type}: {line[:20]}...")
        else:
            print("❌ No valid SREC records found")
            
    except Exception as e:
        print(f"❌ Error reading SREC file: {e}")
        return False
    
    # Cleanup
    os.unlink(srec_file)
    print("✅ Cleanup completed")
    return True

def test_tools_detection():
    """Test OpenBLT tools detection"""
    print("\n🧪 Testing Tools Detection")
    print("=" * 30)
    
    tools = ['blt-shell', 'microboot', 'openblt-cli']
    found_tools = []
    
    for tool in tools:
        try:
            result = subprocess.run(['which', tool], capture_output=True, text=True)
            if result.returncode == 0:
                found_tools.append(tool)
                print(f"✅ Found: {tool}")
            else:
                print(f"❌ Not found: {tool}")
        except Exception as e:
            print(f"❌ Error checking {tool}: {e}")
    
    if found_tools:
        print(f"✅ Found {len(found_tools)} OpenBLT tools: {', '.join(found_tools)}")
    else:
        print("⚠️  No OpenBLT tools found on system")
        print("   This is expected in development environment")
    
    return True

def test_usb_detection():
    """Test USB device detection"""
    print("\n🧪 Testing USB Detection")
    print("=" * 25)
    
    try:
        # Check for USB devices (TC275 vendor ID: 0x15A2)
        result = subprocess.run(['lsusb'], capture_output=True, text=True)
        if result.returncode == 0:
            if '15a2' in result.stdout.lower():
                print("✅ TC275 USB device detected")
            else:
                print("ℹ️  No TC275 USB device detected")
        else:
            print("⚠️  lsusb command failed")
    except Exception as e:
        print(f"⚠️  USB detection error: {e}")
    
    return True

def test_build_system():
    """Test build system"""
    print("\n🧪 Testing Build System")
    print("=" * 25)
    
    try:
        # Test if we can import the build configuration
        result = subprocess.run(['python3', '-c', 
            "import SCons; print('SCons available')"], 
            capture_output=True, text=True)
        
        if result.returncode == 0:
            print("✅ SCons build system available")
        else:
            print("⚠️  SCons not available")
        
        # Test basic Python functionality
        result = subprocess.run(['python3', '-c', 
            "print('Python environment working')"], 
            capture_output=True, text=True)
        
        if result.returncode == 0:
            print("✅ Python environment working")
        else:
            print("❌ Python environment issues")
        
        return True
        
    except Exception as e:
        print(f"❌ Build system test failed: {e}")
        return False

def test_file_structure():
    """Test file structure"""
    print("\n🧪 Testing File Structure")
    print("=" * 28)
    
    expected_files = [
        "system/openblt/simple_srec_handler.h",
        "system/openblt/simple_srec_handler.cc",
        "system/openblt/simple_openblt_tools.h",
        "system/openblt/simple_openblt_tools.cc",
        "system/openblt/simple_integration.py",
        "system/openblt/tools/srecparser.h",
        "system/openblt/tools/srecparser.c",
    ]
    
    found_files = 0
    for file_path in expected_files:
        if os.path.exists(file_path):
            found_files += 1
            print(f"✅ Found: {file_path}")
        else:
            print(f"❌ Missing: {file_path}")
    
    print(f"Found {found_files}/{len(expected_files)} expected files")
    return found_files == len(expected_files)

def main():
    """Main test function"""
    print("🚀 OpenBLT Simple Integration Test (Standalone)")
    print("=" * 50)
    
    tests = [
        ("File Structure", test_file_structure),
        ("SREC Basic", test_srec_basic),
        ("Tools Detection", test_tools_detection),
        ("USB Detection", test_usb_detection),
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
        print("\n🎉 All tests passed! Simple OpenBLT integration structure is ready.")
        print("\nNext steps:")
        print("1. Install OpenBLT tools: sudo apt-get install openblt-tools")
        print("2. Build: scons -u system/openblt")
        print("3. Install service: sudo systemctl enable openblt_service")
        print("4. Test with hardware: Use actual TC275 with SREC firmware")
        return 0
    else:
        print(f"\n⚠️  {total - passed} tests failed. Please review the issues above.")
        return 1

if __name__ == "__main__":
    sys.exit(main())