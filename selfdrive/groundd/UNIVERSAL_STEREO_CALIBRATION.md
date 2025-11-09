# Universal Stereo Calibration for All Vision Systems

**Date**: 2025-11-10
**Status**: 📝 DESIGN PHASE
**Priority**: CRITICAL (affects safety - ACC/RED depend on accurate distance!)

## Problem Statement

### All Stereo-Derived Measurements Need Calibration

Current architecture:
```
Stereo Cameras → Depth Map → Multiple consumers:
├─ groundd: Lane lines, stop lines, potholes, road edges
├─ gridd: Vehicle positions, velocities, dimensions
├─ trackd: Temporal tracking, predictions
└─ RED: Lead distance, relative velocity (SAFETY CRITICAL!)
```

**Issue**: If depth map has systematic error (scale/offset), ALL measurements are wrong:
- Lane lines: Incorrect lateral position → poor lane keeping
- Stop lines: Incorrect distance → early/late braking for traffic lights
- Vehicles: Incorrect position → poor ACC control
- RED: Incorrect lead distance → **SAFETY ISSUE** (rear-end collision risk!)

### Root Cause: Different Lenses

Stereo cameras ≠ Main camera (camerad):
- Different focal length
- Different baseline (stereo separation)
- Different position on vehicle
- Different distortion

**Solution**: Calibrate stereo coordinate system using camerad as ground truth, then apply to ALL stereo measurements.

## Calibration Architecture

### Phase 1: Collect Ground Truth from camerad

During initial straight-line calibration:

```python
class UniversalStereoCalibration:
    """
    Universal calibration for ALL stereo-derived measurements.

    Uses camerad as ground truth for:
    1. Lane positions (geometric calibration)
    2. Lead vehicle distance (distance calibration)
    3. Lead vehicle velocity (velocity calibration)
    """

    def __init__(self):
        # Geometric calibration (from lane lines)
        self.lane_calibration = LaneCalibrationCollector()

        # Distance calibration (from lead vehicle)
        self.distance_calibration = DistanceCalibrationCollector()

        # Velocity calibration (from lead vehicle)
        self.velocity_calibration = VelocityCalibrationCollector()

        # Combined calibration result
        self.calibration: Optional[StereoCalibrationParams] = None

    def collect_sample(self, frame_data):
        """
        Collect calibration sample from current frame.

        Args:
            frame_data: Dict containing:
                - model_v2: camerad output (ground truth)
                - radar_state: Radar lead vehicle (ground truth for distance/velocity)
                - stereo_lanes: groundd lane lines (to calibrate)
                - stereo_lead: gridd lead vehicle (to calibrate)
                - car_state: For gating conditions
        """
        # Collect lane geometry calibration (as designed before)
        if self._should_calibrate_lanes(frame_data):
            self.lane_calibration.collect_sample(
                frame_data['model_v2'].laneLines,
                frame_data['stereo_lanes'],
                frame_data['timestamp']
            )

        # NEW: Collect distance calibration from lead vehicle
        if self._should_calibrate_distance(frame_data):
            self.distance_calibration.collect_sample(
                frame_data['radar_state'],  # Ground truth
                frame_data['stereo_lead'],  # To calibrate
                frame_data['timestamp']
            )

        # NEW: Collect velocity calibration from lead vehicle
        if self._should_calibrate_velocity(frame_data):
            self.velocity_calibration.collect_sample(
                frame_data['radar_state'],  # Ground truth
                frame_data['stereo_lead'],  # To calibrate
                frame_data['timestamp']
            )

    def _should_calibrate_lanes(self, frame_data) -> bool:
        """Lane calibration: straight driving, both lanes visible."""
        car_state = frame_data['car_state']
        model_v2 = frame_data['model_v2']

        # Straight driving
        if abs(car_state.steeringAngleDeg) > 5.0:
            return False

        # Stable speed
        speed_mph = car_state.vEgo * 2.237
        if not (20 <= speed_mph <= 40):
            return False

        # Both lanes visible
        if len(model_v2.laneLines) < 2:
            return False

        return True

    def _should_calibrate_distance(self, frame_data) -> bool:
        """
        Distance calibration: following lead vehicle at constant distance.

        Use radar as ground truth (radar is more accurate for distance).
        """
        car_state = frame_data['car_state']
        radar_state = frame_data['radar_state']
        stereo_lead = frame_data['stereo_lead']

        # Must have radar lead (ground truth)
        if not radar_state.leadOne.status:
            return False

        # Must have stereo lead (to calibrate)
        if stereo_lead is None:
            return False

        # Following at safe distance (10-50m)
        radar_distance = radar_state.leadOne.dRel
        if not (10 <= radar_distance <= 50):
            return False

        # Constant speed (not accelerating/braking)
        if abs(car_state.aEgo) > 0.5:  # 0.5 m/s²
            return False

        # Radar confidence high
        if radar_state.leadOne.radar:  # Radar-confirmed lead
            return True

        return False

    def _should_calibrate_velocity(self, frame_data) -> bool:
        """
        Velocity calibration: following lead vehicle with stable relative velocity.

        Use radar as ground truth.
        """
        # Same conditions as distance calibration
        if not self._should_calibrate_distance(frame_data):
            return False

        radar_state = frame_data['radar_state']

        # Relative velocity small (near-constant following)
        rel_vel = radar_state.leadOne.vRel
        if abs(rel_vel) > 2.0:  # Within 2 m/s
            return False

        return True
```

