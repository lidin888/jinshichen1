# Handling Overlapping Objects in Stereod

**Date:** 2025-10-24
**Question:** How does the control system handle overlapping objects (truck behind car, car behind bike)?

---

## Problem Statement

When objects overlap in the camera view:
- **Bounding boxes overlap** → ambiguous which object is closer
- **Without masks:** System might track wrong object (e.g., truck behind car)
- **Safety risk:** Incorrect speed control decisions

### Example Scenarios

#### Scenario 1: Truck Behind Passenger Car
```
Camera view:
┌──────────────────┐
│    [Truck Bbox]  │  ← Larger bbox, overlaps car
│  ┌────────┐      │
│  │  Car   │      │  ← Smaller, but actually closer!
│  └────────┘      │
└──────────────────┘

Without masks:
- Truck bbox larger → might compute depth from wrong pixels
- Risk: System thinks truck is at 20m, but car is at 15m
- Wrong decision: Doesn't brake enough for car

With YOLOv8-seg masks:
Car mask:   ░░░░░░  → Depth from ONLY car pixels → 15m ✅
Truck mask: ▓▓▓▓▓▓▓ → Depth from ONLY truck pixels → 25m ✅
Control: Tracks car at 15m, correct speed control ✅
```

#### Scenario 2: Car Behind Bicycle
```
Camera view:
┌──────────────────┐
│  [Car────────]   │  ← Wide bbox
│    [Bike]        │  ← Small, but closer!
└──────────────────┘

Without masks:
- Car bbox dominates
- Might miss bike entirely or compute wrong distance

With YOLOv8-seg masks:
Bike mask: ░░  → Depth 8m → High priority (closest)
Car mask:  ▓▓▓ → Depth 15m → Lower priority
Control: Slows for bike at 8m ✅
```

---

## Solution: YOLOv8-seg Segmentation Masks

### How Masks Solve Overlapping

**1. Separate Object Pixels**
```python
# WITHOUT masks (bbox only):
truck_bbox = [x1, y1, x2, y2]
car_bbox = [x1', y1', x2', y2']  # Overlaps!

# Depth computed from ENTIRE bbox (includes background/other objects)
truck_depth = depth_map[y1:y2, x1:x2].median()  # WRONG - includes car pixels!

# WITH masks:
truck_mask = [0,0,0,1,1,1,1,1,...]  # Only truck pixels
car_mask = [1,1,1,0,0,0,0,0,...]    # Only car pixels

# Depth computed ONLY from object pixels
truck_depth = depth_map[truck_mask].median()  # CORRECT - truck pixels only
car_depth = depth_map[car_mask].median()      # CORRECT - car pixels only
```

**2. Accurate 3D Positioning**
```python
def project_detection_to_3d(detection, depth_map):
    if detection.has_mask:
        # Use mask pixels for accurate depth
        mask_pixels = detection.mask > 0
        depth_values = depth_map[mask_pixels]
        valid_depths = depth_values[depth_values > 0.1]

        if len(valid_depths) > 0:
            obj_depth = np.median(valid_depths)  # Robust to outliers
        else:
            obj_depth = None  # No valid depth
    else:
        # Fallback to bbox center (less accurate)
        cx, cy = bbox_center(detection.bbox)
        obj_depth = depth_map[int(cy), int(cx)]

    return obj_depth
```

---

## Impact on Control Systems

### Longitudinal Control (Speed/Braking)

**Problem it solves:**
- Correctly identifies **which object** to follow/avoid
- Prevents false braking for distant objects behind close ones
- Prevents insufficient braking when close object hidden behind bbox

**Implementation in `longitudinald.py`:**
```python
# Get all tracked objects from stereod
tracked_objects = sm['stereoCameraObjects'].objects

# Filter by lane and sort by distance
in_lane_objects = [obj for obj in tracked_objects if is_in_lane(obj)]
in_lane_objects.sort(key=lambda obj: obj.dRel)  # Sort by distance

# Track CLOSEST object (most important)
lead_vehicle = in_lane_objects[0] if in_lane_objects else None

if lead_vehicle:
    # With accurate depth from masks:
    # - lead_vehicle.dRel is CORRECT (from mask pixels, not bbox)
    # - No confusion from overlapping objects
    target_speed = calculate_following_speed(lead_vehicle.dRel, lead_vehicle.vRel)
```

