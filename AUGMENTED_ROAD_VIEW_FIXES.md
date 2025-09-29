# Augmented Road View Critical Fixes

## Changes Required in selfdrive/ui/onroad/augmented_road_view.py

### Fix #1: Import fixed overlay widget (Line 12)

**Replace**:
```python
from openpilot.selfdrive.ui.onroad.rear_camera_overlay import RearCameraOverlay
```

**With**:
```python
from openpilot.selfdrive.ui.onroad.rear_camera_overlay_fixed import RearCameraOverlay
```

---

### Fix #2: Update overlay rendering with error handling (Lines 102-126)

**Replace entire overlay rendering section** with:

```python
# Custom UI extension point - rear camera overlays with error handling
try:
    left_blinker = ui_state.sm['carState'].leftBlinker
    right_blinker = ui_state.sm['carState'].rightBlinker

    # Update visibility
    self.rear_camera_left.update_visibility(left_blinker)
    self.rear_camera_right.update_visibility(right_blinker)

    # CRITICAL FIX #10: Responsive overlay sizing
    # Calculate overlay size as percentage of screen (max 640x360)
    overlay_w = min(640, int(self._content_rect.width * 0.35))  # Max 35% width
    overlay_h = int(overlay_w * 9 / 16)  # Maintain 16:9 aspect
    margin_side = 20
    margin_top = 120

    # CRITICAL FIX #9: Error handling for overlay renders
    # Render left overlay
    if left_blinker:
        try:
            overlay_rect = rl.Rectangle(
                self._content_rect.x + margin_side,
                self._content_rect.y + margin_top,
                overlay_w, overlay_h
            )
            self.rear_camera_left.render(overlay_rect)
        except Exception as e:
            cloudlog.error(f"Rear left camera render error: {e}")
            self.rear_camera_left.visible = False

    # Render right overlay
    if right_blinker:
        try:
            overlay_rect = rl.Rectangle(
                self._content_rect.x + self._content_rect.width - overlay_w - margin_side,
                self._content_rect.y + margin_top,
                overlay_w, overlay_h
            )
            self.rear_camera_right.render(overlay_rect)
        except Exception as e:
            cloudlog.error(f"Rear right camera render error: {e}")
            self.rear_camera_right.visible = False

except Exception as e:
    # Catch-all to prevent UI crash from overlay bugs
    cloudlog.error(f"Rear camera overlay error: {e}")
```

---

## Summary of Fixes

1. **Error Handling** (Fix #9): Wrap each overlay render in try/except to prevent UI crashes
2. **Responsive Sizing** (Fix #10): Calculate overlay size as percentage of screen, not hardcoded
3. **Import Update**: Use fixed overlay widget with composition pattern

## Result

- ✅ UI won't crash if camera fails
- ✅ Overlays scale properly on different screen sizes
- ✅ Proper error logging for debugging
- ✅ Graceful degradation (hides overlay on error)