### Phase 2: Compute Calibration Transform

```python
@dataclass
class StereoCalibrationParams:
    """
    Universal calibration parameters for all stereo measurements.

    Applies to: lanes, vehicles, objects, distances, velocities.
    """
    # Geometric transform (from lane calibration)
    scale_x: float       # Lateral scale
    offset_x: float      # Lateral offset (m)
    scale_y: float       # Forward scale
    offset_y: float      # Forward offset (m)

    # Distance calibration (from lead vehicle + radar)
    distance_scale: float   # Distance scale factor
    distance_offset: float  # Distance offset (m)

    # Velocity calibration (from lead vehicle + radar)
    velocity_scale: float   # Velocity scale factor
    velocity_offset: float  # Velocity offset (m/s)

    # Quality metrics
    r2_geometry: float      # Lane geometry fit quality
    r2_distance: float      # Distance fit quality
    r2_velocity: float      # Velocity fit quality

    # Metadata
    num_lane_samples: int
    num_distance_samples: int
    num_velocity_samples: int
    timestamp: float


class UniversalCalibrationComputer:
    """Compute universal stereo calibration from collected samples."""

    def compute_calibration(self, lane_samples, distance_samples, velocity_samples) -> StereoCalibrationParams:
        """
        Compute complete stereo calibration.

        Returns:
            Calibration parameters for ALL stereo measurements
        """
        # 1. Geometric calibration (from lanes)
        scale_x, offset_x, scale_y, offset_y, r2_geo = self._compute_geometric_calibration(lane_samples)

        # 2. Distance calibration (from lead vehicle + radar)
        distance_scale, distance_offset, r2_dist = self._compute_distance_calibration(distance_samples)

        # 3. Velocity calibration (from lead vehicle + radar)
        velocity_scale, velocity_offset, r2_vel = self._compute_velocity_calibration(velocity_samples)

        calibration = StereoCalibrationParams(
            scale_x=scale_x,
            offset_x=offset_x,
            scale_y=scale_y,
            offset_y=offset_y,
            distance_scale=distance_scale,
            distance_offset=distance_offset,
            velocity_scale=velocity_scale,
            velocity_offset=velocity_offset,
            r2_geometry=r2_geo,
            r2_distance=r2_dist,
            r2_velocity=r2_vel,
            num_lane_samples=len(lane_samples),
            num_distance_samples=len(distance_samples),
            num_velocity_samples=len(velocity_samples),
            timestamp=time.time()
        )

        return calibration

    def _compute_distance_calibration(self, samples):
        """
        Calibrate stereo distance measurements using radar as ground truth.

        Args:
            samples: List of (radar_distance, stereo_distance) pairs

        Returns:
            (distance_scale, distance_offset, r2_score)
        """
        if len(samples) < 50:  # Need minimum samples
            return 1.0, 0.0, 0.0

        # Extract distances
        radar_distances = np.array([s['radar_distance'] for s in samples])
        stereo_distances = np.array([s['stereo_distance'] for s in samples])

        # Fit: stereo_distance = distance_scale * radar_distance + distance_offset
        coeffs = np.polyfit(radar_distances, stereo_distances, deg=1)
        distance_scale = coeffs[0]
        distance_offset = coeffs[1]

        # Compute R²
        stereo_pred = distance_scale * radar_distances + distance_offset
        r2 = self._compute_r_squared(stereo_distances, stereo_pred)

        logger.info(f"Distance calibration: scale={distance_scale:.4f}, offset={distance_offset:.2f}m, R²={r2:.3f}")

        return distance_scale, distance_offset, r2

    def _compute_velocity_calibration(self, samples):
        """
        Calibrate stereo velocity measurements using radar as ground truth.

        Args:
            samples: List of (radar_vRel, stereo_vRel) pairs

        Returns:
            (velocity_scale, velocity_offset, r2_score)
        """
        if len(samples) < 50:
            return 1.0, 0.0, 0.0

        # Extract velocities
        radar_velocities = np.array([s['radar_vrel'] for s in samples])
        stereo_velocities = np.array([s['stereo_vrel'] for s in samples])

        # Fit: stereo_vRel = velocity_scale * radar_vRel + velocity_offset
        coeffs = np.polyfit(radar_velocities, stereo_velocities, deg=1)
        velocity_scale = coeffs[0]
        velocity_offset = coeffs[1]

        # Compute R²
        stereo_pred = velocity_scale * radar_velocities + velocity_offset
        r2 = self._compute_r_squared(stereo_velocities, stereo_pred)

        logger.info(f"Velocity calibration: scale={velocity_scale:.4f}, offset={velocity_offset:.2f}m/s, R²={r2:.3f}")

        return velocity_scale, velocity_offset, r2
```

