# Thailand Road Obstacles - Detection & Classification

**Date:** 2025-10-24
**Purpose:** Document Thailand-specific road obstacles for YOLO model training and drivable area exclusion

---

## Thailand Road Environment Challenges

Unlike highways in developed countries, Thai roads have diverse obstacles:

### Common Obstacles
1. **Vehicles**
   - Cars, trucks, buses, vans
   - **Tuk-tuks** (3-wheeled taxis) - unique to Thailand
   - Songthaews (pickup truck buses)
   - Food carts/vendor vehicles

2. **Two-Wheelers**
   - Motorcycles (extremely common, often 3-4 per lane)
   - Scooters
   - Bicycles
   - Electric bikes

3. **Animals** (especially rural/suburban areas)
   - **Dogs** (stray dogs very common)
   - **Cats**
   - **Cows** (sacred, often roam freely)
   - **Buffalo** (water buffalo in rural areas)
   - **Elephants** (tourist areas, northern Thailand)
   - Chickens, ducks (villages)

4. **People**
   - Pedestrians crossing anywhere (not just crosswalks)
   - Street vendors
   - Motorcyclists stopped in lane
   - People pushing carts
   - Children playing near roads

5. **Objects**
   - Traffic cones (common at construction)
   - Barriers, barricades
   - **Potholes** (very common, varying sizes)
   - **Speed bumps** (often unmarked, sudden)
   - Tires (used as barriers or debris)
   - Fallen trees/branches
   - Flood debris (rainy season)
   - Market stalls encroaching on road

---

## YOLO Model Requirements

### Training Dataset Composition

**COCO Base Classes (keep):**
- `person` (0)
- `bicycle` (1)
- `car` (2)
- `motorcycle` (3)
- `bus` (5)
- `truck` (7)
- `dog` (16)
- `cat` (15)
- `cow` (19)
- `elephant` (20)

**Custom Thailand Classes (add):**
- `tuk-tuk` - 3-wheeled taxi (critical for Thailand)
- `food-cart` - Street vendor cart
- `traffic-cone` - Construction/warning
- `barrier` - Road barrier, barricade
- `pothole` - **Large/visible potholes only** (small ones detected by missing depth)
- `speed-bump` - **Unmarked speed bumps** (marked ones OK to drive over slowly)
- `tire` - Debris or barrier
- `flood-debris` - Branches, trash after flooding

**Total Classes:** ~18-20 (10 COCO + 8-10 custom)

### Training Data Collection

**Sources:**
1. Thailand dashcam datasets (YouTube, Thai dashcam channels)
2. Google Street View (Thai cities/highways)
3. Custom collection: Mount cameras on test vehicle
4. Existing datasets:
   - BDD100K (some Thai/Asian roads)
   - India Driving Dataset (similar conditions)
   - Custom annotation of Thai roads

**Annotation Strategy:**
- Use CVAT or LabelStudio for segmentation annotation
- Focus on obstacle boundaries (pixel-precise masks)
- Label occlusions (partially hidden objects)
- Annotate at various distances (5m - 50m)

**Dataset Size:**
- Minimum: 5,000 images × 18 classes = 90,000 annotations
- Recommended: 10,000+ images for robustness
- Include day/night, rain, fog conditions

---

## Obstacle Classification Strategy

### When YOLO Model Retrained

```python
# stereod.py - Update OBSTACLE_CLASSES
OBSTACLE_CLASSES = {
    # COCO standard classes
    0: 'person',
    1: 'bicycle',
    2: 'car',
    3: 'motorcycle',
    5: 'bus',
    7: 'truck',
    15: 'cat',
    16: 'dog',
    19: 'cow',
    20: 'elephant',

    # Custom Thailand classes (IDs will be 80+)
    80: 'tuk-tuk',
    81: 'food-cart',
    82: 'traffic-cone',
    83: 'barrier',
    84: 'pothole',  # Visible potholes only
    85: 'speed-bump',
    86: 'tire',
    87: 'flood-debris',
}

# Map to cereal ObstacleType enum
def _classify_obstacle(cls_id: int) -> log.CameraObject.ObstacleType:
    """Map YOLO class ID to cereal ObstacleType."""
    if cls_id in (2, 5, 7, 80, 81):  # car, bus, truck, tuk-tuk, food-cart
        return log.CameraObject.ObstacleType.vehicle
    elif cls_id in (1, 3):  # bicycle, motorcycle
        return log.CameraObject.ObstacleType.motorcycle
    elif cls_id == 0:  # person
        return log.CameraObject.ObstacleType.person
    elif cls_id in (15, 16, 19, 20):  # cat, dog, cow, elephant
        return log.CameraObject.ObstacleType.animal
    elif cls_id == 85:  # speed-bump
        return log.CameraObject.ObstacleType.speedBump
    elif cls_id in (82, 83):  # traffic-cone, barrier
        return log.CameraObject.ObstacleType.cone
    elif cls_id in (84, 86, 87):  # pothole, tire, flood-debris
        return log.CameraObject.ObstacleType.debris
    else:
        return log.CameraObject.ObstacleType.unknown
```

