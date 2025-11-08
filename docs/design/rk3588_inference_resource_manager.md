# RK3588 Inference Resource Manager

> **TL;DR** – Stop letting every daemon talk to the RK3588 accelerators on its own. Instead, introduce a centralized inference manager that owns the NPU (RKNN + AXCL) and RGA pools, schedules work, and exposes a single API to callers such as `stereod`, `leftd/rightd`, and future perception daemons. The code snippets below show how the manager and clients interact.

## Why This Matters

| Symptom | Evidence |
|---------|----------|
| **Uncoordinated NPU use** | `stereod`, `leftd`, `rightd`, `camerad` all instantiate `YoloRKNNDetector` (or AXCL sessions) directly. Each process guesses which NPU cores to use and when to schedule inference. |
| **Duplicated RGA plumbing** | Every daemon owns its own `get_rga_pool()` handle, even though `openpilot/common/rga_pool.py` already centralizes DMA-BUF + resize logic patterned after the LubanCat samples in `~/lubancat`. |
| **Scaling pressure** | We already run YOLO + segmentation on stereod and YOLO + depth on each side camera. Upcoming traffic lights, EOP plate LPR, and nav perception add even more RKNN/AXCL models. Without coordination, frame latency becomes unpredictable. |

## Current State (Baseline)

1. **Process-per-daemon ownership**  
   Each daemon loads its own RKNN/AXCL model (`selfdrive/modeld/models/*.rknn`, `~/AXCL/*.axmodel`), initializes runtime, and keeps the handle private.
2. **Implicit scheduling**  
   Inference happens inline in each event loop; there is no admission control. When stereod and leftd fire simultaneously, RKNNLite time-slices without visibility.
3. **RGA usage**  
   `rga_pool` provides shared helpers, but nothing enforces that only one component programs RGA at a time. DMA buffer pressure isn’t tracked.

This matches the LubanCat quick-start style (single script owns both cameras and RKNN). It works for one pipeline, but not for **six** concurrent pipelines on the comma 3/3X.

## Design Goals

1. **Single point of ownership** for RKNN/AXCL runtimes and RGA pools.
2. **Deterministic scheduling** so high-priority models (front YOLO) can pre-empt less critical tasks (debug classifiers).
3. **Pluggable backends** (RKNN, AXCL, CPU) behind a consistent API.
4. **Shared preprocessing** (ROI batching, NV12→RGB) with DMA-BUF reuse.
5. **Telemetry + admission control** to prevent overload and expose `npuLoad` metrics to controls/UI.

## High-Level Architecture

```
┌──────────────────────────────────────────────────────────┐
│                    Inference Manager (new)               │
│                                                          │
│  • Model Registry (YOLO, Seg, TL, Plates, Depth...)      │
│  • Scheduler (priority queues + NPU core pinning)        │
│  • RGA Service (ROI batching, DMA-BUF import/export)     │
│  • Backend Adapters: RKNNLite, AXCL, CPU fallback        │
│  • Telemetry + watchdog                                  │
└───────▲───────────────────────────────▲──────────────────┘
        │                               │
Request │                               │ Result
        │                               │
 ┌──────┴──────┐   ┌──────────┐   ┌──────────┐
 │ stereod     │   │ leftd    │   │ rightd   │  ... (future daemons)
 └─────────────┘   └──────────┘   └──────────┘
```

### Responsibilities

| Component | Responsibilities |
|-----------|------------------|
| **Model Registry** | YAML/JSON manifest describing each model (`model_id`, path, input size, backend, NPU core mask, priority, batching hints). |
| **Scheduler** | Pulls requests from per-model queues, batches ROIs where possible, routes to adapters, enforces latency SLAs. |
| **RGA Service** | Owns `get_rga_pool()` and DMA buffers; provides `resize(frame_handle, bbox, target_shape)` for both single frames and ROI batches. |
| **Backend Adapters** | Thin wrappers around RKNNLite (`YoloRKNNDetector`), AXCL sessions, or CPU reference implementations. |
| **Telemetry** | Emits `inferenceStats` messages (queue depth, per-model fps, NPU utilization) for UI/logging. |

## Deep-Dive Coding Examples

### 1. Manager Skeleton (asyncio + shared memory)