## Phase 3: Apply Calibration to ALL Systems

### 1. groundd (Lane Lines, Stop Lines, Potholes)

```python
class CalibratedGroundController:
    """GroundController with universal stereo calibration."""

    def __init__(self, calibration: StereoCalibrationParams):
        self.calibration = calibration
        # ... existing initialization ...

    def detect_lines(self, frame, depth_map, road_mask):
        """Detect lines with calibration applied."""
        # Run raw detection
        stop_lines, all_lanes = self._raw_detect_lines(frame, depth_map, road_mask)

        # Apply geometric calibration to lane positions
        calibrated_lanes = []
        for lane in all_lanes:
            calibrated = self._calibrate_lane_position(lane)
            calibrated_lanes.append(calibrated)

        # Apply distance calibration to stop line distances
        calibrated_stop_lines = []
        for line in stop_lines:
            calibrated = self._calibrate_stop_line_distance(line)
            calibrated_stop_lines.append(calibrated)

        return calibrated_stop_lines, calibrated_lanes

    def _calibrate_lane_position(self, lane: LaneLineData) -> LaneLineData:
        """Apply geometric calibration to lane positions."""
        x_calib = self.calibration.scale_x * lane.x + self.calibration.offset_x
        y_calib = self.calibration.scale_y * lane.y + self.calibration.offset_y

        return LaneLineData(x=x_calib, y=y_calib, z=lane.z, prob=lane.prob)

    def _calibrate_stop_line_distance(self, line: DetectedLine) -> DetectedLine:
        """Apply distance calibration to stop line distance."""
        # Original distance from depth map
        raw_distance = line.distance

        # Apply calibration
        calibrated_distance = self.calibration.distance_scale * raw_distance + self.calibration.distance_offset

        line.distance = calibrated_distance
        return line

    def detect_potholes(self, frame, depth_map):
        """Detect potholes with calibrated positions."""
        # Run raw detection
        raw_potholes = self._raw_detect_potholes(frame, depth_map)

        # Apply calibration to positions
        calibrated_potholes = []
        for pothole in raw_potholes:
            # Calibrate x, y position
            x_calib = self.calibration.scale_x * pothole.x + self.calibration.offset_x
            y_calib = self.calibration.scale_y * pothole.y + self.calibration.offset_y

            # Calibrate depth (z-axis is forward distance)
            depth_calib = self.calibration.distance_scale * pothole.depth + self.calibration.distance_offset

            pothole.x = x_calib
            pothole.y = y_calib
            pothole.depth = depth_calib

            calibrated_potholes.append(pothole)

        return calibrated_potholes
```

### 2. gridd (Vehicle Positions, Velocities)

