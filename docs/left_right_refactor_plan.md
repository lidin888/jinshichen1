# Left/Right Camera Refactor Plan

## Goals
- rename all instances of `rearLeft`/`rearRight` to `left`/`right` throughout the codebase, including:
  - cereal message fields (`leftObjects`, `rightObjects`)
  - VisionIPC stream IDs (`VISION_STREAM_LEFT`, `VISION_STREAM_RIGHT`)
  - UI overlays, tracking/gridd source flags, config defaults, and documentation.
  - Live tracking components (`trackd`, `gridd`, `stereo/leftd/rightd`, `voiced` logs).
- keep driver monitoring (`webcamd`) separate as its own stream.

## Step-by-Step Plan
1. **Schema rename (complete):** `cereal/log.capnp` now defines `leftObjects`/`rightObjects` and the new `VisionStreamType` entries `VISION_STREAM_LEFT`/`VISION_STREAM_RIGHT`; `scons -u cereal` regenerates bindings without errors.
2. **VisionIPC updates:** Adjust `camerad`, `leftd`, `rightd`, and any other daemons that publish to `VISION_STREAM_*` so they create buffers and send on the new `left/right` streams. Update subscribers accordingly.
3. **Tracking fusion changes:** Patch `trackd`, `gridd`, and any other consumers to subscribe to the new topics and drop/rename the `rear*` constants to `left/right`.
4. **UI and docs:** Rename UI labels, docs, and env variables to drop “rear”. Update ambient overlays referencing `VISION_STREAM_LEFT`/`VISION_STREAM_RIGHT`.
5. **Replay/log tooling:** Update `sim`, `tools`, and any other scripts that expect `rearLeft`/`rearRight` data to use the new names or provide compatibility path. Note that all CAN bridging now runs through `socketd` instead of a raw `socketcan` stream—`socketd` handles the `can`/`sendcan` messages inside the bridge daemon.
6. **Verification:** Rebuild the system, run unit tests, and validate with replay logs to ensure no references remain using the old names.
7. **Side radar integration:** BSD side radars now use the documented 500 kbps word stream (DBC `opendbc/car/side_radar.dbc`). `SideRadarInterface` decodes the `0x200` config + data-word stream, `card` merges into `liveTracks`, and `trackd` consumes them as `radar_left`/`radar_right` sources alongside camera tracks.
8. **Voice confirmation intent:** `voice_ok` (wake-free “Pilot OK / OK Pilot”) is a generic confirmation intent; controlsd maps it to LCA via active blinkers. Keep in sync with future LCA/state-machine updates.

## Tracking
- Add this document as ongoing checklist; update at each step.
- Link the plan from `docs/monitoring_and_blindspot_changes.md` and `docs/HARDWARE_REQUIREMENTS.md` to keep the story connected.