```python
# selfdrive/perception/inference_manager.py
import asyncio
from collections import defaultdict
from dataclasses import dataclass

# RGA is now exposed via common.hwaccel.rga.backend.RGABackend
from selfdrive.modeld.vision.yolo_rknn import YoloRKNNDetector

@dataclass
class ModelSpec:
  model_id: str
  priority: int
  input_shape: tuple[int, int]
  cores: str
  adapter: str  # "rknn", "axcl", "cpu"
  path: str

class InferenceManager:
  def __init__(self, specs: list[ModelSpec]):
    self.specs = {spec.model_id: spec for spec in specs}
    self.queues: dict[str, asyncio.PriorityQueue] = {
      spec.model_id: asyncio.PriorityQueue() for spec in specs
    }
    self.adapters = self._init_adapters()

  def _init_adapters(self):
    adapters = {}
    for spec in self.specs.values():
      if spec.adapter == "rknn":
        adapters[spec.model_id] = YoloRKNNDetector(
          spec.path,
          input_size=spec.input_shape,
          use_npu_cores=spec.cores,
        )
      elif spec.adapter == "axcl":
        adapters[spec.model_id] = self._init_axcl(spec)
      else:
        adapters[spec.model_id] = self._init_cpu(spec)
    return adapters

  async def submit(self, model_id: str, frame: bytes, metadata: dict) -> asyncio.Future:
    fut: asyncio.Future = asyncio.get_event_loop().create_future()
    spec = self.specs[model_id]
    await self.queues[model_id].put((spec.priority, frame, metadata, fut))
    return fut

  async def _worker(self, model_id: str):
    spec = self.specs[model_id]
    adapter = self.adapters[model_id]
    while True:
      _, frame, metadata, fut = await self.queues[model_id].get()
      roi = rga_resize_for_yolo(frame)  # shared RGA call
      result = adapter.infer(roi)
      fut.set_result(result)

  def run(self):
    loop = asyncio.get_event_loop()
    for model_id in self.specs:
      loop.create_task(self._worker(model_id))
    loop.run_forever()
```

**Notes**
- The `submit()` API returns a future so clients can await asynchronously.
- `rga_resize_for_yolo` is used centrally; future work can swap in ROI batching logic without changing clients.
- AXCL adapters can reuse `axengine.InferenceSession` from `~/AXCL`.

### 2. Client Usage from `stereod`

```python
# Inside StereoD.run()
if self.detector is None:
  # Request inference from manager instead of local YoloRKNNDetector
  request_meta = {
    "source": "stereod",
    "frame_id": self.left_frame,
  }
  future = self._inference_client.submit("stereo_yolo", left_bgr_rect, request_meta)
  yolo_detections = await future  # asynchronously get results
else:
  # Legacy local inference path (optional fallback)
  yolo_detections = self.detector.infer(left_bgr_rect)
```

### 3. AXCL Adapter (outline)

```python
from axengine import InferenceSession

class AXModelAdapter:
  def __init__(self, model_path: str, device_id: int = 0):
    self.session = InferenceSession(
      model_path,
      providers=["AXCLRTExecutionProvider"],
      provider_options=[{"device_id": device_id}],
    )

  def infer(self, tensor: np.ndarray) -> np.ndarray:
    return self.session.run(None, {"input": tensor})[0]
```

The manager would instantiate `AXModelAdapter` based on the registry entry, keeping parity with the manual setup currently in `leftd/rightd`.

## RGA & DMA-BUF Considerations

- `openpilot/common/rga_pool.py` already wraps the LubanCat-style DMA-BUF interactions. The manager should be the only component calling `get_rga_pool()`, exposing helpers such as `resize_frame(...)` and a new `resize_batch(rois)` to clients via RPC.
- Clients provide NV12 handles (from `VisionIPC`) so the manager can import them directly, mirroring the LubanCat zero-copy samples.
- With a single owner, we can implement memory pressure detection once (reusing `_cleanup_rga_resources()` from `stereod`) and signal clients when RGA queues are full.

## Model Registry Example

```yaml
# selfdrive/modeld/models/inference_registry.yaml
models:
  - id: stereo_yolo
    path: selfdrive/modeld/models/driving_vision.rknn
    adapter: rknn
    input_shape: [640, 640]
    cores: "0,1"
    priority: 1
  - id: stereo_seg
    path: selfdrive/stereod/models/pp_liteseg_rk3588.rknn
    adapter: rknn
    input_shape: [512, 512]
    cores: "2"
    priority: 2
  - id: traffic_light
    path: selfdrive/modeld/models/traffic_light_classifier_mobilenetv2.rknn
    adapter: rknn
    input_shape: [160, 160]
    cores: "2"
    priority: 3
  - id: rear_depth
    path: ~/AXCL/depth_anything_v2_vits_ax650.axmodel
    adapter: axcl
    input_shape: [518, 518]
    priority: 2
```

This manifest decouples daemon code from model paths. Hot-swapping a model only requires registry edits and a manager restart.

## Telemetry & Admission Control

- Manager publishes `inferenceStats` via `messaging.PubMaster`, e.g.:
  ```json
  {
    "model": "stereo_yolo",
    "queueDepth": 2,
    "latencyMs": 18.4,
    "fps": 19.6,
    "npuUtil": 0.73
}
```
- Consumers can subscribe to throttle upstream workloads (e.g., temporarily drop stereo TL classification if queue depth > 4).
- Admission policy: each request specifies `criticality` (`high`, `medium`, `low`). When NPU is saturated, `low` requests may be rejected or forced onto CPU fallback.

## Baseline vs AXCL Separation

