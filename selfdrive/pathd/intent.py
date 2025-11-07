from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional

from openpilot.common.numpy_fast import interp

LANE_CHANGE_TYPES = {"fork", "merge", "ramp", "exit", "lane change"}
TURN_TYPES = {"turn", "uturn"}
LANE_CHANGE_DISTANCE_POINTS = [0.0, 15.0, 35.0, 60.0, 90.0, 120.0]
LANE_CHANGE_OFFSET_PROFILE = [0.35, 0.3, 0.22, 0.15, 0.08, 0.0]
SEVERITY_DEFAULT_DISTANCE = {
  "immediate": 10.0,
  "near": 60.0,
  "distant": 110.0,
}


@dataclass
class NavIntent:
  active: bool
  canonical_type: str
  maneuver_type: Optional[str]
  maneuver_modifier: Optional[str]
  direction: Optional[str]
  distance: float
  lane_change_required: bool
  severity: str
  description: str
  upcoming_maneuvers: List[Dict[str, Any]]

  def to_dict(self) -> Dict[str, Any]:
    data = asdict(self)
    # Ensure floats are finite
    if not math.isfinite(data["distance"]):
      data["distance"] = float("inf")
    return data


def _canonical_type(maneuver_type: Optional[str]) -> str:
  mt = (maneuver_type or "").lower()
  if not mt:
    return "unknown"
  for label in ("turn", "uturn", "fork", "merge", "roundabout", "ramp", "exit", "lane change", "arrive"):
    if label in mt:
      return label
  return mt


def _direction_from_modifier(modifier: Optional[str]) -> Optional[str]:
  mod = (modifier or "").lower()
  if "left" in mod:
    return "left"
  if "right" in mod:
    return "right"
  if "straight" in mod:
    return "straight"
  if "uturn" in mod:
    return "uturn"
  return None


def _lane_change_required(canonical_type: str, direction: Optional[str]) -> bool:
  if canonical_type in LANE_CHANGE_TYPES:
    return True
  if canonical_type in TURN_TYPES and direction in ("left", "right"):
    return True
  return False


def _severity(distance: float) -> str:
  if not math.isfinite(distance):
    return "unknown"
  if distance < 20.0:
    return "immediate"
  if distance < 80.0:
    return "near"
  return "distant"


def _serialize_maneuvers(nav_instruction) -> List[Dict[str, Any]]:
  maneuvers = []
  try:
    for m in getattr(nav_instruction, "allManeuvers", []) or []:
      maneuvers.append({
        "distance": float(getattr(m, "distance", math.inf) or math.inf),
        "type": getattr(m, "type", None),
        "modifier": getattr(m, "modifier", None),
      })
  except Exception:
    maneuvers = []
  return maneuvers


def parse_nav_instruction(nav_instruction) -> NavIntent:
  """Convert a navInstruction message into a normalized NavIntent."""
  if nav_instruction is None:
    return NavIntent(
      active=False,
      canonical_type="unknown",
      maneuver_type=None,
      maneuver_modifier=None,
      direction=None,
      distance=float("inf"),
      lane_change_required=False,
      severity="unknown",
      description="navigation unavailable",
      upcoming_maneuvers=[],
    )

  maneuver_type = getattr(nav_instruction, "maneuverType", None)
  modifier = getattr(nav_instruction, "maneuverModifier", None)
  canonical_type = _canonical_type(maneuver_type)
  direction = _direction_from_modifier(modifier)
  distance = float(getattr(nav_instruction, "maneuverDistance", math.inf) or math.inf)
  lane_change_required = _lane_change_required(canonical_type, direction)
  intent_active = math.isfinite(distance) and distance > 0.0
  severity = _severity(distance)

  description = canonical_type
  if direction:
    description = f"{direction} {canonical_type}".strip()

  maneuvers = _serialize_maneuvers(nav_instruction)

  return NavIntent(
    active=intent_active,
    canonical_type=canonical_type,
    maneuver_type=maneuver_type,
    maneuver_modifier=modifier,
    direction=direction,
    distance=distance,
    lane_change_required=lane_change_required,
    severity=severity,
    description=description,
    upcoming_maneuvers=maneuvers,
  )


def nav_lane_change_offset(intent: NavIntent | Dict[str, Any]) -> float:
  """Return signed lateral offset (meters) for a lane-change intent."""
  if isinstance(intent, dict):
    direction = intent.get('direction')
    severity = intent.get('severity', 'unknown')
    lane_change_required = intent.get('lane_change_required', False)
    distance = float(intent.get('distance', math.inf) or math.inf)
  else:
    direction = intent.direction
    severity = intent.severity
    lane_change_required = intent.lane_change_required
    distance = intent.distance

  if not lane_change_required or direction not in ('left', 'right'):
    return 0.0

  if not math.isfinite(distance):
    distance = SEVERITY_DEFAULT_DISTANCE.get(severity, LANE_CHANGE_DISTANCE_POINTS[-1])

  clipped_distance = max(0.0, min(LANE_CHANGE_DISTANCE_POINTS[-1], distance))
  magnitude = float(interp(clipped_distance, LANE_CHANGE_DISTANCE_POINTS, LANE_CHANGE_OFFSET_PROFILE))
  if magnitude == 0.0:
    return 0.0

  return magnitude if direction == 'left' else -magnitude
