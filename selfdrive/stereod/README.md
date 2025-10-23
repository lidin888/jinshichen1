# `selfdrive/stereod`

Stereo camera daemon and helpers. The daemon pulls frames from the front stereo
pair, rectifies them, computes disparity/depth, runs YOLO detections, and now
clusters “unknown” obstacles directly off the depth map.

## Modules

* `daemon.py` – Main process launched by the manager. Handles camera capture,
  disparity, YOLO inference, and publishes `stereoCameraObjects` plus a depth
  stream.
* `voxel.py` – Lightweight NumPy voxel clustering that turns the depth map into
  coarse obstacle bounding boxes when YOLO has no class match.

## Remote control integration

The clustered obstacles feed into `trackd`/`stard` the same way known detections
do, so remote operators (via `remoteDriveStick`) get early warnings even on
unclassified objects.

See the docstring inside `daemon.py` for runtime configuration knobs and the
env vars that tune voxel clustering.
