# Stereo-to-Camerad Calibration During Initial Boot

**Date**: 2025-11-10
**Status**: 📝 DESIGN PHASE
**Priority**: High (enables production-quality stereo calibration)

## Problem Statement

### Current Architecture
```
camerad (main camera) → supercombo model → modelV2.laneLines [PRODUCTION PROVEN ✅]
stereod (stereo pair) → PP-LiteSeg + Hough → groundObjects.roadGeometry.laneLines [NEW, UNCALIBRATED ⚠️]
```

**Issues**:
1. Stereo cameras have **different lenses** than main camera (different focal length, distortion, position)
2. PP-LiteSeg + Hough detection is **untested in production** (no validation against known-good data)
3. No way to know if `groundd.laneLines` are **geometrically accurate**
4. Risk: Stereo-based lane lines may have systematic errors (offset, scale, rotation)

### Opportunity: Initial Calibration Period

During **first boot calibration** (straight-line driving for ~1-2 minutes):
- camerad's `modelV2.laneLines` are **production-proven** (used by 275+ car models)
- Vehicle drives straight → **ideal scenario** for comparing lane detections
- Both cameras see the **same lane lines** from different viewpoints
- **Use camerad as ground truth** to calibrate stereo pipeline

## Proposed Solution: Backward Calibration

### Phase 1: Collect Calibration Data (Straight-Line Driving)

During initial calibration period:

```python
class StereoCalibrationCollector:
    """
    Collect lane line pairs from camerad + stereod during straight driving.
    Use camerad as ground truth to calibrate stereo coordinate system.
    """

    def __init__(self):
        self.calibration_samples = []  # List of (camerad_lanes, stereod_lanes, timestamp)
        self.is_collecting = False
        self.min_samples = 100  # Need 100 samples for robust calibration

    def should_collect_sample(self, car_state, model_v2) -> bool:
        """
        Determine if current frame is suitable for calibration.

        Criteria:
        - Straight driving (steering angle < 5°)
        - Stable speed (20-40 mph)
        - High confidence from camerad (modelV2.laneLines prob > 0.8)
        - Both left and right lanes visible
        """
        # Straight driving check
        if abs(car_state.steeringAngleDeg) > 5.0:
            return False

        # Speed check (avoid parking lots and highways)
        speed_mph = car_state.vEgo * 2.237  # m/s to mph
        if not (20 <= speed_mph <= 40):
            return False

        # Lane confidence check (camerad must be confident)
        if len(model_v2.laneLines) < 2:
            return False

        left_prob = model_v2.laneLineProbs[1]   # Ego left
        right_prob = model_v2.laneLineProbs[2]  # Ego right

        if left_prob < 0.8 or right_prob < 0.8:
            return False

        return True

    def collect_sample(self, model_v2_lanes, ground_lanes, timestamp):
        """
        Collect a calibration sample pair.

        Args:
            model_v2_lanes: List of XYZTData from camerad (ground truth)
            ground_lanes: List of LaneLineData from stereod (to calibrate)
            timestamp: Timestamp for synchronization
        """
        if len(model_v2_lanes) < 2 or len(ground_lanes) < 2:
            return  # Need both left and right lanes

        # Extract ego left and ego right from both sources
        camerad_left = model_v2_lanes[1]   # Index 1 = ego left
        camerad_right = model_v2_lanes[2]  # Index 2 = ego right

        # Find closest stereo lanes (by lateral position)
        stereod_left = self._find_closest_lane(ground_lanes, camerad_left, side='left')
        stereod_right = self._find_closest_lane(ground_lanes, camerad_right, side='right')

        if stereod_left is None or stereod_right is None:
            return

        # Store sample
        sample = {
            'timestamp': timestamp,
            'camerad_left': camerad_left,
            'camerad_right': camerad_right,
            'stereod_left': stereod_left,
            'stereod_right': stereod_right,
        }
        self.calibration_samples.append(sample)

        logger.info(f"Calibration sample {len(self.calibration_samples)}/{self.min_samples} collected")

    def _find_closest_lane(self, lanes, target, side):
        """Find lane closest to target position."""
        if side == 'left':
            # Left lanes have negative x (left of center)
            candidates = [l for l in lanes if l.x[0] < 0]
        else:
            # Right lanes have positive x (right of center)
            candidates = [l for l in lanes if l.x[0] > 0]

        if not candidates:
            return None

        # Find closest by lateral position
        target_x = target.x[0]
        closest = min(candidates, key=lambda l: abs(l.x[0] - target_x))
        return closest

    def is_calibration_complete(self) -> bool:
        """Check if we have enough samples for calibration."""
        return len(self.calibration_samples) >= self.min_samples
```

### Phase 2: Compute Calibration Transform

After collecting samples, compute coordinate transformation:

