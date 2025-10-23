# selfdrive/tracking

Runtime processes responsible for object tracking and motion prediction.

- `trackd.py` — fuses camera/radar observations and maintains global
  track IDs, publishing `trackedObjects`.
- `predictd.py` — projects tracked obstacles into the future for planners
  and driver monitoring.

Both daemons are now grouped under `selfdrive.tracking` to reflect their
shared responsibility.  Update `system/manager/process_config.py`
whenever you add another tracking-stage process.
