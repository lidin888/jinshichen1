# Enhanced Openpilot Architecture Research
## groundd, gridd, voxel Tracking, and Daemon Separation

**Date:** 2025-11-09  
**Scope:** Complete architectural analysis of ground/grid/voxel tracking system  
**Focus:** Understanding current design and rationale for voxeld separation

---

## Executive Summary

The codebase implements a **clear architectural separation** between:
- **groundd**: Static ground-based object detection (potholes, bumps, edges)
- **gridd**: Dynamic object above-ground occupancy grid (vehicles, pedestrians)
- **stereod**: Low-level depth/YOLO processing with voxel clustering as fallback
- **trackd**: Multi-camera object fusion and stable tracking

**Key finding:** Voxel clustering (in `voxel.py`) is currently used ONLY in stereod for fallback "unknown obstacle" detection when YOLO detections fail. It is **not** a separate daemon and should remain embedded in stereod because:
1. It depends on raw XYZ point clouds from stereo matching
2. It's a low-level clustering algorithm (not object tracking)
3. It has no temporal state - purely spatial processing
4. Splitting it would create unnecessary latency and data copying

However, a separate **voxeld daemon could be justified** IF:
- You want multi-frame voxel tracking (temporal consistency)
- You need independent scaling of voxel processing
- You want to fuse voxel tracking with other modalities (radar, etc.)

---

## 1. GROUNDD - Static Ground Object Detection

### Purpose
Detects **stationary objects on/below the ground surface**: potholes, speedbumps, road edges, surface quality assessment.

### Responsibilities
- Extract static obstacle types from stereoObjects feed
- Analyze road surface quality and drivability (using PP-LiteSeg if available)
- Extract 3D road geometry (edges, lanes) from depth maps
- Publish groundObjects message for downstream consumers

### Key Files
```
/home/vcar/EnhancedOpenpilot/selfdrive/groundd/
├── groundd.py                      # Main daemon (20 FPS loop)
├── controller.py                   # Ground controller with RKNN model integration
├── ground_geometry.py              # Road edge extraction from seg mask + depth
├── traffic_light_classifier.py     # HSV-based traffic light state classifier
├── test_groundd.py                 # Unit tests
├── test/
│   ├── test_ground_geometry.py     # Geometry extraction tests
│   ├── test_segmentation_parsing.py # Seg mask parsing tests
│   ├── test_ground_e2e_integration.py
│   ├── test_ground_message_flow.py
│   └── test_traffic_light_classification.py # Traffic light tests
├── models/                         # Model storage
│   ├── pothole_detection.rknn      # Pothole detection RKNN
│   ├── pothole_metadata.pkl        # Detection metadata
│   └── pp_liteseg.rknn             # Road segmentation RKNN
├── README.md                       # Usage and configuration
├── DESIGN_CONCEPT.md               # Architectural design doc
└── SConscript                      # Build configuration
```

### Architecture
```
stereoObjects (from stereod)
    ↓ (filter static obstacles)
    ├─→ bump, speedBump, debris, cone, trafficLight
    │
    ├─→ GroundController
    │   ├─ Pothole detection (RKNN or CPU fallback)
    │   ├─ Road surface analysis (PP-LiteSeg or texture analysis)
    │   └─ 3D geometry extraction (depth + segmentation)
    │
stereoGround (from stereod)
    ├─→ Segmentation mask parsing
    ├─→ Road edge extraction (left + right boundaries)
    └─→ Confidence scoring
    
    ↓
    
groundObjects (published)
    ├─ objects: List[GroundObject]
    │   ├─ trackId, prob, dRel, yRel, vRel (0 for static)
    │   ├─ x[], y[] (trajectory points)
    │   ├─ groundType (pothole, bump, debris, etc.)
    │   ├─ depth, width, length
    │   └─ cameraSources, measured, stationary
    │
    └─ roadGeometry
        ├─ roadEdges (left + right as XYZData)
        ├─ laneLines (future)
        ├─ roadEdgeConfidence
        └─ validRange (0-192m)
```

### Message Flow
```
Inputs:
├─ stereoObjects (from stereod) → Extract static objects
├─ stereoGround (from stereod) → Seg mask + depth info
├─ carState → Velocity for "should process" check
├─ liveCalibration → Camera calibration (future)
└─ VisionIPC streams → Direct camera access (optional)

Outputs:
└─ groundObjects → Published to gridd, trackd, controlsd
```

### Static Obstacle Types (from object_filter.py)
```python
STATIC_OBSTACLE_TYPES = {
  log.CameraObject.ObstacleType.bump,          # Small ground bump
  log.CameraObject.ObstacleType.speedBump,     # Speed bump (wide)
  log.CameraObject.ObstacleType.debris,        # Road debris
  log.CameraObject.ObstacleType.cone,          # Traffic cone
  log.CameraObject.ObstacleType.trafficLight,  # Traffic signal (groundd classifies state)
}
```