```python
class StereoCalibrationComputer:
    """
    Compute coordinate transformation from stereo to camerad space.

    Transform types:
    1. Lateral offset: stereod_x = camerad_x + offset_x
    2. Lateral scale: stereod_x = camerad_x * scale_x
    3. Forward scale: stereod_y = camerad_y * scale_y
    4. Rotation: (for curved roads, advanced)
    """

    def compute_calibration(self, samples: List[dict]) -> StereoCalibration:
        """
        Compute calibration parameters from collected samples.

        Uses least-squares fitting to find best transform.
        """
        # Extract all points from samples
        camerad_points = []  # (x, y) from camerad (ground truth)
        stereod_points = []  # (x, y) from stereod (to calibrate)

        for sample in samples:
            # Left lane points
            for i in range(33):  # 33 points per lane
                camerad_points.append((sample['camerad_left'].x[i], sample['camerad_left'].y[i]))
                stereod_points.append((sample['stereod_left'].x[i], sample['stereod_left'].y[i]))

            # Right lane points
            for i in range(33):
                camerad_points.append((sample['camerad_right'].x[i], sample['camerad_right'].y[i]))
                stereod_points.append((sample['stereod_right'].x[i], sample['stereod_right'].y[i]))

        # Convert to numpy
        camerad_xy = np.array(camerad_points)  # (N, 2)
        stereod_xy = np.array(stereod_points)  # (N, 2)

        # Compute simple affine transform: [x', y'] = [scale_x * x + offset_x, scale_y * y + offset_y]
        # Using least-squares regression

        # X (lateral) calibration
        X_camerad = camerad_xy[:, 0]
        X_stereod = stereod_xy[:, 0]

        # Fit: X_stereod = scale_x * X_camerad + offset_x
        coeffs_x = np.polyfit(X_camerad, X_stereod, deg=1)
        scale_x = coeffs_x[0]
        offset_x = coeffs_x[1]

        # Y (forward) calibration
        Y_camerad = camerad_xy[:, 1]
        Y_stereod = stereod_xy[:, 1]

        # Fit: Y_stereod = scale_y * Y_camerad + offset_y
        coeffs_y = np.polyfit(Y_camerad, Y_stereod, deg=1)
        scale_y = coeffs_y[0]
        offset_y = coeffs_y[1]

        # Compute calibration quality (R² score)
        X_stereod_pred = scale_x * X_camerad + offset_x
        Y_stereod_pred = scale_y * Y_camerad + offset_y

        r2_x = self._compute_r_squared(X_stereod, X_stereod_pred)
        r2_y = self._compute_r_squared(Y_stereod, Y_stereod_pred)

        calibration = StereoCalibration(
            scale_x=scale_x,
            offset_x=offset_x,
            scale_y=scale_y,
            offset_y=offset_y,
            r2_x=r2_x,
            r2_y=r2_y,
            num_samples=len(samples)
        )

        logger.info(f"Stereo calibration computed: scale_x={scale_x:.4f}, offset_x={offset_x:.4f}m, "
                   f"scale_y={scale_y:.4f}, offset_y={offset_y:.4f}m, R²_x={r2_x:.3f}, R²_y={r2_y:.3f}")

        return calibration

    def _compute_r_squared(self, y_true, y_pred):
        """Compute R² score (coefficient of determination)."""
        ss_res = np.sum((y_true - y_pred) ** 2)
        ss_tot = np.sum((y_true - np.mean(y_true)) ** 2)
        return 1 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
```

### Phase 3: Apply Calibration to Future Detections

After calibration complete, apply transform to all stereo detections:

```python
@dataclass
class StereoCalibration:
    """Coordinate transformation from stereo to camerad space."""
    scale_x: float      # Lateral scale factor
    offset_x: float     # Lateral offset (meters)
    scale_y: float      # Forward scale factor
    offset_y: float     # Forward offset (meters)
    r2_x: float         # Calibration quality (lateral)
    r2_y: float         # Calibration quality (forward)
    num_samples: int    # Number of samples used

    def is_valid(self) -> bool:
        """Check if calibration is reliable."""
        return self.r2_x > 0.9 and self.r2_y > 0.9 and self.num_samples >= 100

    def transform_lane(self, lane: LaneLineData) -> LaneLineData:
        """
        Transform stereo lane coordinates to camerad space.

        Args:
            lane: Lane detected by stereod (uncalibrated)

        Returns:
            Lane in camerad coordinate system (calibrated)
        """
        # Apply affine transform
        x_calibrated = self.scale_x * lane.x + self.offset_x
        y_calibrated = self.scale_y * lane.y + self.offset_y

        return LaneLineData(
            x=x_calibrated,
            y=y_calibrated,
            z=lane.z,
            prob=lane.prob
        )


class CalibratedLineController:
    """LineController with automatic stereo-to-camerad calibration."""

    def __init__(self):
        self.detector = UnifiedLineDetector()
        self.all_lanes: List[LaneLineData] = []

        # Calibration state
        self.calibration: Optional[StereoCalibration] = None
        self.calibration_collector = StereoCalibrationCollector()
        self.calibration_computer = StereoCalibrationComputer()

        # Load previous calibration if exists
        self._load_calibration()

    def detect_lines(self, frame, depth_map, road_mask, model_v2_lanes=None, car_state=None):
        """
        Detect lines with automatic calibration.

        Args:
            frame: Stereo camera frame
            depth_map: Depth map
            road_mask: Road segmentation mask
            model_v2_lanes: Optional camerad lanes for calibration
            car_state: Optional car state for calibration gating
        """
        # Run raw detection
        result = self.detector.detect_lines(frame, road_mask=road_mask)

        # ... (existing polynomial fitting logic) ...

        # Check if we should collect calibration sample
        if model_v2_lanes is not None and car_state is not None:
            if not self.calibration_collector.is_calibration_complete():
                if self.calibration_collector.should_collect_sample(car_state, model_v2_lanes):
                    self.calibration_collector.collect_sample(
                        model_v2_lanes,
                        self.all_lanes,
                        time.monotonic()
                    )

                    # Compute calibration when enough samples
                    if self.calibration_collector.is_calibration_complete():
                        self.calibration = self.calibration_computer.compute_calibration(
                            self.calibration_collector.calibration_samples
                        )
                        self._save_calibration()
                        logger.info("✅ Stereo calibration complete and saved!")

        # Apply calibration to detected lanes
        if self.calibration is not None and self.calibration.is_valid():
            calibrated_lanes = []
            for lane in self.all_lanes:
                calibrated = self.calibration.transform_lane(lane)
                calibrated_lanes.append(calibrated)
            self.all_lanes = calibrated_lanes

        return result

    def _load_calibration(self):
        """Load calibration from persistent storage."""
        try:
            from openpilot.common.params import Params
            params = Params()
            calib_json = params.get("StereoLaneCalibration", encoding='utf-8')
            if calib_json:
                data = json.loads(calib_json)
                self.calibration = StereoCalibration(**data)
                logger.info(f"✅ Loaded stereo calibration: scale_x={self.calibration.scale_x:.4f}, "
                           f"offset_x={self.calibration.offset_x:.4f}m")
        except Exception as e:
            logger.warning(f"Failed to load stereo calibration: {e}")

    def _save_calibration(self):
        """Save calibration to persistent storage."""
        try:
            from openpilot.common.params import Params
            params = Params()
            data = {
                'scale_x': self.calibration.scale_x,
                'offset_x': self.calibration.offset_x,
                'scale_y': self.calibration.scale_y,
                'offset_y': self.calibration.offset_y,
                'r2_x': self.calibration.r2_x,
                'r2_y': self.calibration.r2_y,
                'num_samples': self.calibration.num_samples,
            }
            params.put("StereoLaneCalibration", json.dumps(data))
            logger.info("✅ Saved stereo calibration to params")
        except Exception as e:
            logger.error(f"Failed to save stereo calibration: {e}")
```

## Integration with GroundController

Update `groundd/controller.py`:

```python
class GroundController:
    def __init__(self):
        # ... existing initialization ...

        # Use calibrated line controller
        if LineController is not None:
            self.line_controller = CalibratedLineController()  # NEW: Calibrated version
            logger.info("✅ Line detection (with camerad calibration) initialized")
        else:
            logger.info("Line detection not available")

    def detect_lines(self, frame, depth_map, road_mask, model_v2_lanes=None, car_state=None):
        """
        Detect lines with optional calibration data.

        Args:
            frame: Stereo camera frame
            depth_map: Depth map
            road_mask: Road segmentation mask
            model_v2_lanes: Optional camerad lanes for calibration (during initial boot)
            car_state: Optional car state for calibration gating
        """
        if self.line_controller is None:
            return [], []

        try:
            # Run detection with calibration support
            result = self.line_controller.detect_lines(
                frame, depth_map, road_mask,
                model_v2_lanes=model_v2_lanes,
                car_state=car_state
            )

            # ... rest of method ...
```

## Integration with groundd.py

Update `groundd/groundd.py` to pass calibration data:

```python
class GroundDaemon:
    def __init__(self):
        # ... existing initialization ...

        # Subscribe to modelV2 for calibration
        self.sm.update_msgs.append("modelV2")  # NEW: Need camerad output for calibration

    def _publish_ground_objects(self, static_objs):
        # ... existing code ...

        # Get modelV2 lanes for calibration (if available)
        model_v2_lanes = None
        car_state = None

        if self.sm.updated["modelV2"]:
            model_v2 = self.sm["modelV2"]
            if len(model_v2.laneLines) > 0:
                model_v2_lanes = model_v2.laneLines

        if self.sm.updated["carState"]:
            car_state = self.sm["carState"]

        # Detect lines WITH calibration support
        if left_frame is not None and self.controller.line_controller is not None:
            try:
                stop_lines, all_lanes = self.controller.detect_lines(
                    left_frame, depth_map, road_mask=road_mask,
                    model_v2_lanes=model_v2_lanes,  # NEW: Pass for calibration
                    car_state=car_state              # NEW: Pass for gating
                )

                # ... rest of publishing ...
```

