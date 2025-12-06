# Traffic Jam Assist Duration Alignment

## Background
- Tesla and BrownPanda platforms both force `ret.cruiseState.standstill = False` (`opendbc/car/tesla/carstate.py:563`, `opendbc/car/brownpanda/carstate.py:989`) so stock ACC never exposes a per-brand standstill timer to openpilot. That kept resume timing scattered inside each car implementation.
- `selfdrive/controls/controlsd.py:416` previously issued resume commands with the single expression `CC.enabled and CS.cruiseState.standstill and not longitudinalPlan.shouldStop`, so there was no central place to reason about traffic-jam hold limits.

## Controller Summary
- `selfdrive/controls/lib/eop_tja_controller.py` is now a toggleable longitudinal helper. When the “Traffic Jam Assist Ramp” switch in the EOP panel is enabled, every stop-and-go will apply the same behaviour: cap acceleration to 0.4 m/s², then linearly release up to 1.2 m/s² over two seconds before returning to the stock planner limits. This keeps gaps tight without lunging even if the lead driver floors it off the line.
- The standstill hold timer remains configurable (2–20 min, adjustable in 2 min steps). Once the timeout is exceeded we suppress `CC.cruiseControl.resume`, raise `resume_required`, and surfacing it through `controlsState.tjaResumeRequired` triggers the stock `EventName.resumeRequired` banner + audible prompt.
- The timer resets as soon as the planner re-requests a stop, the driver brakes, or the car moves, so we only count “ready to go but still stationary” time.

## Configuration

| Parameter | Default | Range | Step | Notes |
|-----------|---------|-------|------|-------|
| `EOPTJAEnabled` | Off | Toggle | Toggle | Enables the 2‑second acceleration ramp + hold timer logic. |
| `EOPTJAMaxHoldMinutes` | 2 min | 2–20 min | 2 min | Hold time before we alert the driver to press resume; located in the `Longitudinal Ctrl` group. |

## Timing Rules
1. TJA only applies to cars that advertise `autoResumeSng` so legacy “press resume every time” platforms keep the stock behaviour automatically.
2. The hold timer runs when: controls enabled, cruise enabled, `v_ego ≤ 0.1 m/s`, planner clear (`shouldStop == False`), and the driver is not pressing the brake pedal.
3. Once `hold_time_s >= limit_time_s`, resume is suppressed until the driver taps the RES button *or* lightly presses the accelerator. Either action resets the timer and clears the alert; we still raise `EventName.resumeRequired` with an audible prompt so the driver knows why the car is waiting.
4. Every time the car releases from a stop, acceleration is limited to 0.4 m/s² and linearly increases to 1.2 m/s² over two seconds before being removed entirely. If the planner re-requests a stop or the driver presses the brake, the ramp resets and will reapply at the next start.

This consolidates Tesla/BrownPanda traffic-jam behaviour into one controller while leaving room to tune each brand without chasing raw values in every interface file.
