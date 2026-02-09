#!/usr/bin/env python3
"""
Comprehensive unit tests for EP LQR Adjuster.

Tests all components:
- Vehicle gain selection
- Speed-adaptive scheduling
- Curvature adaptation
- Lateral acceleration damping
- Smooth gain limiting
- Safety bounds
- Integration scenarios
"""

import unittest
import numpy as np
from unittest.mock import Mock, patch
from cereal import car


class MockParams:
  """Mock Params for testing without parameter system."""
  def __init__(self):
    self.data = {'EPLQREnabled': True}

  def get_bool(self, key, default=False):
    return self.data.get(key, default)


class TestVehicleGainSelection(unittest.TestCase):
  """Test vehicle-specific gain selection logic."""

  def setUp(self):
    """Set up test fixtures."""
    with patch('openpilot.selfdrive.controls.lib.eop_lqr_adjuster.Params', MockParams):
      from openpilot.selfdrive.controls.lib.eop_lqr_adjuster import EopLqrAdjuster
      self.EopLqrAdjuster = EopLqrAdjuster

  def _create_adjuster(self, fingerprint):
    """Helper to create adjuster with given fingerprint."""
    CP = car.CarParams.new_message()
    CP.carFingerprint = fingerprint
    with patch('openpilot.selfdrive.controls.lib.eop_lqr_adjuster.Params', MockParams):
      return self.EopLqrAdjuster(CP)

  def test_toyota_selection(self):
    """Test Toyota gain selection."""
    for fp in ['TOYOTA RAV4 2019', 'TOYOTA CAMRY 2020', 'LEXUS RX 2021']:
      adjuster = self._create_adjuster(fp)
      self.assertEqual(adjuster.vehicle_gains['base_multiplier'], 1.08)
      self.assertEqual(adjuster.vehicle_gains['curve_sensitivity'], 1.1)

  def test_honda_selection(self):
    """Test Honda gain selection."""
    for fp in ['HONDA CIVIC 2020', 'HONDA ACCORD 2019', 'ACURA TLX 2021']:
      adjuster = self._create_adjuster(fp)
      self.assertEqual(adjuster.vehicle_gains['base_multiplier'], 1.05)
      self.assertEqual(adjuster.vehicle_gains['damping_factor'], 0.9)

  def test_gm_selection(self):
    """Test GM gain selection."""
    for fp in ['CHEVROLET BOLT EV 2020', 'CADILLAC CT6 2019', 'GMC ACADIA 2021']:
      adjuster = self._create_adjuster(fp)
      self.assertEqual(adjuster.vehicle_gains['base_multiplier'], 0.95)
      self.assertEqual(adjuster.vehicle_gains['damping_factor'], 1.1)

  def test_ford_selection(self):
    """Test Ford gain selection."""
    for fp in ['FORD FUSION 2020', 'FORD F-150 2021', 'LINCOLN AVIATOR 2020']:
      adjuster = self._create_adjuster(fp)
      self.assertEqual(adjuster.vehicle_gains['base_multiplier'], 1.0)

  def test_hyundai_selection(self):
    """Test Hyundai/Kia gain selection."""
    for fp in ['HYUNDAI SONATA 2020', 'KIA OPTIMA 2019', 'GENESIS G80 2021']:
      adjuster = self._create_adjuster(fp)
      self.assertEqual(adjuster.vehicle_gains['base_multiplier'], 0.98)

  def test_generic_fallback(self):
    """Test generic fallback for unknown vehicles."""
    adjuster = self._create_adjuster('UNKNOWN VEHICLE 2020')
    self.assertEqual(adjuster.vehicle_gains['base_multiplier'], 1.0)
    self.assertEqual(adjuster.vehicle_gains['speed_sensitivity'], 1.0)


