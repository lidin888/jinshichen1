# `selfdrive/controls` Overview

This directory hosts the high-level control loop that turns perception and
planning outputs into steering and longitudinal actuator commands.

## Key modules

* **`controlsd.py`** — The main control loop. It:
  * Subscribes to model predictions and vehicle state (`SubMaster`).
  * Runs the longitudinal PID (`LongControl`) and the configured lateral controller
    (`LatControlPID`, `LatControlAngle`, or `LatControlTorque`).
  * Publishes `carControl` and `controlsState` messages each cycle.
  * Hosts the `RemoteDriveOverride` helper which lets remote operators override the
    actuators via the `remoteDriveStick` cereal message. The override mirrors a local
    driver takeover, includes dead-zone filtering, and latches an emergency stop when
    the first button is pressed.
* **`tests/test_remote_override.py`** — Unit coverage for the remote-drive override,
  checking normal engagement, timeout behaviour, and emergency-stop handling.
* **`lib/`** — Shared control primitives:
  * `latcontrol_pid.py`, `latcontrol_angle.py`, `latcontrol_torque.py` implement the
    different lateral controllers.
  * `longcontrol.py` holds the longitudinal PID loop and stop-handling logic.
  * Additional helpers (drive helpers, MPC, etc.) sit alongside.

## Typical control cycle

1. `Controls.update()` pulls the latest messages and keeps calibration state fresh.
2. `Controls.state_control()`:
   * Updates the vehicle model parameters from live calibration.
   * Evaluates longitudinal and lateral controllers.
   * Applies `RemoteDriveOverride` if `RemoteDriveEnabled` is true and fresh
     `remoteDriveStick` input arrives.
3. `Controls.publish()` sends out actuator commands plus HUD/diagnostic data.

## Remote drive workflow

* Remote operators publish `remoteDriveStick` via WebRTC.
* A new toggle in the Developer panel (`RemoteDriveEnabled`) arms controlsd to accept
  remote input.
* Any non-zero axes immediately override steering/accel; silence for ~0.3 s hands
  control back to openpilot.
* Pressing button 0 forces an emergency stop: `RemoteDriveEnabled` is cleared and
  control cannot resume remotely until a local operator re-enables it.

When extending the control stack, keep hard real-time constraints in mind—the loop
targets 100 Hz—so defer heavy work to helper threads or upstream processes.