```python
class CalibratedGridController:
    """GridController with universal stereo calibration."""

    def __init__(self, calibration: StereoCalibrationParams):
        self.calibration = calibration
        # ... existing initialization ...

    def detect_vehicles(self, frame, depth_map):
        """Detect vehicles with calibrated positions and velocities."""
        # Run raw YOLO detection
        raw_vehicles = self._raw_detect_vehicles(frame, depth_map)

        # Apply calibration to positions
        calibrated_vehicles = []
        for vehicle in raw_vehicles:
            # Calibrate position (x, y)
            x_calib = self.calibration.scale_x * vehicle.x + self.calibration.offset_x
            y_calib = self.calibration.scale_y * vehicle.y + self.calibration.offset_y

            # Calibrate distance (forward distance from depth map)
            distance_calib = self.calibration.distance_scale * vehicle.distance + self.calibration.distance_offset

            vehicle.x = x_calib
            vehicle.y = y_calib
            vehicle.distance = distance_calib

            calibrated_vehicles.append(vehicle)

        return calibrated_vehicles

    def update_tracks(self, detections):
        """Update temporal tracks with calibrated velocities."""
        # Run Kalman filter tracking
        raw_tracks = self._raw_update_tracks(detections)

        # Apply velocity calibration to tracked velocities
        calibrated_tracks = []
        for track in raw_tracks:
            # Calibrate velocity (vx, vy from temporal tracking)
            vx_calib = self.calibration.velocity_scale * track.vx + self.calibration.velocity_offset
            vy_calib = self.calibration.velocity_scale * track.vy

            track.vx = vx_calib
            track.vy = vy_calib

            # Recalculate TTC with calibrated distance and velocity
            if track.vy < -0.1:  # Approaching
                track.ttc = -track.distance / track.vy
            else:
                track.ttc = float('inf')

            calibrated_tracks.append(track)

        return calibrated_tracks
```

### 3. RED (Relative Ego Distance) - CRITICAL FOR SAFETY!

```python
class CalibratedREDController:
    """
    RED controller with calibrated lead distance and velocity.

    SAFETY CRITICAL: Incorrect lead distance → rear-end collision!
    """

    def __init__(self, calibration: StereoCalibrationParams):
        self.calibration = calibration
        # ... existing initialization ...

    def compute_lead_distance(self, stereo_lead):
        """
        Compute calibrated lead vehicle distance.

        Args:
            stereo_lead: Raw lead detection from stereod

        Returns:
            Calibrated distance (meters)
        """
        # Raw distance from depth map
        raw_distance = stereo_lead.distance

        # Apply calibration (critical for ACC!)
        calibrated_distance = (
            self.calibration.distance_scale * raw_distance +
            self.calibration.distance_offset
        )

        logger.debug(f"Lead distance: raw={raw_distance:.2f}m, calibrated={calibrated_distance:.2f}m")

        return calibrated_distance

    def compute_lead_velocity(self, stereo_lead):
        """
        Compute calibrated lead vehicle relative velocity.

        Args:
            stereo_lead: Raw lead detection with tracked velocity

        Returns:
            Calibrated relative velocity (m/s)
        """
        # Raw velocity from temporal tracking
        raw_vrel = stereo_lead.vRel

        # Apply calibration
        calibrated_vrel = (
            self.calibration.velocity_scale * raw_vrel +
            self.calibration.velocity_offset
        )

        logger.debug(f"Lead vRel: raw={raw_vrel:.2f}m/s, calibrated={calibrated_vrel:.2f}m/s")

        return calibrated_vrel

    def compute_safe_following_distance(self, ego_velocity, lead_vrel_calibrated):
        """
        Compute safe following distance using calibrated measurements.

        Time-headway model: safe_distance = ego_velocity * time_headway
        """
        TIME_HEADWAY = 1.8  # seconds (openpilot default)

        safe_distance = ego_velocity * TIME_HEADWAY

        # Add extra margin if closing in
        if lead_vrel_calibrated < -1.0:  # Approaching at >1 m/s
            safe_distance += 5.0  # Extra 5m buffer

        return safe_distance
```

## Calibration Data Flow