### Traffic Light Classification (groundd responsibility)
Traffic lights are detected by stereod (YOLO) but **classified by groundd** for state determination:
- **stereod**: Detects traffic light bounding box (obstacleType = trafficLight)
- **groundd**: Extracts ROI from camera frame and runs HSV-based classifier
- **Output**: `GroundObject` with `trafficLightState` (red/yellow/green/unknown) and `trafficLightConfidence`

**Rationale**: Traffic lights are static ground infrastructure, so state classification belongs in groundd (separation of concerns).

### Cereal Schema (groundObjects)
```capnp
struct GroundObjects @0xa1b2c3d4e5f67893 {
  mdMonoTime @0 :UInt64;
  carStateMonoTime @1 :UInt64;
  objects @2 :List(GroundObject);
  roadSurface @3 :RoadSurface;
  roadGeometry @4 :RoadGeometry;

  struct GroundObject {
    trackId @0 :UInt64;
    prob @1 :Float32;
    dRel @2 :Float32;          # Forward distance (m)
    yRel @3 :Float32;          # Lateral distance (m)
    vRel @4 :Float32;          # Relative velocity (0 for static)
    x @5 :List(Float32);       # Trajectory points
    y @6 :List(Float32);
    xStd @7 :Float32;          # Position uncertainty
    yStd @8 :Float32;
    groundType @9 :GroundType; # pothole, bump, debris, etc.
    depth @10 :Float32;        # 3D depth/height
    width @11 :Float32;        # Width (m)
    length @12 :Float32;       # Length (m)
    cameraSources @13 :List(Text);  # ["stereo"]
    measured @14 :Bool;        # Direct stereo measurement
    stationary @15 :Bool;      # All ground objects are static

    # Traffic light classification (groundd-specific)
    trafficLightState @16 :TrafficLightState;  # red, yellow, green, unknown
    trafficLightConfidence @17 :Float32;       # Classification confidence (0.0-1.0)

    enum TrafficLightState {
      unknown @0;
      red @1;
      yellow @2;
      green @3;
    }
  }
  
  struct RoadSurface {
    drivableProb @0 :Float32;
    condition @1 :GroundType;
    roughness @2 :Float32;     # 0.0 = smooth, 1.0 = rough
  }

  struct RoadGeometry {
    roadEdges @0 :List(XYZData);     # Left and right boundaries
    laneLines @1 :List(XYZData);     # Future: detected lane lines
    roadEdgeConfidence @2 :Float32;
    detectionSource @3 :DetectionSource;  # hybrid, depth_only, model_only
    validRange @4 :Float32;          # Max reliable distance (m)
    laneLineConfidence @5 :List(Float32);
    visionAgreement @6 :Float32;      # Agreement with modeld output
  }

  enum GroundType {
    unknown @0;
    smooth @1;       # Normal road
    rough @2;        # Minor bumps
    pothole @3;      # Depression
    crack @4;        # Linear discontinuity
    bump @5;         # Speed bump
    debris @6;       # Road debris
  }

  enum DetectionSource {
    hybrid @0;       # Combined depth + segmentation
    depth_only @1;   # Only depth map analysis
    model_only @2;   # Only RKNN model
  }
}
```

### Processing Pipeline
1. **Subscribe** to stereoObjects, stereoGround, carState
2. **Filter** static obstacle types from stereoObjects
3. **Parse** segmentation mask from stereoGround (PP-LiteSeg output)
4. **Extract** road geometry using edge detection on seg mask + depth map
5. **Detect** ground objects using RKNN pothole model or CPU fallback
6. **Publish** groundObjects message (20 Hz)

### Controller Logic
```python
GroundController.process_frame(frame, depth_map) → GroundObjectPayload
├─ _analyze_road_surface(frame, segmentation)
│  ├─ With segmentation: analyze texture per class
│  └─ Fallback: Sobel gradient for roughness
├─ _detect_ground_objects(frame, depth_map)
│  ├─ Run pothole RKNN inference
│  └─ Filter by confidence, depth, size
└─ _convert_to_ground_objects() → List[GroundObject]
```

### Integration Points
- **stereod** → Publishes stereoObjects, stereoGround
- **gridd** → Can consume groundObjects for grid occupancy (currently manual)
- **trackd** → Optional: track ground objects for temporal consistency
- **controlsd** → Receives groundObjects for suspension/comfort adjustments
- **pathd** → Uses potholes for speed planning (future)

---

## 2. GRIDD - Dynamic Object Occupancy Grid

### Purpose
Maintains a **2D occupancy grid** of dynamic objects above ground: vehicles, pedestrians, cyclists, predicted trajectories.

### Responsibilities
- Fuse camera objects from multiple cameras (stereo, rear-left, rear-right)
- Fuse tracked objects from trackd
- Fuse predicted objects for trajectory costs
- Apply ground boundaries from stereoGround
- Maintain exponential decay for moving objects
- Publish occupancyGrid for path planning