---

## Drivable Area Exclusion Logic

### Current Implementation (stereod.py:494-538)

```python
def _create_yolo_exclusion_mask(detections):
    """
    Exclude ALL obstacles from drivable area (conservative approach).

    Current: TACO model (garbage), so exclude all 61 classes
    After retrain: Exclude specific obstacle classes
    """
    OBSTACLE_CLASSES = set(range(61))  # Temporary: all TACO classes

    # After retrain, use specific classes:
    # OBSTACLE_CLASSES = {
    #   0, 1, 2, 3, 5, 7,        # person, bicycle, car, motorcycle, bus, truck
    #   15, 16, 19, 20,          # cat, dog, cow, elephant
    #   80, 81, 82, 83, 84, 85, 86, 87,  # Custom Thailand classes
    # }
```

### Why Exclude ALL Detected Obstacles?

**Safety-first approach:**
1. **Person** - Must avoid (highest priority)
2. **Animals** - Unpredictable movement, must avoid
3. **Vehicles** - Obvious exclusion
4. **Motorcycles** - May be stopped in lane
5. **Cones/Barriers** - Mark construction, lane closures
6. **Debris** - Tires, branches may damage vehicle

**What NOT to exclude:**
- Small road markings (arrows, text) - not obstacles
- Shadows - depth + segmentation will filter
- Road signs on side - outside drivable area already

---

## Special Cases

### 1. Tuk-Tuks
**Challenge:** Unique 3-wheeled shape, not in COCO dataset

**Detection:**
- Train custom class with Thai dashcam data
- Typical size: 1.5m wide × 2.5m long × 1.8m tall
- Often stops suddenly, reverses without warning

**Classification:** `ObstacleType.vehicle` (treat as small car)

### 2. Street Animals (Dogs, Cats)
**Challenge:** Small, fast-moving, unpredictable

**Detection:**
- COCO classes already exist (dog=16, cat=15)
- Need training on street animals (not just pets)
- Low confidence OK if mask-based depth confirms presence

**Classification:** `ObstacleType.animal`

