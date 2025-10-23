# Blind-Spot Camera Switching

The on-road Qt UI now replaces the main camera feed with the left or right USB blind-spot stream whenever the corresponding turn signal is active.

## Behaviour
- Default view renders the road camera (`VISION_STREAM_ROAD`) with trajectory overlays.
- Left turn signal only → `AnnotatedCameraWidget` switches to `VISION_STREAM_REAR_LEFT`.
- Right turn signal only → switches to `VISION_STREAM_REAR_RIGHT`.
- Both off or both on → returns to the road feed.
- HUD, driver-monitor, and model overlays are hidden while the rear feeds are displayed.

## Integration
- Capture daemons (`selfdrive/controls/leftd.py`, `rightd.py`) continue to publish to the rear streams.
- Stream switching happens inside `OnroadWindow::updateState` (`selfdrive/ui/qt/onroad/onroad_home.cc`).
- The Qt camera widget (`selfdrive/ui/qt/onroad/annotated_camera.cc`) suppresses trajectory/HUD drawing when a rear stream is active.

## Testing
1. Confirm USB cameras enumerate (`ls /dev/video*`).
2. Run the on-road UI; toggle indicators and ensure the feed swaps full-screen and returns to the road view afterwards.
3. Monitor `journalctl -u comma -f` for any blind-spot daemon warnings.