### Key Files
```
/home/vcar/EnhancedOpenpilot/selfdrive/gridd/
├── gridd.py                # Main daemon (20 Hz loop)
├── grid/
│   ├── __init__.py
│   └── grid_map.py         # GridMap class (cell marking, decay, serialization)
├── ground.py               # GroundProjector (applies road boundaries to grid)
├── object_filter.py        # Static obstacle filtering
└── test/
    ├── test_grid_map.py
    └── test_object_filter.py
```

### Architecture
```
Input Sources:
├─ stereoObjects (camera detections)
│  └─ Filter: remove static obstacles (bump, speedBump, debris, etc.)
│
├─ rearLeftObjects
├─ rearRightObjects
│
├─ trackedObjects (from trackd)
│  └─ Fused multi-camera objects with stable trackIds
│
├─ predictedObjects (from predictd)
│  └─ Trajectory predictions for cost mapping
│
└─ stereoGround (road boundaries)
   └─ Left/right boundary lines + confidence map
   
    ↓ (GridFusion.run() @ 20Hz)
    
GridMap (60m × 24m, 1m cells)
├─ occupancy: float32 grid [occupancy probability]
├─ cost: float32 grid [traversal cost]
└─ decay: exponential decay with time

    ↓
    
occupancyGrid (published)
├─ timestamp, frameId, sourceFlags
├─ layers: List[OccupancyGridLayer]
│  ├─ "occupancy" layer (0-1 probability)
│  └─ "cost" layer (path planning cost)
└─ sourceFlags (bitmask indicating contributing sources)
```

### Occupancy Grid Configuration
```python
GridConfig:
  resolution: 1.0 m/cell
  forward_range: (0.0, 60.0) m
  lateral_range: (-12.0, 12.0) m
  
  Width: 24 cells (lateral)
  Height: 60 cells (forward)
  
  Decay time: 2.0 seconds
  Base cost: 1.0
  Obstacle cost: 100.0
  Offroad cost: 200.0
```

### Message Flow
```
GridFusion.run():
├─ Decay grid occupancy by dt
├─ Clear cost layer to base_cost
├─ Update messages (sm.update)
│
├─ If stereoObjects updated:
│  ├─ Filter dynamic objects (remove static types)
│  └─ For each object: mark_box(dRel, yRel, length, width, prob)
│
├─ If rearLeftObjects/rearRightObjects updated:
│  └─ Same filtering and marking as stereoObjects
│
├─ If trackedObjects updated:
│  ├─ Use actual object footprints from tracking
│  └─ mark_box() with prob from tracker
│
├─ If predictedObjects updated:
│  ├─ For each prediction trajectory:
│  └─ raise_path_cost(points, max_cost, decay=0.2)
│
├─ If stereoGround updated:
│  └─ GroundProjector.apply()
│     └─ apply_ground_boundaries(left, right, distances)
│        └─ Mark inside drivable area as low occupancy (0.2)
│        └─ Mark outside (shoulders) as offroad_cost
│
└─ Serialize to occupancyGrid message
   ├─ Two layers: occupancy + cost
   ├─ sourceFlags (bitmask of contributing sources)
   └─ Publish on "occupancyGrid" topic
```

### Source Flags
```python
SOURCE_STEREO = 1 << 0        # Stereo camera detections
SOURCE_REAR_LEFT = 1 << 1     # Rear-left camera detections
SOURCE_REAR_RIGHT = 1 << 2    # Rear-right camera detections
SOURCE_TRACKED = 1 << 3       # Tracked objects from trackd
SOURCE_ROUTE = 1 << 4         # Navigation data
SOURCE_PREDICTED = 1 << 5     # Predicted trajectories
```

### Static vs Dynamic Classification
```python
# gridd EXCLUDES (groundd processes instead):
STATIC_OBSTACLE_TYPES = {
  CameraObject.ObstacleType.bump,
  CameraObject.ObstacleType.speedBump,
  CameraObject.ObstacleType.debris,
  CameraObject.ObstacleType.cone,
  CameraObject.ObstacleType.trafficLight,
}

def filter_dynamic_camera_objects(objects):
    return [obj for obj in objects if not is_static_camera_object(obj)]
```

