# RK3588 Display & Audio Control Implementation

## Goal
Provide on-device controls for the LubanCat RK3588-based comma 3/3X build so users can adjust LCD backlight brightness and MAX98357A I2S speaker loudness directly from the EnhancedOpenpilot UI.

## Background
- The mini DSI0 LCD with Goodix GT911 touch controller already works in the LubanCat BSP, exposing a `pwm-backlight` node and `/dev/input/event*` instance.
- Current EnhancedOpenpilot RK3588 hardware shims (`system/hardware/rk3588/hardware.{h,py}`) stub out brightness setters.
- `soundd` always plays alerts at full volume, unlike FrogPilot which uses a microphone-based auto volume routine we cannot copy (no mic on this hardware).

## Implementation Tasks
- [x] **Brightness plumbing**
  - Added persistent `EOPScreenBrightness` defaulting to 65% and load it into the UI filter at boot.
  - Implemented `set_screen_brightness`/`get_screen_brightness` in both RK3588 hardware shims with dynamic `/sys/class/backlight` discovery.
  - Exposed a Device panel spin box that updates params and pushes changes through `Device::setOffroadBrightness`.
- [x] **Alert loudness control**
  - Added `EOPAlertVolumePercent` (default 70%) and taught `soundd` to clamp/scale PCM amplitude.
  - Added an offroad Device panel spin box for “Alert Volume”.
- [x] **Touchscreen detection**
  - Added `Hardware.ensure_touchscreen_env()` to discover the GT911 input node, cache it in params, and export the necessary Qt/tslib env vars before the UI starts.

## Testing Plan
1. Deploy to RK3588 device with DSI0 LCD.
2. Verify `set_screen_brightness` writes the expected sysfs files and the new UI slider moves the backlight.
3. Trigger an audible alert while adjusting the volume control; ensure `soundd` logs the new base volume and perceived loudness changes.
4. Reboot and confirm touch input works without manual calibration and both settings persist.

## Next
- Validate on physical hardware and capture any deviations or missing edge cases (e.g. alternative backlight paths).
- Decide whether to expose per-alert volume overrides similar to FrogPilot once baseline manual control is confirmed.