- **Baseline (RK3588) models**: Everything required for a stock comma 3/3X must remain runnable on the SoC’s NPU. Today that covers `stereod`, `camerad`, and any other front-facing perception tasks. Their registry entries should always specify `backend: rknn`, and the manager must treat them as critical/high priority.
- **AXCL-only models**: Luxury daemons such as `leftd`/`rightd` run exclusively on the AX-M1 PCIe accelerator. They load `.axmodel` files via the AXCL adapter; no RKNN fallback is planned unless explicitly added as a degraded mode. Their registry entries should declare `backend: axcl` so the scheduler never tries to run them on the SoC NPU.
- **Deployment implication**: The inference manager still provides a unified API, but model definitions encode which hardware applies. Stereod will continue to invoke the manager in-process on the host, while side cameras will either talk to the manager running on the AXCL host context or keep their existing inline AXCL calls until the adapter is finished.
- **Optional AXCL complements**: Future pothole / off-road models (wide camera, road camera) may run on AXCL alongside the baseline RK3588 pipeline. Those models should be registered as `backend: axcl` add-ons; stereod/camerad keep their RKNN baselines while optionally requesting additional AXCL inference when the hardware is present.

## Migration Plan

1. **Prototype manager** with stereo YOLO + PP-LiteSeg only (keeps highest payoff). Provide a build flag to flip between local and remote inference.
2. **Adopt by side cameras**: leftd/rightd send YOLO + depth requests via the manager while retaining AXCL direct-mode fallback if the service crashes.
3. **Port smaller classifiers** (traffic lights, plates) to the manager. Remove duplicate RKNN init blocks from daemons.
4. **Integrate AXCL models** by adding the adapter shown above; ensure manager can pin AX cores separately from RKNN.
5. **Enable admission control** once all high-traffic models use the manager.

## References

- `openpilot/common/hwaccel/rga/backend.py` – shared RGA helper replacing the older `rga_interface`.
- `selfdrive/stereod/stereod.py` & `selfdrive/leftd/leftd.py` – examples of per-daemon RKNN/AXCL management.
- LubanCat RKNN demos (`~/lubancat`) – baseline for DMA-BUF handling that inspired the current pool implementation.
- AXCL workspace (`~/AXCL`) – reference for axengine session setup reused by the proposed AXCL adapter.
- `docs/design/hw_acceleration_overview.md` – directory map describing the unified hardware-acceleration helpers.

## Immediate Cleanup Checklist

1. **Remove legacy adapters**  
   - Delete `common/axcl_pool.py` and `common/axcl_interface.py` (done) and update all docs/examples to reference `common/inference`.

2. **Enforce registry usage**  
   - Keep every RKNN/AXCL path inside `selfdrive/modeld/models/inference_registry.yaml`.  
   - Add a simple CI hook (`python - <<'EOF'\nfrom openpilot.common.inference.registry import ModelRegistry\nModelRegistry()\nEOF`) so missing files fail fast.

3. **Client rollout order**  
   1. Modify `stereod` to call `InferenceClient` for `stereo_yolo` / `stereo_seg`.  
   2. Switch leftd/rightd YOLO + depth to registry-driven entries.  
   3. Migrate smaller classifiers (traffic lights, plates, LPR) after ROI batching is validated.

4. **Telemetry plumbing**  
   - Emit `inferenceStats` before onboarding additional daemons so we can monitor queue depth, per-model latency, and backend utilization.

5. **AXCL adapter completion**  
   - Implement `common/hwaccel/axmodel/adapter.AXModelAdapter.infer()` using the pyaxengine/AXCL runtime.  
   - Add `backend: axcl` entries to the registry once the adapter returns results, enabling AX-M1 saturation testing.

### Runtime Toggle (current status)

- `STEREO_USE_INFERENCE_CLIENT` (default `on`) enables the inference manager path inside `stereod`. If anything goes wrong the code falls back to the legacy `YoloRKNNDetector`, so we can flip the env var to `0` to force the old behavior during bring-up.

## Camera Pipeline Audit (2025‑11‑09)

- **camerad** – `selfdrive/camerad/camera.py:19-150` initializes an `RGABackend` and uses its `SessionHandle` for every BGR→NV12 conversion, so no code path touches `common.rga_interface` directly. The VisionIPC publisher only ever sees the normalized hardware output.
- **stereod** – `selfdrive/stereod/stereod.py:236-369` lazily acquires an `RGABackend` handle per Vision stream and routes YOLO/segmentation requests through the inference manager when `STEREO_USE_INFERENCE_CLIENT=1`, falling back to RKNN detectors only if the client is unavailable.
- **leftd/rightd** – both side-camera daemons now wrap their resizing via `RGABackend` (`selfdrive/leftd/leftd.py:213-447`, `selfdrive/rightd/rightd.py:307-375`), but they still instantiate `axengine.InferenceSession`/`DepthAnythingRKNN` inline (`leftd.py:319-378`, `rightd.py:223-275`). Next step is to replace those direct imports with `common.hwaccel.axmodel.AXModelBackend` (or the inference registry) so AXCL access lives exclusively under `common/hwaccel`.