### Cereal Schema (occupancyGrid)
```capnp
struct OccupancyGrid @0xd4c3b2a1908f7e6d {
  timestamp @0 :UInt64;     # Monotonic time (ns)
  frameId @1 :UInt32;       # Sequential frame counter
  
  resolution @2 :Float32;   # 1.0 m/cell
  width @3 :UInt16;         # 24 cells (lateral)
  height @4 :UInt16;        # 60 cells (forward)
  originX @5 :Float32;      # -12.0 (left edge)
  originY @6 :Float32;      # 0.0 (ego position)
  yaw @7 :Float32;          # 0.0 (vehicle frame)
  
  decayTime @8 :Float32;    # 2.0 seconds
  
  layers @9 :List(OccupancyGridLayer);  # [occupancy, cost]
  sourceFlags @10 :UInt32;  # Contributing sources bitmask
}

struct OccupancyGridLayer {
  name @0 :Text;            # "occupancy" or "cost"
  encoding @1 :OccupancyGridEncoding;
  data @2 :Data;            # Serialized grid (row-major)
  scale @3 :Float32;        # Value scale (1.0/255.0 for occupancy)
  offset @4 :Float32;       # Value offset (0.0)
}

enum OccupancyGridEncoding {
  probability @0;           # Occupancy layer
  cost @1;                   # Cost layer
}
```

### GridMap API
```python
class GridMap:
  def __init__(config: GridConfig)
  def start_frame()                      # Reset cost to base
  def decay(dt: float)                   # Exponential occupancy decay
  def mark_box(forward_m, lateral_m, length_m, width_m, prob, cost)
  def raise_path_cost(points, max_cost, decay)
  def apply_ground_boundaries(left, right, distances)
  def to_message(timestamp_ns, frame_id, source_flags) → OccupancyGrid
```

### Ground Projector (ground.py)
```python
class GroundProjector:
  def apply(grid: GridMap, ground: StereoGround):
    # 1. Extract left/right road boundaries from stereoGround
    # 2. For each distance sample: mark inside drivable as 0.2 occupancy
    # 3. Mark sides (shoulders) as offroad_cost (200.0)
    # 4. Optionally apply confidence map (0-255) as drivable probability
```

### Integration Points
- **stereod** → Publishes stereoObjects, stereoGround, rearLeftObjects, rearRightObjects
- **trackd** → Publishes trackedObjects (fused multi-camera)
- **predictd** → Publishes predictedObjects (trajectory predictions)
- **pathd** → Consumes occupancyGrid for path planning
- **controlsd** → Receives grid for obstacle avoidance

---

## 3. VOXEL TRACKING - Current Implementation

### Location & Purpose
**File:** `/home/vcar/EnhancedOpenpilot/selfdrive/stereod/voxel.py`

**Purpose:** Cluster unknown depth points into obstacle bounding boxes when YOLO detections are unavailable or insufficient. Used ONLY in stereod as fallback detection.

### What Voxel Tracking Does
1. **Voxelizes** 3D XYZ point cloud into coarse grid cells (0.4×0.4×0.4 m by default)
2. **Clusters** connected voxels using flood-fill (4D connected components)
3. **Filters** by:
   - Minimum points per cluster (80 points default)
   - Distance range (0.5m - 30m)
   - Height range (ground to ~2m above ground)
   - Lateral bounds (±12m from center)
4. **Outputs** VoxelBoundingBox objects with:
   - Centroid (3D center in camera frame)
   - Extent (axis-aligned dimensions)
   - Pixel bounds (for visualization)
   - Point count

### Data Structures
```python
@dataclass
class VoxelBoundingBox:
  centroid: np.ndarray       # (x, y, z) in camera frame (meters)
  extent: np.ndarray         # (dx, dy, dz) extent along each axis (meters)
  pixel_bounds: Tuple[int, int, int, int]  # (x_min, y_min, x_max, y_max) pixels
  num_points: int            # Total points in this cluster
```

### Algorithm
```python
def voxel_obstacles(
    xyz_map: np.ndarray,       # H×W×3 point cloud
    voxel_size=(0.4, 0.4, 0.4),
    max_distance=30.0,
    min_points=80,
    ground_y_max=2.0,          # Height filter (above ground)
    sky_y_min=-0.2,            # Height filter (below ground, catches potholes)
    lateral_limit=12.0,
):
    # 1. Flatten point cloud
    points_flat = xyz_map.reshape(-1, 3)
    
    # 2. Filter valid points
    valid_mask = (
        np.isfinite(points_flat).all(axis=1) &
        (points_flat[:, 2] > 0.5) &              # In front of camera
        (points_flat[:, 2] <= max_distance) &
        (np.abs(points_flat[:, 0]) <= lateral_limit) &
        (points_flat[:, 1] <= ground_y_max) &    # Below 2m
        (points_flat[:, 1] >= sky_y_min)         # Above -0.2m (catches potholes)
    )
    
    # 3. Skip if insufficient points
    if not valid_mask.any() or points.shape[0] < min_points:
        return []
    
    # 4. Voxelize: convert (x,y,z) → voxel grid indices
    voxel_coords = np.floor(points / voxel_size).astype(np.int32)
    occupied = defaultdict(list)  # voxel → list of point indices
    
    # 5. Flood-fill clustering (connected components)
    visited = set()
    clusters = []
    for voxel_key in occupied.keys():
        if voxel_key in visited:
            continue
        
        # BFS through neighboring voxels
        queue = deque([voxel_key])
        visited.add(voxel_key)
        cluster_indices = []
        
        while queue:
            vk = queue.popleft()
            cluster_indices.extend(occupied[vk])
            
            # Check 6 neighbors (±x, ±y, ±z)
            for (dx, dy, dz) in [(±1,0,0), (0,±1,0), (0,0,±1)]:
                neighbor = (vk[0]+dx, vk[1]+dy, vk[2]+dz)
                if neighbor in occupied and neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(neighbor)
        
        # 6. Compute bounding box statistics
        if len(cluster_indices) >= min_points:
            cluster_points = points[cluster_indices]
            centroid = np.mean(cluster_points, axis=0)
            extent = np.max(cluster_points, axis=0) - np.min(cluster_points, axis=0)
            pixel_bounds = (x_min, y_min, x_max, y_max)  # From pixel coordinates
            
            clusters.append(VoxelBoundingBox(
                centroid=centroid,
                extent=extent,
                pixel_bounds=pixel_bounds,
                num_points=len(cluster_indices)
            ))
    
    # 7. Sort by depth (forward distance)
    clusters.sort(key=lambda c: c.centroid[2])
    return clusters
```

