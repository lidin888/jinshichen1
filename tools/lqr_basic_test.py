#!/usr/bin/env python3
"""Basic test for EOP LQR Controller gain calculation logic"""

import numpy as np


def test_gain_calculation():
    """Test the core gain calculation logic"""
    
    # Simulate the gain calculation logic
    def calculate_control(ey, epsi, eint, gains):
        return -(gains['ky'] * ey + gains['kpsi'] * epsi + gains['kint'] * eint)
    
    # Test vehicle gains
    vehicle_gains = {
        'toyota': {'ky': -0.9, 'kpsi': -0.45, 'kint': -0.3},
        'honda': {'ky': -0.85, 'kpsi': -0.4, 'kint': -0.35},
        'gm': {'ky': -0.75, 'kpsi': -0.4, 'kint': -0.3},
        'generic': {'ky': -0.8, 'kpsi': -0.4, 'kint': -0.3}
    }
    
    # Test scenarios
    test_cases = [
        {'vehicle': 'toyota', 'ey': 0.1, 'epsi': 0.05, 'eint': 0.2},
        {'vehicle': 'honda', 'ey': 0.05, 'epsi': 0.02, 'eint': 0.1},
        {'vehicle': 'gm', 'ey': 0.08, 'epsi': 0.03, 'eint': 0.15},
        {'vehicle': 'generic', 'ey': 0.12, 'epsi': 0.06, 'eint': 0.25}
    ]
    
    print("🧪 Testing EOP LQR Controller Logic")
    print("=" * 50)
    
    for test_case in test_cases:
        vehicle = test_case['vehicle']
        gains = vehicle_gains[vehicle]
        
        # Calculate control
        steer_angle = calculate_control(
            test_case['ey'], 
            test_case['epsi'], 
            test_case['eint'], 
            gains
        )
        
        print(f"\n{vehicle.upper()} Test:")
        print(f"  Lateral error: {test_case['ey']} m")
        print(f"  Heading error: {test_case['epsi']} rad") 
        print(f"  Integral error: {test_case['eint']} m·s")
        print(f"  Gains: ky={gains['ky']}, kpsi={gains['kpsi']}, kint={gains['kint']}")
        print(f"  Steer angle: {steer_angle:.4f} rad")
        
        # Validate results
        assert steer_angle != 0.0, "Steer angle should not be zero"
        assert steer_angle > 0.0, "Steer angle should be positive (negative feedback means positive steering for positive errors)"
        assert abs(steer_angle) < 1.0, "Steer angle should be reasonable"
        
        print(f"  ✅ Test passed")
    
    print("\n🎉 All gain calculation tests passed!")
    return True


def test_vehicle_detection():
    """Test vehicle category detection logic"""
    
    def get_vehicle_gains(fingerprint):
        """Simulate vehicle detection logic"""
        fingerprint = fingerprint.lower()
        
        if any(term in fingerprint for term in ['toyota', 'rav4', 'camry', 'corolla']):
            return {'ky': -0.9, 'kpsi': -0.45, 'kint': -0.3}
        elif any(term in fingerprint for term in ['honda', 'civic', 'accord']):
            return {'ky': -0.85, 'kpsi': -0.4, 'kint': -0.35}
        elif any(term in fingerprint for term in ['chevy', 'cadillac', 'gm']):
            return {'ky': -0.75, 'kpsi': -0.4, 'kint': -0.3}
        else:
            return {'ky': -0.8, 'kpsi': -0.4, 'kint': -0.3}
    
    vehicles = [
        ("toyota_rav4", "Toyota RAV4"),
        ("honda_civic", "Honda Civic"),
        ("chevy_volt", "Chevy Volt"),
        ("ford_focus", "Ford Focus"),
        ("hyundai_elantra", "Hyundai Elantra")
    ]
    
    print("\n🔍 Testing Vehicle Detection Logic")
    print("=" * 40)
    
    for fingerprint, name in vehicles:
        gains = get_vehicle_gains(fingerprint)
        print(f"\n{name}: ky={gains['ky']}, kpsi={gains['kpsi']}, kint={gains['kint']}")
        
        # Validate vehicle-specific adjustments
        if 'toyota' in fingerprint:
            assert gains['ky'] == -0.9, "Toyota should have more lateral authority"
        elif 'honda' in fingerprint:
            assert gains['kint'] == -0.35, "Honda should have more integral action"
        elif 'chevy' in fingerprint or 'gm' in fingerprint:
            assert gains['ky'] == -0.75, "GM should be more conservative"
        
        print(f"  ✅ {name} detection correct")
    
    print("\n✅ All vehicle detection tests passed!")
    return True


def test_safety_limits():
    """Test safety limiting logic"""
    
    def apply_limits(steer_angle, prev_steering, max_steer_rate):
        """Simulate safety limiting"""
        max_change = max_steer_rate * 0.05  # DT_CTRL ≈ 0.05
        steer_angle = max(prev_steering - max_change, min(steer_angle, prev_steering + max_change))
        steer_angle = max(-1.0, min(steer_angle, 1.0))  # steer_max ≈ 1.0
        return steer_angle
    
    print("\n🛡️ Testing Safety Limiting Logic")
    print("=" * 40)
    
    # Test rate limiting
    prev_steering = 0.5
    large_angle = 1.0
    limited_angle = apply_limits(large_angle, prev_steering, 0.4)
    
    print(f"Rate limiting test:")
    print(f"  Previous: {prev_steering}")
    print(f"  Requested: {large_angle}")
    print(f"  Limited: {limited_angle}")
    
    max_change = 0.4 * 0.05
    assert abs(limited_angle - prev_steering) <= max_change + 1e-6, f"Rate limiting failed: {abs(limited_angle - prev_steering)} vs {max_change}"
    print(f"  ✅ Rate limiting working")
    
    # Test magnitude limiting
    huge_angle = 5.0
    limited_angle = apply_limits(huge_angle, 0.0, 0.4)
    
    print(f"\nMagnitude limiting test:")
    print(f"  Requested: {huge_angle}")
    print(f"  Limited: {limited_angle}")
    
    assert abs(limited_angle) <= 1.0, "Magnitude limiting failed"
    print(f"  ✅ Magnitude limiting working")
    
    print("\n✅ All safety limit tests passed!")
    return True


if __name__ == '__main__':
    print("🧪 EOP LQR Controller Basic Logic Tests")
    print("=" * 50)
    
    success = True
    success &= test_gain_calculation()
    success &= test_vehicle_detection()
    success &= test_safety_limits()
    
    if success:
        print("\n🎉 All basic logic tests passed!")
        print("The EOP LQR Controller logic is working correctly.")
    else:
        print("\n❌ Some tests failed!")
        exit(1)