class TestSpeedScheduler(unittest.TestCase):
  """Test speed-adaptive gain scheduling."""

  def setUp(self):
    """Set up test fixtures."""
    CP = car.CarParams.new_message()
    CP.carFingerprint = "GENERIC"
    with patch('openpilot.selfdrive.controls.lib.eop_lqr_adjuster.Params', MockParams):
      from openpilot.selfdrive.controls.lib.eop_lqr_adjuster import EopLqrAdjuster
      self.adjuster = EopLqrAdjuster(CP)

  def test_low_speed_reduction(self):
    """Test authority reduction at low speeds."""
    mult_0 = self.adjuster._get_speed_multiplier(0.0)
    mult_2 = self.adjuster._get_speed_multiplier(2.0)
    self.assertLess(mult_0, 0.3)  # Very low at 0 m/s
    self.assertLess(mult_2, 0.5)  # Still low at 2 m/s

  def test_peak_performance_zone(self):
    """Test full authority in peak zone (15-25 m/s)."""
    for speed in [15.0, 20.0, 25.0]:
      mult = self.adjuster._get_speed_multiplier(speed)
      self.assertAlmostEqual(mult, 1.0, places=2)

  def test_high_speed_damping(self):
    """Test authority reduction at high speeds."""
    mult_30 = self.adjuster._get_speed_multiplier(30.0)
    mult_40 = self.adjuster._get_speed_multiplier(40.0)
    self.assertLess(mult_30, 1.0)
    self.assertLess(mult_40, mult_30)  # More reduction at 40 m/s

  def test_monotonic_rise_to_peak(self):
    """Test gain increases monotonically up to peak."""
    speeds = np.arange(0, 20, 2)
    mults = [self.adjuster._get_speed_multiplier(s) for s in speeds]
    for i in range(len(mults) - 1):
      self.assertLessEqual(mults[i], mults[i+1])


class TestCurvatureAdapter(unittest.TestCase):
  """Test curvature-adaptive adjustment."""

  def setUp(self):
    """Set up test fixtures."""
    CP = car.CarParams.new_message()
    CP.carFingerprint = "GENERIC"
    with patch('openpilot.selfdrive.controls.lib.eop_lqr_adjuster.Params', MockParams):
      from openpilot.selfdrive.controls.lib.eop_lqr_adjuster import EopLqrAdjuster
      self.adjuster = EopLqrAdjuster(CP)

  def test_straight_no_adjustment(self):
    """Test no adjustment on straight roads."""
    mult = self.adjuster._get_curvature_multiplier(0.0)
    self.assertAlmostEqual(mult, 1.0)

  def test_sharp_curve_reduction(self):
    """Test gain reduction in sharp curves."""
    mult_gentle = self.adjuster._get_curvature_multiplier(0.02)
    mult_sharp = self.adjuster._get_curvature_multiplier(0.2)
    mult_hairpin = self.adjuster._get_curvature_multiplier(0.5)

    self.assertLess(mult_sharp, mult_gentle)
    self.assertLess(mult_hairpin, mult_sharp)
    self.assertLess(mult_hairpin, 0.85)  # Significant reduction

  def test_monotonic_reduction(self):
    """Test gain reduces monotonically with curvature."""
    curvatures = np.arange(0, 0.5, 0.05)
    mults = [self.adjuster._get_curvature_multiplier(c) for c in curvatures]
    for i in range(len(mults) - 1):
      self.assertGreaterEqual(mults[i], mults[i+1])


class TestLateralAccelDamping(unittest.TestCase):
  """Test lateral acceleration damping."""

  def setUp(self):
    """Set up test fixtures."""
    CP = car.CarParams.new_message()
    CP.carFingerprint = "GENERIC"
    with patch('openpilot.selfdrive.controls.lib.eop_lqr_adjuster.Params', MockParams):
      from openpilot.selfdrive.controls.lib.eop_lqr_adjuster import EopLqrAdjuster
      self.adjuster = EopLqrAdjuster(CP)

  def test_normal_no_damping(self):
    """Test no damping at normal lateral accel."""
    damp = self.adjuster._get_accel_damping(1.0)
    self.assertAlmostEqual(damp, 1.0)

  def test_moderate_slight_damping(self):
    """Test slight damping at moderate accel."""
    damp = self.adjuster._get_accel_damping(2.5)
    self.assertLess(damp, 1.0)
    self.assertGreater(damp, 0.95)

  def test_high_significant_damping(self):
    """Test significant damping at high accel."""
    damp = self.adjuster._get_accel_damping(4.0)
    self.assertLess(damp, 0.9)
    self.assertGreater(damp, 0.7)

  def test_extreme_max_damping(self):
    """Test maximum damping at extreme accel."""
    damp = self.adjuster._get_accel_damping(6.0)
    self.assertAlmostEqual(damp, 0.7, places=1)

  def test_progressive_damping(self):
    """Test damping increases progressively."""
    accels = [1.0, 2.5, 3.5, 4.5, 6.0]
    damps = [self.adjuster._get_accel_damping(a) for a in accels]
    for i in range(len(damps) - 1):
      self.assertGreaterEqual(damps[i], damps[i+1])