### Usage in stereod
```python
# In stereod._unknown_obstacles_from_depth():

clusters = voxel_obstacles(
    xyz_map,
    voxel_size=UNKNOWN_VOXEL,              # (0.4, 0.4, 0.4) m
    max_distance=UNKNOWN_MAX_DISTANCE,     # 30.0 m
    min_points=UNKNOWN_MIN_POINTS,         # 80 points
    ground_y_max=UNKNOWN_GROUND_Y_MAX,     # 2.0 m (detect up to 2m overhead)
    sky_y_min=UNKNOWN_SKY_Y_MIN,           # -0.2 m (catches potholes)
    lateral_limit=UNKNOWN_LATERAL_LIMIT,   # 12.0 m
)

# Convert voxel clusters to CameraObject
for cluster in clusters:
    # 1. Extract 3D position from centroid
    depth = cluster.centroid[2]
    lateral = -cluster.centroid[0]  # Camera X → road Y
    
    # 2. Check IOU against existing YOLO detections (suppress duplicates)
    if iou_with_yolo > UNKNOWN_IOU_SUPPRESS:
        continue
    
    # 3. Classify by geometry
    height, width, length = cluster.extent
    y_pos = cluster.centroid[1]  # Height above ground
    
    if y_pos > 1.5 and width > 2.0:
        obj.obstacleType = tollGate         # Overhead obstacle (gridd)
    elif width > 2.0 and 0.3 < length < 1.5:
        obj.obstacleType = speedBump        # Speed bump (groundd)
    elif height > 0.4:
        obj.obstacleType = debris           # Debris (groundd)
    else:
        obj.obstacleType = unknown          # Unknown (gridd)
    
    # 4. Publish as CameraObject
    objects.append(obj)
```

### Environment Variables (stereod)
```bash
# Voxel clustering parameters
STEREO_UNKNOWN_VOXEL="0.4,0.4,0.4"       # Voxel size (x,y,z) in meters
STEREO_UNKNOWN_MAX_DISTANCE="30.0"       # Max clustering distance (m)
STEREO_UNKNOWN_MIN_POINTS="80"           # Min points per cluster
STEREO_UNKNOWN_GROUND_Y="2.0"            # Max height to detect (m)
STEREO_UNKNOWN_SKY_Y="-0.2"              # Min height (catches potholes)
STEREO_UNKNOWN_LATERAL_LIMIT="12.0"      # Lateral bounds (±m)
STEREO_UNKNOWN_IOU="0.2"                 # IOU threshold for YOLO suppression
STEREO_UNKNOWN_PROB="0.45"               # Default voxel cluster probability
```

### Why NOT a Separate Daemon (voxeld)
1. **Raw data dependency**: Voxel clustering operates on raw XYZ point clouds from stereo matching - requires the same rectified image pair as stereod
2. **No temporal state**: Voxel clustering is purely spatial - each frame is independent, no multi-frame tracking
3. **Latency**: Moving voxel processing to a separate daemon would:
   - Require VisionIPC streaming of entire depth maps (high bandwidth)
   - Add inter-process communication overhead
   - Introduce frame-to-frame synchronization complexity
4. **Simple fallback**: Current implementation is clean - only used when YOLO has gaps
5. **NPU consideration**: Voxel clustering is CPU-based (flood-fill) - no NPU benefit from separation

---

## 4. STEREOD - Depth & Detection Daemon

### Purpose
Captures stereo camera pair, computes depth maps, runs YOLO inference, clusters unknown obstacles via voxel method, and publishes stereoObjects + depth streams.