```
INITIAL BOOT (Straight Driving, Following Lead Vehicle)
             ↓
    Collect 3 types of samples:
    ┌─────────────────────────────────────┐
    │ 1. Lane geometry (camerad vs stereo)│ → 100+ samples
    │ 2. Lead distance (radar vs stereo)  │ → 50+ samples
    │ 3. Lead velocity (radar vs stereo)  │ → 50+ samples
    └─────────────────────────────────────┘
             ↓
    Compute calibration params:
    ┌─────────────────────────────────────┐
    │ • scale_x, offset_x (lateral)       │
    │ • scale_y, offset_y (forward)       │
    │ • distance_scale, distance_offset   │
    │ • velocity_scale, velocity_offset   │
    └─────────────────────────────────────┘
             ↓
    Save to Params → Apply to ALL systems:
    ┌─────────────────────────────────────┐
    │ • groundd: lanes, stop lines, potholes
    │ • gridd: vehicle positions, dimensions
    │ • trackd: velocities, predictions   │
    │ • RED: lead distance, vRel (SAFETY!)│
    └─────────────────────────────────────┘
```

## Critical: RED Distance Accuracy

**Why distance calibration is safety-critical:**

```python
# Scenario: Lead vehicle 20m ahead, braking

# WITHOUT calibration (assume 10% error):
raw_distance = 20.0  # m (from stereo)
# System thinks lead is 20m away
# TTC = 20m / 10m/s = 2.0 seconds
# Braking starts at 2.0s

# WITH calibration (corrected):
calibrated_distance = 0.9 * 20.0 + 0.5 = 18.5  # m (scale=0.9, offset=0.5)
# System knows lead is actually 18.5m away
# TTC = 18.5m / 10m/s = 1.85 seconds
# Braking starts EARLIER at 1.85s ✅

# Result: 0.15s earlier braking = 1.5m shorter stopping distance
# Could prevent rear-end collision!
```

## Validation: Compare with Radar

After calibration, stereo distances should match radar:

```python
def validate_calibration(calibration, test_frames):
    """
    Validate calibration by comparing stereo vs radar on test data.

    Args:
        calibration: Computed calibration params
        test_frames: Frames NOT used for calibration (holdout set)

    Returns:
        Error statistics
    """
    errors = []

    for frame in test_frames:
        # Get radar distance (ground truth)
        radar_distance = frame.radarState.leadOne.dRel

        # Get raw stereo distance
        stereo_raw = frame.stereoLead.distance

        # Apply calibration
        stereo_calibrated = calibration.distance_scale * stereo_raw + calibration.distance_offset

        # Compute error
        error = abs(stereo_calibrated - radar_distance)
        errors.append(error)

    mean_error = np.mean(errors)
    std_error = np.std(errors)
    max_error = np.max(errors)

    logger.info(f"Calibration validation:")
    logger.info(f"  Mean error: {mean_error:.2f}m")
    logger.info(f"  Std error: {std_error:.2f}m")
    logger.info(f"  Max error: {max_error:.2f}m")

    # Validation criteria
    if mean_error < 0.5 and max_error < 2.0:
        logger.info("✅ Calibration PASSED validation")
        return True
    else:
        logger.error("❌ Calibration FAILED validation")
        return False
```

## Implementation Checklist

- [ ] Extend `StereoCalibrationCollector` to collect distance/velocity samples
- [ ] Add `DistanceCalibrationCollector` class
- [ ] Add `VelocityCalibrationCollector` class
- [ ] Update `StereoCalibrationParams` to include distance/velocity
- [ ] Add calibration application to groundd
- [ ] Add calibration application to gridd
- [ ] Add calibration application to trackd
- [ ] **CRITICAL**: Add calibration application to RED
- [ ] Add validation against radar
- [ ] Add UI indicators for calibration status
- [ ] Test on real vehicle with radar

## Benefits

### 1. Universal Calibration ✅
- One calibration applies to ALL stereo measurements
- Lane lines, vehicles, potholes, distances, velocities
- Consistent coordinate system across all daemons

### 2. Safety-Critical Accuracy ✅
- RED lead distance calibrated against radar
- Prevents systematic errors in ACC/AEB
- Could prevent rear-end collisions

### 3. Production-Quality Measurements ✅
- Use proven sensors as ground truth (camerad, radar)
- Automatic calibration during first boot
- Persistent across reboots

### 4. Cross-Checking Enabled ✅
- After calibration, stereo measurements in same space as camerad/radar
- Can compare: `if |stereo_distance - radar_distance| < 1m: confidence++`
- High confidence when multiple sensors agree

---

**Summary**: Universal stereo calibration applies to ALL systems that use depth map - groundd, gridd, trackd, and RED. Distance calibration is **safety-critical** for ACC/AEB. Use radar as ground truth for distance/velocity, camerad for geometry.
