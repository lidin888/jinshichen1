#!/usr/bin/env python3
"""
Test RK3588 hardware initialization
"""
import sys
sys.path.insert(0, '/home/exo/nagaspilot')

from system.hardware.rk3588.hardware import RK3588Hardware

print("🧪 Testing RK3588 Hardware Initialization")
print("=" * 50)

try:
    # Create RK3588 hardware instance
    hardware = RK3588Hardware()

    print(f"📱 Device type: {hardware.get_device_type()}")
    print(f"📱 Serial: {hardware.get_serial()}")

    # Test hardware initialization
    print("\n🔧 Initializing hardware...")
    hardware.initialize_hardware()

    print("✅ RK3588 hardware initialization completed")

except Exception as e:
    print(f"❌ Hardware initialization failed: {e}")
    import traceback
    traceback.print_exc()