### Key Files
```
/home/vcar/EnhancedOpenpilot/selfdrive/stereod/
├── stereod.py              # Main daemon (process loop)
├── voxel.py                # Voxel clustering (used by stereod only)
├── README.md
├── DESIGN.md               # Architecture & NPU budget
├── IMPLEMENTATION_STATUS.md
├── OVERLAPPING_OBJECTS.md
└── STARD_INTEGRATION.md

Note: traffic_light_classifier.py moved to groundd/ (static objects belong there)
```

### Architecture
```
Left Camera (VisionIPC)
├─ Rectify
├─ Downscale (2×) for stereo matching
└─→ Stereo Matching (OpenCV SGBM)
    ├─→ Disparity Map
    └─→ XYZ Reprojection → Depth Map (H×W float32 meters)
    
Right Camera (VisionIPC)
├─ Rectify
└─→ (Used only for stereo matching)

Left Rectified (Full Resolution)
├─→ YOLOv8n-seg RKNN
│   ├─→ Bounding boxes
│   ├─→ Segmentation masks
│   └─→ Class labels (car, truck, pothole, trafficLight, etc.)
│
├─→ [Optional] PP-LiteSeg RKNN
│   ├─→ Semantic segmentation
│   └─→ Class: road, lane, background
│
├─→ Depth Map (from stereo)
└─→ 3D Projection
    ├─→ YOLO detections → 3D via mask pixels
    └─→ Voxel clustering on unknown regions

        ↓

Temporal Tracking (SORT)
├─ Vehicle tracker
├─ Hazard tracker
└─ Stable trackIds

        ↓

Output:
├─ stereoObjects message (trackId, 3D pos, velocity, prob, obstacleType)
│   └─ Traffic lights marked as trafficLight type (groundd classifies state)
├─ stereoGround message (road boundaries, seg mask)
└─ VisionIPC depth stream (for groundd, others)

Note: Traffic light state classification moved to groundd (separation of concerns)
```

### Published Messages
1. **stereoObjects**: Camera detections with 3D positions, velocities, trackIds
2. **stereoGround**: Road boundaries (left/right edges), segmentation mask, confidence
3. **VisionIPC depth stream**: Raw XYZ point cloud for downstream processors

### Integration
- **trackd** consumes stereoObjects for multi-camera fusion
- **groundd** consumes stereoObjects (filters for static types) + stereoGround
- **gridd** consumes stereoObjects (filters for dynamic types)
- **modeld** can consume depth map for enhanced predictions

---

## 5. TRACKD - Multi-Object Tracking & Fusion

### Purpose
Fuses multiple camera sources (stereo, rear-left, rear-right) into globally consistent tracked objects with stable trackIds across frames.

### Key Files
```
/home/vcar/EnhancedOpenpilot/selfdrive/trackd/
├── trackd.py               # Main daemon
├── README.md
├── TRACKD_OVERLAP_OCCLUSION.md
└── tests/
```

### Responsibilities
- Subscribe to stereoObjects, rearLeftObjects, rearRightObjects
- Associate detections across cameras using 2D spatial proximity
- Maintain persistent trackIds across frames
- Estimate velocity for moving objects
- Publish trackedObjects

### Message Flow
```
stereoObjects
rearLeftObjects    ──→ TrackD (fusion + tracking)  ──→ trackedObjects
rearRightObjects
    
    ↓
    
gridd: consumes trackedObjects for occupancy grid
predictd: uses trackedObjects for trajectory prediction
controlsd: receives trackedObjects for decision making
```

---

## 6. CONTROLSD - Main Control Loop

### Purpose
Main 100 Hz control loop that processes sensor inputs and makes steering/acceleration decisions.

### Integration Points
```
Inputs:
├─ groundObjects (static ground hazards)
├─ trackedObjects (dynamic vehicles/pedestrians)
├─ occupancyGrid (path planning)
├─ predictedObjects (future positions)
├─ carState, deviceState
└─ liveCalibration

Processing:
├─ Path planning (considering grid + objects)
├─ Speed planning (considering hazards)
├─ Steering control
└─ Acceleration/braking control

Outputs:
└─ CAN messages to vehicle (steering, pedals, gear)
```

---

## 7. MESSAGE SCHEMAS - Complete Reference

### Key Message Types
| Message | Producer | Consumers | Purpose |
|---------|----------|-----------|---------|
| **stereoObjects** | stereod | groundd, gridd, trackd | Camera detections with 3D positions |
| **stereoGround** | stereod | groundd, gridd | Road boundaries + segmentation mask |
| **groundObjects** | groundd | gridd, trackd, controlsd | Static ground hazards |
| **occupancyGrid** | gridd | pathd, controlsd | 2D grid for path planning |
| **trackedObjects** | trackd | gridd, predictd, controlsd | Fused multi-camera objects with trackIds |
| **predictedObjects** | predictd | gridd, controlsd | Trajectory predictions |