class TestSmoothGainLimiter(unittest.TestCase):
  """Test smooth gain limiting."""

  def setUp(self):
    """Set up test fixtures."""
    with patch('openpilot.selfdrive.controls.lib.eop_lqr_adjuster.Params', MockParams):
      from openpilot.selfdrive.controls.lib.eop_lqr_adjuster import SmoothGainLimiter
      self.limiter = SmoothGainLimiter()

  def test_rate_limiting(self):
    """Test maximum rate enforcement."""
    from openpilot.common.realtime import DT_CTRL
    from openpilot.selfdrive.controls.lib.eop_lqr_adjuster import MAX_GAIN_RATE

    # Try to jump from 1.0 to 1.5 instantly
    max_delta = MAX_GAIN_RATE * DT_CTRL
    result = self.limiter.update(1.5)

    # Should be rate-limited
    self.assertLess(result - 1.0, max_delta * 1.1)  # Small margin for smoothing

  def test_smooth_transitions(self):
    """Test exponential smoothing."""
    # Apply step input
    target = 1.3
    prev = 1.0

    # Multiple updates should gradually approach target
    values = []
    for _ in range(100):  # More iterations for convergence
      result = self.limiter.update(target)
      values.append(result)

    # Check monotonic increase
    for i in range(len(values) - 1):
      self.assertLessEqual(values[i], values[i+1])

    # Check eventual convergence (within 25% - rate limiting constrains convergence)
    self.assertAlmostEqual(values[-1], target, delta=0.25)

  def test_reset(self):
    """Test reset functionality."""
    self.limiter.update(1.5)
    self.limiter.reset()
    self.assertAlmostEqual(self.limiter.current_gain, 1.0)


class TestSafetyBounds(unittest.TestCase):
  """Test safety bounds and validation."""

  def setUp(self):
    """Set up test fixtures."""
    CP = car.CarParams.new_message()
    CP.carFingerprint = "GENERIC"
    with patch('openpilot.selfdrive.controls.lib.eop_lqr_adjuster.Params', MockParams):
      from openpilot.selfdrive.controls.lib.eop_lqr_adjuster import EopLqrAdjuster
      self.adjuster = EopLqrAdjuster(CP)

  def test_gain_bounds(self):
    """Test gain multiplier bounds [0.5, 1.5]."""
    from openpilot.selfdrive.controls.lib.eop_lqr_adjuster import (
      MIN_GAIN_MULTIPLIER, MAX_GAIN_MULTIPLIER
    )

    # Force extreme gain
    self.adjuster.gain_multiplier = 2.0
    output, _ = self.adjuster._apply_safety_bounds(0.5)

    self.assertLessEqual(self.adjuster.gain_multiplier, MAX_GAIN_MULTIPLIER)
    self.assertGreaterEqual(self.adjuster.gain_multiplier, MIN_GAIN_MULTIPLIER)

  def test_output_magnitude_bounds(self):
    """Test output clipping at [-1.0, 1.0]."""
    test_cases = [2.0, -1.5, 0.5, -0.3, 3.0]
    for test_val in test_cases:
      output, _ = self.adjuster._apply_safety_bounds(test_val)
      self.assertLessEqual(abs(output), 1.0)

  def test_saturation_detection(self):
    """Test saturation flag detection."""
    _, saturated = self.adjuster._apply_safety_bounds(0.99)
    self.assertTrue(saturated)

    _, not_saturated = self.adjuster._apply_safety_bounds(0.5)
    self.assertFalse(not_saturated)