## Calibration Parameters Storage

Store in `/data/params/d/StereoLaneCalibration`:

```json
{
  "scale_x": 1.05,      // Stereo lateral measurements are 5% wider than camerad
  "offset_x": 0.12,     // Stereo is shifted 12cm right
  "scale_y": 0.98,      // Stereo forward measurements are 2% shorter
  "offset_y": -0.5,     // Stereo origin is 50cm ahead
  "r2_x": 0.95,         // 95% fit quality (lateral)
  "r2_y": 0.93,         // 93% fit quality (forward)
  "num_samples": 150    // Used 150 calibration samples
}
```

## Benefits

### 1. Production-Quality Stereo Calibration ✅
- Use proven camerad pipeline as ground truth
- Automatic calibration during first boot
- No manual calibration needed

### 2. Handles Different Lenses ✅
- Computes transform between stereo and main camera
- Accounts for focal length, distortion, position differences
- Affine transform is simple but effective

### 3. Persistent Calibration ✅
- Saved to params (survives reboots)
- Only calibrates once (unless reset)
- Can recalibrate if quality degrades

### 4. Validation Metrics ✅
- R² score shows calibration quality
- Can reject bad calibrations (R² < 0.9)
- Logs calibration status for debugging

### 5. Cross-Checking Enabled ✅
- After calibration, stereo lanes are in **same coordinate system** as camerad
- Can directly compare: `if |stereod_lane.x - camerad_lane.x| < 0.3m: confidence++`
- High confidence when both agree

## Calibration Quality Checks

```python
def validate_calibration(calibration: StereoCalibration) -> bool:
    """Check if calibration is reasonable."""

    # Scale should be close to 1.0 (within 20%)
    if not (0.8 <= calibration.scale_x <= 1.2):
        logger.error(f"❌ Lateral scale out of range: {calibration.scale_x}")
        return False

    if not (0.8 <= calibration.scale_y <= 1.2):
        logger.error(f"❌ Forward scale out of range: {calibration.scale_y}")
        return False

    # Offset should be small (within 1 meter)
    if abs(calibration.offset_x) > 1.0:
        logger.error(f"❌ Lateral offset too large: {calibration.offset_x}m")
        return False

    if abs(calibration.offset_y) > 2.0:
        logger.error(f"❌ Forward offset too large: {calibration.offset_y}m")
        return False

    # R² should be high (>0.9)
    if calibration.r2_x < 0.9 or calibration.r2_y < 0.9:
        logger.error(f"❌ Calibration quality too low: R²_x={calibration.r2_x}, R²_y={calibration.r2_y}")
        return False

    logger.info("✅ Calibration validation passed")
    return True
```

## Testing Plan

### Phase 1: Collect Calibration Data
1. Fresh boot on straight road
2. Drive 20-40 mph for 2 minutes
3. Verify 100+ samples collected
4. Check R² > 0.9

### Phase 2: Verify Calibration
1. Check calibration params are reasonable
2. Compare calibrated stereo lanes vs camerad
3. Error should be < 30cm

### Phase 3: Production Use
1. After calibration, stereo lanes should match camerad
2. Cross-checking confidence should be high
3. Monitor for drift over time

## Implementation Checklist

- [ ] Add `StereoCalibrationCollector` class
- [ ] Add `StereoCalibrationComputer` class
- [ ] Add `StereoCalibration` dataclass
- [ ] Add `CalibratedLineController` class
- [ ] Update `GroundController.detect_lines()` to pass calibration data
- [ ] Update `groundd.py` to subscribe to modelV2
- [ ] Add calibration storage (Params)
- [ ] Add calibration validation
- [ ] Add UI indicator for calibration status
- [ ] Test on real vehicle

## UI Integration

Add calibration status to UI:

```python
# In selfdrive/ui/qt/offroad/eop_panel.cc

{
  "StereoCalibrationStatus",
  tr("Stereo Lane Calibration"),
  tr("Status: ") + (stereo_calib_complete ? tr("✅ Calibrated") : tr("⏳ Collecting samples...")),
}
```

---

**Summary**: This design uses camerad's proven lane detection as ground truth during initial straight-line calibration to automatically calibrate the stereo coordinate system. After calibration, stereo detections are transformed to match camerad's coordinate space, enabling direct cross-checking for high-confidence steering.