### CameraObject (stereoObjects)
```capnp
struct CameraObject {
  trackId @0 :UInt64;
  dRel @1 :Float32;         # Forward distance (m)
  yRel @2 :Float32;         # Lateral position (m)
  vRel @3 :Float32;         # Relative velocity (m/s)
  prob @1 :Float32;         # Detection confidence
  x @5 :List(Float32);      # Pixel X bounds [x_min, x_max]
  y @6 :List(Float32);      # Pixel Y bounds [y_min, y_max]
  xStd @7 :Float32;         # Position uncertainty
  yStd @8 :Float32;
  vStd @9 :Float32;         # Velocity uncertainty
  obstacleType @10 :ObstacleType;  # vehicle, pothole, bump, etc.
  depthSource @11 :DepthSource;    # bboxCenter, mask, stereo_voxel, etc.
}

enum ObstacleType {
  unknown @0;
  vehicle @1;
  pothole @2;
  bump @3;
  debris @4;
  speedBump @5;
  cone @6;
  trafficLight @7;
  tollGate @8;        # Overhead obstacles
  person @9;
  motorcycle @10;
  animal @11;
  crack @12;
}

enum DepthSource {
  bboxCenter @0;      # Center of bounding box
  mask @1;            # Median of mask pixels
  stereo_voxel @2;    # Voxel cluster centroid
}
```

---

## 8. DAEMON LAUNCH ARCHITECTURE

### Process Hierarchy
```
system/manager/process_config.py defines:
├─ stereod (priority: 51, cores: big)     ← Low-level sensing
├─ groundd (priority: 50, cores: big)     ← Static ground analysis (depends on stereod)
├─ gridd   (priority: 50, cores: any)     ← Dynamic grid fusion (depends on stereod, trackd)
├─ trackd  (priority: 50, cores: any)     ← Multi-camera fusion (depends on stereod)
├─ predictd (priority: 49, cores: any)    ← Trajectory prediction (depends on trackd)
├─ pathd   (priority: 48, cores: big)     ← Path planning (depends on gridd, groundd)
└─ controlsd (priority: 40, cores: big)   ← Main control loop (100 Hz, depends on all above)
```

### Launch Order
1. **stereod** starts first (provides raw camera data)
2. **groundd, trackd, gridd** start in parallel (depend on stereod)
3. **predictd** starts after trackd
4. **pathd** starts after gridd/groundd
5. **controlsd** starts last (depends on all of above)

---

## 9. WHY voxeld SHOULD NOT Be a Separate Daemon

### Current Design (voxel in stereod): CORRECT
- Voxel clustering operates on XYZ point clouds from stereo matching
- No temporal state required (purely spatial clustering)
- Simple fallback when YOLO has gaps
- Shared computation pipeline with depth map generation
- Low latency (no inter-daemon communication)

### Why NOT separate as voxeld:
| Aspect | Separate voxeld | Embedded in stereod |
|--------|-----------------|-------------------|
| Data dependency | Requires full depth map streaming | Direct access to XYZ |
| Latency | IPC overhead (2-3ms) | Immediate |
| Synchronization | Frame-depth sync required | Guaranteed in same frame |
| State management | Maintains multi-frame buffers | Stateless |
| Code complexity | Extra message passing | Simple call |
| NPU utilization | No benefit (CPU algorithm) | Co-located |

### When voxeld WOULD Make Sense
```
IF you wanted:
├─ Multi-frame voxel tracking (temporal consistency)
├─ Fusion with other depth sources (LiDAR, radar)
├─ Independent scaling (process voxels at different rate)
├─ Machine learning on voxel sequences
└─ Separate model for voxel-based objects
    
THEN: Create voxeld daemon with:
├─ Subscribe to stereo depth map via VisionIPC
├─ Temporal buffer of voxel clusters (5-10 frames)
├─ SORT tracking on voxel clusters
├─ Publish voxelTrackedObjects
```

---

## 10. INTEGRATION PATTERN - Common Daemon Structure

### Pattern (used by groundd, gridd, stereod, trackd)
```python
class XxxDaemon:
    def __init__(self):
        # 1. Check parameters - exit early if disabled
        self.params = Params()
        if not self.params.get_bool(f"EP{Name}Enabled"):
            raise SystemExit(0)
        
        # 2. Initialize subsystems
        self.controller = Controller()
        self.rk = Ratekeeper(20.0)  # 20 Hz
        
        # 3. Setup messaging
        self.pm = messaging.PubMaster(["outgoingMessage"])
        self.sm = messaging.SubMaster([
            "inputMessage1",
            "inputMessage2",
            "carState",
            "deviceState",
        ])
        
        # 4. Check availability
        self.params.put_bool(f"EP{Name}Available", True)
    
    def run(self):
        while True:
            self.rk.keep_time()
            self.sm.update(0)
            
            # Process one frame
            result = self.process()
            
            # Publish results
            self.pm.send("outgoingMessage", result)

def main():
    config_realtime_process(BIG_CORES, 50)
    daemon = XxxDaemon()
    daemon.run()
```

