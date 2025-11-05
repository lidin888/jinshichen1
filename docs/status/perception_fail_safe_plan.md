# Perception Fail-safe & Validation Plan

**Last update:** 2025-10-25  
**Audience:** Anyone working on stereod, leftd/rightd, webcamd, trackd, or the associated tooling.  
**Goal:** Keep the perception stack reliable, observable, and easy to validate end-to-end.

---

## 1. Snapshot – where we stand

| Component | What it does today | What is still risky | Where to look for details |
|-----------|-------------------|---------------------|---------------------------|
| `stereod` | Streams stereo frames, runs YOLO + PP-LiteSeg, publishes depth/ground | Replay & TrackD checklist still open | `selfdrive/stereod/IMPLEMENTATION_STATUS.md` |
| `leftd` / `rightd` | Monocular YOLO + DepthAnything with fail-safes and unit tests | Need full replay with TrackD | `selfdrive/leftd/README.md`, `selfdrive/rightd/rightd.py` |
| `webcamd` | Driver webcam/mic with reconnect logic | Missing automated tests & metrics | `selfdrive/webcamd/webcamd.py` |
| `trackd` | Fuses stereo + side detections, handles occlusion | Multi-source replay/tests outstanding | `selfdrive/trackd/TRACKD_OVERLAP_OCCLUSION.md` |
| Tooling | Process launch + log checks | Need stronger replay harness coverage | `docs/status/platform_status.md` |

---

## 2. Component roadmaps

Each table below lists exactly what still needs doing. Checked boxes are finished; unchecked items are the next tasks. Feel free to assign yourself by adding your initials in parentheses.

### 2.1 `camerad`

| Action | Status | Notes |
|--------|--------|-------|
| Automatic restart/backoff for CSI cameras | ✅ | Threads now self-heal after read errors |
| Health flags in `Params` (`RoadCameraReady`, `WideCameraReady`) | ✅ | Downstream consumers can monitor readiness |
| Restart regression test (`selfdrive/camerad/tests/test_restart.py`) | ✅ | Uses pure Python stubs |
| Replay log coverage for camerad | ☐ | Optional – only if we see regressions |

### 2.2 `stereod`

| Action | Status | Notes |
|--------|--------|-------|
| Guard camera generators & restart automatically | ✅ | Handles VisionIPC stalls / `StopIteration` |
| Expose health metrics for camera, YOLO, segmentation | ✅ | Written to `Params` + console logs |
| Regenerate Cap’n Proto schema (depthSource default, occluded flag) | ✅ | `capnpc --src-prefix=cereal ... -o c++:cereal/gen/cpp/` |
| Replay / integration test for depth + YOLO + ground | ☐ | **Next major task** – needs canned route + tooling |
| Document fail-safes in README | ✅ | See “Health Monitoring & Fail-safes” section |

### 2.3 `leftd` / `rightd`

| Action | Status | Notes |
|--------|--------|-------|
| Add reconnection/backoff around `VideoCapture.read()` | ✅ | Prevents tight-loop failures |
| Mark depth stale (`*_DEPTH_STALE_SEC`) to avoid reusing old maps | ✅ | Depth cleared when it ages out |
| Publish health flags (`RearLeft/RightCameraReady`, `*DepthReady`, `*YoloReady`) | ✅ | Upstream monitors can react to failure |
| Unit tests for mask vs bbox depth outputs | ✅ | `selfdrive/leftd/tests/test_detections.py`, `selfdrive/rightd/tests/test_detections.py` |
| Combined replay harness to verify fusion with TrackD | ☐ | **TODO:** use `tools/replay/run_perception_replay.py` (requires full openpilot deps) |

### 2.4 `webcamd`

| Action | Status | Notes |
|--------|--------|-------|
| Add automated tests (mock OpenCV + PyAudio) | ☐ | Needed to catch regressions |
| Export reconnect / audio metrics (Prometheus, logMessage) | ☐ | So ops dashboards can track health |
| Document operational playbook (expected Params, metrics) | ☐ | Helps support teams |

### 2.5 `trackd`

| Action | Status | Notes |
|--------|--------|-------|
| Finish schema regeneration after depthSource changes | ✅ | Capnp regeneration completed |
| Make tests independent of native libs | ✅ | `selfdrive/trackd/tests/test_trackd_occlusion.py` stubs everything |
| Extend tests to cover multi-source association + occlusion scenarios | ☐ | Use replay harness once available |

---

## 3. Cross-cutting tasks

These items affect multiple daemons and should be coordinated across the team.

| Task | Status | Owner/Notes |
|------|--------|-------------|
| Define a common perception health API (document Keys, watchers) | ☐ | Update docs + dashboards |
| Combined perception replay (stereod + left/right + trackd) | ☐ | `tools/replay/run_perception_replay.py` wrapper; still needs validated route |
| CI integration for new tests (once native wheels available) | ☐ | Re-run `pytest` suites when deps land |
| Keep status dashboards (`docs/status/platform_status.md`) in sync | ☐ | Update after each milestone |

---

## 4. Next immediate goals

1. **Build the perception replay harness** – run stereod, leftd/rightd, and trackd together on a canned drive, assert that tracked objects match expectations. This unblocks the remaining TrackD checklist items.
2. **Add webcamd regression tests** – mock the webcam/mic stack so we get coverage similar to the CSI daemons.
3. **Clean up documentation** – once replay and tests are in place, update READMEs and status dashboards so new contributors have a single source of truth.

Keep this file up to date after each PR so anyone joining the project can see what’s done, what’s in-progress, and where to help. EOF