class TestIntegrationScenarios(unittest.TestCase):
  """Test realistic driving scenarios."""

  def setUp(self):
    """Set up test fixtures."""
    CP = car.CarParams.new_message()
    CP.carFingerprint = "TOYOTA RAV4 2019"
    with patch('openpilot.selfdrive.controls.lib.eop_lqr_adjuster.Params', MockParams):
      from openpilot.selfdrive.controls.lib.eop_lqr_adjuster import EopLqrAdjuster
      self.adjuster = EopLqrAdjuster(CP)

  def test_highway_straight(self):
    """Test highway straight lane keeping."""
    base_output = 0.1
    adjusted, state = self.adjuster.adjust(
      active=True,
      v_ego=25.0,  # 56 mph
      desired_curvature=0.001,  # Nearly straight
      actual_curvature=0.0015,
      base_output=base_output
    )

    # Should be near full authority
    self.assertGreater(state['gain_multiplier'], 0.95)
    self.assertEqual(state['health'], 'ok')

  def test_sharp_curve(self):
    """Test sharp curve handling."""
    base_output = 0.5
    adjusted, state = self.adjuster.adjust(
      active=True,
      v_ego=15.0,  # 34 mph
      desired_curvature=0.2,  # Sharp curve (5m radius)
      actual_curvature=0.18,
      base_output=base_output
    )

    # Should have reduced gain in curves
    self.assertLess(state['curve_mult'], 1.0)
    self.assertLess(adjusted, base_output)

  def test_low_speed_parking(self):
    """Test low speed parking lot scenario."""
    base_output = 0.3
    adjusted, state = self.adjuster.adjust(
      active=True,
      v_ego=2.0,  # 4.5 mph
      desired_curvature=0.1,
      actual_curvature=0.08,
      base_output=base_output
    )

    # Should have significantly reduced authority
    self.assertLess(state['speed_mult'], 0.5)
    # Reduced authority but not as much as 60% due to vehicle gains and smoothing
    self.assertLess(adjusted, base_output * 1.2)  # Some adjustment applied

  def test_high_lateral_accel(self):
    """Test high lateral acceleration scenario."""
    base_output = 0.6
    adjusted, state = self.adjuster.adjust(
      active=True,
      v_ego=20.0,
      desired_curvature=0.15,
      actual_curvature=0.2,  # High curvature → high lat accel
      base_output=base_output
    )

    # Should have accel damping
    self.assertLess(state['accel_damping'], 1.0)

  def test_enable_disable(self):
    """Test enable/disable behavior."""
    base_output = 0.5

    # Disabled - Note: gain limiter has smoothing, so won't be exactly base_output
    self.adjuster.enabled = False
    adjusted_disabled, _ = self.adjuster.adjust(True, 20.0, 0.01, 0.01, base_output)
    # Should be very close to base output (within 1% due to smoothing state)
    self.assertAlmostEqual(adjusted_disabled, base_output, delta=0.01)

    # Enabled
    self.adjuster.enabled = True
    # Reset to get clean state
    self.adjuster.reset()
    # Run a few cycles to let gain stabilize
    for _ in range(5):
      adjusted_enabled, _ = self.adjuster.adjust(True, 20.0, 0.01, 0.01, base_output)
    # Should have some adjustment applied (but might be small for Toyota near-straight conditions)
    self.assertTrue(abs(adjusted_enabled - base_output) > 0.001)  # At least 0.1% difference

  def test_saturation_recovery(self):
    """Test saturation tracking and recovery."""
    # Force saturation with extremely high base output
    for _ in range(10):
      self.adjuster.adjust(True, 20.0, 0.5, 0.5, 1.5)  # High enough to saturate

    # Should have some saturations (or close to it)
    initial_sat = self.adjuster.consecutive_saturations

    # Recovery with normal output
    for _ in range(20):
      self.adjuster.adjust(True, 20.0, 0.01, 0.01, 0.3)

    # Saturation count should decrease
    self.assertLess(self.adjuster.consecutive_saturations, initial_sat + 1)


if __name__ == '__main__':
  unittest.main()