### Standard Parameters Pattern
```python
EP_GROUND_ENABLED = "EPGroundEnabled"       # Enable/disable
EP_GROUND_AVAILABLE = "EPGroundAvailable"   # Availability status
EP_GROUND_PATH = "EPGroundModelPath"        # Model configuration
```

---

## 11. KEY FINDINGS - Summary

### Architecture Decisions
1. **Clear separation of concerns**:
   - **stereod**: Low-level depth + object detection
   - **groundd**: Static ground object analysis
   - **gridd**: Dynamic object grid fusion
   - **trackd**: Multi-camera fusion + stable tracking

2. **Voxel clustering is NOT temporal tracking**:
   - Current voxel.py is purely spatial clustering
   - Used as fallback in stereod when YOLO has gaps
   - No multi-frame state or tracking
   - Should NOT be separated into a daemon

3. **Daemon separation rationale**:
   - **groundd separate from stereod** because:
     - Consumes filtered stereoObjects (already detection-level)
     - Analyzes static properties independently
     - Can process at different rates if needed
     - Has own RKNN model dependencies
   
   - **gridd separate from stereod** because:
     - Fuses multiple sensor modalities (camera, tracking, prediction)
     - Creates 2D spatial map (different data structure)
     - Can operate independently of detection models
   
   - **trackd separate from stereod** because:
     - Multi-frame temporal fusion
     - Camera-agnostic (fuses multiple sources)
     - Different quality metrics (tracking stability vs detection accuracy)

4. **Message-driven architecture**:
   - All daemons communicate via Cap'n Proto messages
   - Enables loose coupling and independent scaling
   - Each daemon can be restarted independently
   - Clear contract via schema definitions

### Evidence for Current Design
- **CLAUDE.md** states: "Stereod enhancement: YOLOv8n-seg + PP-LiteSeg"
- **stereod/DESIGN.md** confirms voxel clustering as fallback in stereod
- **groundd/DESIGN_CONCEPT.md** explains ground vs above-ground separation
- **gridd/object_filter.py** explicitly filters static from dynamic
- **trackd/README.md** describes multi-camera fusion
- Commit history shows: "feat(stereod): migrate to gridd/groundd split architecture"

---

## 12. FILE MANIFEST - Complete Path Reference

### groundd Subsystem
- `/home/vcar/EnhancedOpenpilot/selfdrive/groundd/groundd.py`
- `/home/vcar/EnhancedOpenpilot/selfdrive/groundd/controller.py`
- `/home/vcar/EnhancedOpenpilot/selfdrive/groundd/ground_geometry.py`
- `/home/vcar/EnhancedOpenpilot/selfdrive/groundd/DESIGN_CONCEPT.md`
- `/home/vcar/EnhancedOpenpilot/selfdrive/groundd/README.md`

### gridd Subsystem
- `/home/vcar/EnhancedOpenpilot/selfdrive/gridd/gridd.py`
- `/home/vcar/EnhancedOpenpilot/selfdrive/gridd/ground.py`
- `/home/vcar/EnhancedOpenpilot/selfdrive/gridd/object_filter.py`
- `/home/vcar/EnhancedOpenpilot/selfdrive/gridd/grid/grid_map.py`

### stereod Subsystem (contains voxel.py)
- `/home/vcar/EnhancedOpenpilot/selfdrive/stereod/stereod.py`
- `/home/vcar/EnhancedOpenpilot/selfdrive/stereod/voxel.py` ← Voxel clustering
- `/home/vcar/EnhancedOpenpilot/selfdrive/stereod/traffic_light_classifier.py`
- `/home/vcar/EnhancedOpenpilot/selfdrive/stereod/README.md`
- `/home/vcar/EnhancedOpenpilot/selfdrive/stereod/DESIGN.md`

### trackd Subsystem
- `/home/vcar/EnhancedOpenpilot/selfdrive/trackd/trackd.py`
- `/home/vcar/EnhancedOpenpilot/selfdrive/trackd/README.md`

### Cereal Schema
- `/home/vcar/EnhancedOpenpilot/cereal/log.capnp` ← Contains GroundObjects, OccupancyGrid, CameraObject, etc.

---

## Conclusion

The current architecture represents a **well-designed, modular system** with clear separation of concerns:

1. **stereod** handles low-level sensing (depth computation, YOLO inference, voxel fallback)
2. **groundd** analyzes static ground hazards
3. **gridd** maintains dynamic object occupancy grid
4. **trackd** fuses multi-camera objects with temporal consistency
5. **Voxel clustering** should remain embedded in stereod (not separated as voxeld)

The message-driven architecture enables independent development, testing, and scaling of each subsystem while maintaining loose coupling through Cap'n Proto schemas.