### Lateral Control (Steering)

**Problem it solves:**
- Accurate lateral position (`yRel`) for path planning
- Prevents swerving due to ambiguous object positions

**Implementation in `laterald.py`:**
```python
# Compute drivable area avoiding obstacles
for obj in tracked_objects:
    if obj.has_mask:
        # Use precise mask boundary for path planning
        obstacle_polygon = mask_to_polygon(obj.mask, obj.dRel)
        path_planner.add_obstacle(obstacle_polygon)
    else:
        # Fallback to bbox (conservative - wider avoidance)
        obstacle_rect = bbox_to_rectangle(obj.bbox, obj.dRel)
        path_planner.add_obstacle(obstacle_rect)
```

---

## Testing Strategy

### Scenario Tests

**Test 1: Truck Behind Car**
```python
def test_overlapping_truck_behind_car():
    # Setup: Truck at 25m, car at 15m, bboxes overlap
    frame = load_test_frame("truck_behind_car.jpg")
    depth_map = load_depth_map("truck_behind_car_depth.npy")

    detections = yolo_detector.infer(frame)

    # Find car and truck
    car = [d for d in detections if d.label == "car"][0]
    truck = [d for d in detections if d.label == "truck"][0]

    # Project to 3D
    car_3d = project_to_3d(car, depth_map)
    truck_3d = project_to_3d(truck, depth_map)

    # ASSERT: Car is closer than truck
    assert car_3d.dRel < truck_3d.dRel
    assert car_3d.dRel ≈ 15.0  # Car at 15m
    assert truck_3d.dRel ≈ 25.0  # Truck at 25m

    # Control decision
    lead = min([car_3d, truck_3d], key=lambda x: x.dRel)
    assert lead.label == "car"  # Follow car, not truck ✅
```

**Test 2: Car Behind Bike**
```python
def test_car_behind_bike():
    detections = yolo_detector.infer(load_test_frame("car_behind_bike.jpg"))
    depth_map = load_depth_map("car_behind_bike_depth.npy")

    bike = [d for d in detections if d.label == "bicycle"][0]
    car = [d for d in detections if d.label == "car"][0]

    bike_3d = project_to_3d(bike, depth_map)
    car_3d = project_to_3d(car, depth_map)

    assert bike_3d.dRel < car_3d.dRel  # Bike closer
    assert bike_3d.dRel ≈ 8.0
    assert car_3d.dRel ≈ 15.0

    lead = min([bike_3d, car_3d], key=lambda x: x.dRel)
    assert lead.label == "bicycle"  # Slow for bike ✅
```

---

## Benefits Summary

| Scenario | Without Masks | With YOLOv8-seg Masks |
|----------|---------------|----------------------|
| **Truck behind car** | Might track truck bbox (wrong) | Tracks car pixels (correct) ✅ |
| **Car behind bike** | Might miss bike or get wrong depth | Separates bike/car correctly ✅ |
| **Overlapping bboxes** | Ambiguous which object closer | Pixel-level separation ✅ |
| **Control accuracy** | Risk of wrong speed decision | Correct following distance ✅ |
| **Safety** | Potential collision risk | Improved safety ✅ |

---

## Implementation Status

- ✅ YOLOv8-seg mask parsing implemented in `yolo_rknn.py`
- ✅ Detection dataclass includes `mask` field
- ✅ `has_mask` property for checking mask availability
- ⏳ Integration into stereod 3D projection (next step)
- ⏳ Update `longitudinald` and `laterald` to use mask data
- ⏳ Add scenario tests for overlapping objects

---

## References

- YOLOv8-seg implementation: `selfdrive/modeld/vision/yolo_rknn.py`
- Stereod 3D projection: `selfdrive/stereod/stereod.py:314`
- Longitudinal control: `selfdrive/controls/lib/longitudinal_mpc_lib/`
- Lateral control: `selfdrive/controls/lib/lateral_planner.py`