**Control Response:**
- Slow down gradually (don't swerve suddenly)
- Allow animal time to move
- Audio warning (horn)

### 3. Large Animals (Cows, Buffalo, Elephants)
**Challenge:** Slow-moving, may be in middle of road

**Detection:**
- COCO classes exist (cow=19, elephant=20)
- Buffalo similar to cow (use cow class)
- Large size helps detection (easier than small animals)

**Classification:** `ObstacleType.animal`

**Control Response:**
- **Emergency stop** if close (< 10m)
- Animals won't move quickly
- Wait for animal to clear road

### 4. Potholes
**Two Detection Methods:**

**Method A: YOLO Detection (large/visible potholes)**
- Train on images of large potholes (> 30cm)
- Use segmentation mask for precise boundary
- Classification: `ObstacleType.debris`

**Method B: Missing Stereo Depth (all potholes)**
- Dark/wet potholes → stereo matching fails
- Missing depth within road mask → non-drivable
- **More reliable than YOLO for small potholes**

**Combined Approach:**
- YOLO detects large visible potholes (advance warning)
- Missing depth detects all potholes (including small/dark)
- Drivable area marks as non-drivable (both methods)

### 5. Speed Bumps
**Challenge:** Often unmarked, sudden, various heights

**Detection:**
- YOLO for visible/painted speed bumps
- Height deviation (> 10cm) for unmarked bumps
- Geometry: long (> 2m) + wide + low (< 20cm)

**Classification:** `ObstacleType.speedBump`

**Control Response:**
- Slow to < 20 km/h before crossing
- Different from pothole (can drive over vs must avoid)

---

## Tracking Strategy (TrackD Integration)

### High Priority (Always Track)
- `person` - Track motion, predict trajectory
- `motorcycle` - Fast-moving, need velocity estimation
- `vehicle` - Standard tracking (Kalman filter)

### Medium Priority (Track if Moving)
- `animal` - Track if moving, static after 2s → ignore
- `tuk-tuk` - Similar to vehicle tracking

### Low Priority (Static Obstacles)
- `cone`, `barrier` - Mark as static, no velocity tracking
- `debris` - Static, track position only
- `speedBump` - Static, remember location

### No Tracking (Represented in Drivable Area)
- `pothole` - Not a tracked object, part of drivable area mask
- Small debris (< 30cm) - Not worth tracking individually

---

## Model Training Recommendations

### YOLOv8-seg Architecture
- **Model Size:** YOLOv8n-seg (nano) or YOLOv8s-seg (small)
- **Input:** 640×640 (balance speed vs accuracy)
- **Output:** Bounding boxes + segmentation masks
- **FPS:** 15+ Hz on RK3588 NPU (6 TOPS)

### Training Parameters
```python
# YOLOv8-seg training
model = YOLO('yolov8n-seg.pt')  # Start from pretrained
results = model.train(
    data='thailand_roads.yaml',
    epochs=100,
    imgsz=640,
    batch=16,
    augment=True,  # Heavy augmentation for robustness
    hsv_h=0.015,  # Color jitter (day/night)
    hsv_s=0.7,
    hsv_v=0.4,
    degrees=10,  # Rotation augmentation
    translate=0.1,
    scale=0.5,
    flipud=0.5,  # Vertical flip (for dashcam)
    mosaic=1.0,  # Mosaic augmentation
)
```

### Dataset YAML
```yaml
# thailand_roads.yaml
train: /path/to/train/images
val: /path/to/val/images

nc: 18  # Number of classes
names:
  0: person
  1: bicycle
  2: car
  3: motorcycle
  5: bus
  7: truck
  15: cat
  16: dog
  19: cow
  20: elephant
  80: tuk-tuk
  81: food-cart
  82: traffic-cone
  83: barrier
  84: pothole
  85: speed-bump
  86: tire
  87: flood-debris
```

### Validation Metrics
- **mAP@0.5:** > 0.70 (70% mean Average Precision)
- **mAP@0.5:0.95:** > 0.50
- **Person detection:** > 0.85 (critical for safety)
- **Animal detection:** > 0.70 (unpredictable movement)
- **Vehicle detection:** > 0.80 (common obstacle)

---

## Deployment Checklist

### Phase 1: Model Training
- [ ] Collect 10,000+ Thailand road images
- [ ] Annotate with segmentation masks (CVAT/LabelStudio)
- [ ] Train YOLOv8-seg on Thailand dataset
- [ ] Validate on test set (> 70% mAP)
- [ ] Test on Thai dashcam videos

### Phase 2: Model Conversion
- [ ] Export to ONNX: `model.export(format='onnx')`
- [ ] Convert ONNX → RKNN on x86_64 PC
- [ ] Validate RKNN accuracy (< 2% degradation)
- [ ] Copy .rknn file to device: `selfdrive/modeld/models/`

### Phase 3: Code Integration
- [ ] Update `OBSTACLE_CLASSES` in stereod.py
- [ ] Add `_classify_obstacle()` function
- [ ] Set `obj.obstacleType` for each detection
- [ ] Test drivable area exclusion with real detections

### Phase 4: Hardware Testing
- [ ] Test on Thai roads (urban, rural, highway)
- [ ] Verify obstacle detection accuracy
- [ ] Check drivable area boundaries
- [ ] Validate control responses (slow for animals, stop for people)

---

## Summary

**Thailand Road Obstacles (18 classes):**
- ✅ COCO Standard: person, bicycle, car, motorcycle, bus, truck, dog, cat, cow, elephant
- ✅ Custom Thailand: tuk-tuk, food-cart, traffic-cone, barrier, pothole, speed-bump, tire, flood-debris

**Cereal ObstacleType Enum (9 types):**
- unknown, vehicle, motorcycle, person, animal, bump, speedBump, debris, cone

**Current Status:**
- ✅ Schema updated with Thailand obstacle types
- ✅ Exclusion logic ready (currently excludes all TACO detections)
- ⏳ Pending: YOLOv8-seg training on Thailand dataset
- ⏳ Pending: ONNX → RKNN conversion
- ⏳ Pending: Real hardware testing

**Key Insight:**
Thailand roads require more diverse obstacle detection than typical highway autonomy. Animals, tuk-tuks, and unpredictable pedestrians make conservative drivable area exclusion critical for safety.
