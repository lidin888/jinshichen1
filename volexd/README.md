# volexd

Lightweight depth-based obstacle detection utilities.  The module implements a simple voxel
occupancy grid on top of a stereo depth map so we can flag "unknown" obstacles that do not
belong to any known YOLO class.

## Pipeline

1. **Depth map to point cloud** – Convert each depth pixel to `(x, y, z)` in camera space
   using the provided camera intrinsics.
2. **Voxelization** – Bin the points into a coarse grid (`vx, vy, vz`) to reduce noise and
   make the next step cheap on embedded hardware (RK3588).
3. **Connected component clustering** – Flood fill neighbouring occupied voxels to obtain
   obstacle blobs.  The cluster centroid/extent becomes an "unknown obstacle" candidate.

The implementation is intentionally NumPy-only so it runs without extra dependencies.
You can replace the clustering stage with a faster C++ implementation (e.g., Autoware's
`euclidean_cluster`) once you move the pipeline into production.

## Usage

```python
import numpy as np
from volexd.voxel_cluster import voxel_obstacles

# depth_map: HxW float32 meters
# intrinsics: (fx, fy, cx, cy)
unknown_obstacles = voxel_obstacles(depth_map, intrinsics,
                                    voxel_size=(0.2, 0.2, 0.2),
                                    max_distance=30.0,
                                    min_points=50)

for bbox in unknown_obstacles:
    print(bbox.centroid, bbox.extent)
```

See `voxel_cluster.py` for a runnable demo (`python voxel_cluster.py --demo`).

## Next steps

* Replace the NumPy flood fill with a hardware-backed implementation (RGA + MPP + C++ clustering).
* Fuse the resulting bounding boxes with YOLO detections to keep class labels when available.
* Feed the boxes into the planner so “unknown” obstacles trigger appropriate slow-down or stop.
