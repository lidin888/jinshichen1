#!/usr/bin/env python3
"""
Basic SocketCAN functionality test for RK3588
Tests the core SocketPanda implementation
"""
import sys
import os

# Add the current directory to Python path
sys.path.insert(0, '/home/exo/nagaspilot')

try:
    from selfdrive.socketcan.can_detection import detect_socketcan_interfaces, get_can_interface_status
    from selfdrive.socketcan.socketpanda import SocketPanda

    print("🧪 Testing SocketCAN Basic Functionality")
    print("=" * 50)

    # Test 1: CAN interface detection
    print("📡 Test 1: CAN Interface Detection")
    interfaces = detect_socketcan_interfaces()
    print(f"   Found interfaces: {interfaces}")

    status = get_can_interface_status()
    for interface, info in status.items():
        print(f"   {interface}: {'✅ UP' if info['up'] else '❌ DOWN'} | {'✅ EXISTS' if info['exists'] else '❌ MISSING'}")

    if not interfaces:
        print("❌ No CAN interfaces found - check hardware initialization")
        sys.exit(1)

    # Test 2: SocketPanda creation
    print("\n🐼 Test 2: SocketPanda Creation")
    try:
        panda = SocketPanda(interface=interfaces[0], bus=0)
        print(f"   ✅ Created SocketPanda for {interfaces[0]}")
        print(f"   📊 Serial: {panda.get_serial()}")
        print(f"   📊 Version: {panda.get_version()}")
        print(f"   📊 Has OBD: {panda.has_obd()}")

        # Test basic operations
        panda.set_safety_mode(0)
        print("   ✅ Safety mode set")

        # Test CAN clear
        panda.can_clear(0)
        print("   ✅ CAN clear successful")

        print("   ✅ SocketPanda basic operations successful")

    except Exception as e:
        print(f"   ❌ SocketPanda creation failed: {e}")
        sys.exit(1)

    print("\n🎉 All basic SocketCAN tests passed!")
    print("✅ Ready for production implementation")

except ImportError as e:
    print(f"❌ Import error: {e}")
    print("🔧 Make sure all SocketCAN files are properly created")
    sys.exit(1)
except Exception as e:
    print(f"❌ Test failed: {e}")
    sys.exit(1)