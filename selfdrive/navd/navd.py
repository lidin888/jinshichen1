#!/usr/bin/env python3
"""
Navigation Daemon - Adapted from FrogPilot for EnhancedOpenpilot

NOO (Navigation On Openpilot) DISABLEMENT NOTICE:
=================================================
This navigation daemon (navd) has been temporarily disabled for testing purposes.
The source code is preserved here for future re-enablement.

DISABLED IN:
- system/manager/process_config.py (navd process commented out)
- common/params_keys.h (EOPNOOEnabled parameter commented out)
- selfdrive/ui/qt/offroad/eop_panel.cc (NOO UI toggle commented out)
- selfdrive/pathd/pathd.py (navigation subscriptions and NOO logic disabled)

PRESERVED SOURCE CODE:
- All navigation calculation logic remains intact
- Mapbox API integration preserved
- Route planning and instruction generation preserved
- Navigation data message publishing preserved
- Stop sign and traffic light detection preserved

TO RE-ENABLE:
1. Uncomment navd process in system/manager/process_config.py
2. Uncomment EOPNOOEnabled parameter in common/params_keys.h  
3. Uncomment NOO UI toggle in selfdrive/ui/qt/offroad/eop_panel.cc
4. Uncomment navigation logic in selfdrive/pathd/pathd.py

The daemon will automatically start when the vehicle is started and navigation
is available (NavDestination parameter set).

MODULAR DESIGN:
- Publishes navInstruction (SunnyPilot format) for UI
- Publishes navigationData (our control format) for pathd.py
- Optional: Only runs if NavDestination is set

INTEGRATION:
- pathd.py subscribes to both messages
- Graceful: If navd not running, pathd.py works standalone

Based on FrogPilot's navd.py with adaptations for EnhancedOpenpilot architecture.
"""
import hashlib
import json
import math
import os
import threading

import requests

import cereal.messaging as messaging
from cereal import log
from openpilot.common.numpy_fast import interp
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper
from openpilot.selfdrive.navd.helpers import (Coordinate, coordinate_from_param,
                                    distance_along_geometry, maxspeed_to_ms,
                                    minimum_distance,
                                    parse_banner_instructions)
from openpilot.common.swaglog import cloudlog

REROUTE_DISTANCE = 25
MANEUVER_TRANSITION_THRESHOLD = 10
REROUTE_COUNTER_MIN = 3


class RouteEngine:
  def __init__(self, sm, pm):
    self.sm = sm
    self.pm = pm

    self.params = Params()
    try:
      self.mem_params = Params("/dev/shm/params")
    except Exception:
      self.mem_params = self.params

    # Get last gps position from params
    self.last_position = coordinate_from_param("LastGPSPosition", self.params)
    self.last_bearing = None

    self.gps_ok = False
    self.localizer_valid = False

    self.nav_destination = None
    self.step_idx = None
    self.route = None
    self.route_geometry = None

    self.recompute_backoff = 0
    self.recompute_countdown = 0

    self.ui_pid = None

    self.reroute_counter = 0
    self._reroute_alerted = False
    self._last_intent_hash = ""

    self.mapbox_token = None
    if "MAPBOX_TOKEN" in os.environ:
      self.mapbox_token = os.environ["MAPBOX_TOKEN"]
      self.mapbox_host = "https://api.mapbox.com"
    else:
      self.mapbox_token = self.params.get("MapboxSecretKey", encoding='utf8')
      self.mapbox_host = "https://api.mapbox.com"

    # Navigation data for control
    self.approaching_intersection = False
    self.approaching_turn = False
    self.nav_speed_limit = 0
    self.stop_coord = []
    self.stop_signal = []

  def update(self):
    self.sm.update(0)

    if self.sm.updated["managerState"]:
      ui_pid = [p.pid for p in self.sm["managerState"].processes if p.name == "ui" and p.running]
      if ui_pid:
        if self.ui_pid and self.ui_pid != ui_pid[0]:
          cloudlog.warning("UI restarting, sending route")
          threading.Timer(5.0, self.send_route).start()
        self.ui_pid = ui_pid[0]

    self.update_location()
    try:
      self.recompute_route()
      self.send_instruction()
    except Exception:
      cloudlog.exception("navd.failed_to_compute")

  def update_location(self):
    location = self.sm['liveLocationKalman']
    self.gps_ok = location.gpsOK

    self.localizer_valid = (location.status == log.LiveLocationKalman.Status.valid) and location.positionGeodetic.valid

    if self.localizer_valid:
      self.last_bearing = math.degrees(location.calibratedOrientationNED.value[2])
      self.last_position = Coordinate(location.positionGeodetic.value[0], location.positionGeodetic.value[1])

  def recompute_route(self):
    if self.last_position is None:
      return

    new_destination = coordinate_from_param("NavDestination", self.params)
    if new_destination is None:
      self.clear_route()
      self.reset_recompute_limits()
      return

    should_recompute = self.should_recompute()
    if new_destination != self.nav_destination:
      cloudlog.warning(f"Got new destination from NavDestination param {new_destination}")
      should_recompute = True

    # Don't recompute when GPS drifts in tunnels
    if not self.gps_ok and self.step_idx is not None:
      return

    if self.recompute_countdown == 0 and should_recompute:
      self.recompute_countdown = 2**self.recompute_backoff
      self.recompute_backoff = min(6, self.recompute_backoff + 1)
      self.calculate_route(new_destination)
      self.reroute_counter = 0
    else:
      self.recompute_countdown = max(0, self.recompute_countdown - 1)

  def calculate_route(self, destination):
    cloudlog.warning(f"Calculating route {self.last_position} -> {destination}")
    self.nav_destination = destination

    lang = self.params.get('LanguageSetting', encoding='utf8')
    if lang is not None:
      lang = lang.replace('main_', '')

    token = self.mapbox_token
    if token is None:
      cloudlog.warning("No Mapbox token available")
      return

    params = {
      'access_token': token,
      'annotations': 'maxspeed',
      'geometries': 'geojson',
      'overview': 'full',
      'steps': 'true',
      'banner_instructions': 'true',
      'alternatives': 'true',
      'language': lang,
    }

    nav_destination_raw = self.params.get('NavDestination', encoding='utf8')
    waypoint_coords: list[tuple[float, float]] = []
    if nav_destination_raw:
      try:
        dest_info = json.loads(nav_destination_raw)
        waypoint_coords = dest_info.get('waypoints', []) or []
      except Exception:
        waypoint_coords = []

    coords = [
      (self.last_position.longitude, self.last_position.latitude),
      *waypoint_coords,
      (destination.longitude, destination.latitude)
    ]
    params['waypoints'] = f'0;{len(coords)-1}'
    if self.last_bearing is not None:
      params['bearings'] = f"{(self.last_bearing + 360) % 360:.0f},90" + (';'*(len(coords)-1))

    coords_str = ';'.join([f'{lon},{lat}' for lon, lat in coords])
    url = self.mapbox_host + '/directions/v5/mapbox/driving-traffic/' + coords_str
    try:
      resp = requests.get(url, params=params, timeout=10)
      if resp.status_code != 200:
        cloudlog.event("API request failed", status_code=resp.status_code, text=resp.text, error=True)
      resp.raise_for_status()

      r = resp.json()
      chosen_route = r['routes'][0]

      nav_destination_json = self.params.get('NavDestination')
      try:
        route_hash = json.loads(nav_destination_json).get('routeHash')
      except Exception:
        route_hash = None

      if route_hash:
        for cand in r['routes']:
          flat = ','.join(str(coordinate) for pair in cand['geometry']['coordinates'] for coordinate in pair)
          if hashlib.sha1(flat.encode()).hexdigest() == route_hash:
            chosen_route = cand
            break

      if len(r['routes']):
        self.route = chosen_route['legs'][0]['steps']
        self.route_geometry = []

        # Extract stop signs and traffic lights for control
        self.stop_signal = []
        self.stop_coord = []

        for step in self.route:
          for intersection in step["intersections"]:
            if "stop_sign" in intersection or "traffic_signal" in intersection:
              self.stop_signal.append(intersection["geometry_index"])
              self.stop_coord.append(Coordinate.from_mapbox_tuple(intersection["location"]))

        maxspeed_idx = 0
        maxspeeds = chosen_route['legs'][0]['annotation']['maxspeed']

        # Convert coordinates
        for step in self.route:
          coords = []

          for c in step['geometry']['coordinates']:
            coord = Coordinate.from_mapbox_tuple(c)

            # Last step does not have maxspeed
            if (maxspeed_idx < len(maxspeeds)):
              maxspeed = maxspeeds[maxspeed_idx]
              if ('unknown' not in maxspeed) and ('none' not in maxspeed):
                coord.annotations['maxspeed'] = maxspeed_to_ms(maxspeed)

            coords.append(coord)
            maxspeed_idx += 1

          self.route_geometry.append(coords)
          maxspeed_idx -= 1  # Every segment ends with the same coordinate as the start of the next

        self.step_idx = 0
      else:
        cloudlog.warning("Got empty route response")
        self.clear_route()

    except requests.exceptions.RequestException:
      cloudlog.exception("failed to get route")
      self.clear_route()

    self.send_route()

  def send_instruction(self):
    msg = messaging.new_message('navInstruction', valid=True)
    nav_data_msg = messaging.new_message('navigationData', valid=True)

    if self.step_idx is None:
      msg.valid = False
      self.pm.send('navInstruction', msg)

      # Send empty navigationData (3 proven fields only)
      nav_data = nav_data_msg.navigationData
      nav_data.approachingIntersection = False
      nav_data.approachingTurn = False
      nav_data.speedLimit = 0.0
      self.pm.send('navigationData', nav_data_msg)
      return

    step = self.route[self.step_idx]
    geometry = self.route_geometry[self.step_idx]
    along_geometry = distance_along_geometry(geometry, self.last_position)
    distance_to_maneuver_along_geometry = step['distance'] - along_geometry

    # Banner instructions are for the following maneuver step, don't use empty last step
    banner_step = step
    if not len(banner_step['bannerInstructions']) and self.step_idx == len(self.route) - 1:
      banner_step = self.route[max(self.step_idx - 1, 0)]

    # Current instruction (for UI)
    msg.navInstruction.maneuverDistance = distance_to_maneuver_along_geometry
    instruction = parse_banner_instructions(banner_step['bannerInstructions'], distance_to_maneuver_along_geometry)
    if instruction is not None:
      for k,v in instruction.items():
        setattr(msg.navInstruction, k, v)

    # All instructions
    maneuvers = []
    for i, step_i in enumerate(self.route):
      if i < self.step_idx:
        distance_to_maneuver = -sum(self.route[j]['distance'] for j in range(i+1, self.step_idx)) - along_geometry
      elif i == self.step_idx:
        distance_to_maneuver = distance_to_maneuver_along_geometry
      else:
        distance_to_maneuver = distance_to_maneuver_along_geometry + sum(self.route[j]['distance'] for j in range(self.step_idx+1, i+1))

      instruction = parse_banner_instructions(step_i['bannerInstructions'], distance_to_maneuver)
      if instruction is None:
        continue
      maneuver = {'distance': distance_to_maneuver}
      if 'maneuverType' in instruction:
        maneuver['type'] = instruction['maneuverType']
      if 'maneuverModifier' in instruction:
        maneuver['modifier'] = instruction['maneuverModifier']
      maneuvers.append(maneuver)

    msg.navInstruction.allManeuvers = maneuvers

    # Compute total remaining time and distance
    remaining = 1.0 - along_geometry / max(step['distance'], 1)
    total_distance = step['distance'] * remaining
    total_time = step['duration'] * remaining

    if step['duration_typical'] is None:
      total_time_typical = total_time
    else:
      total_time_typical = step['duration_typical'] * remaining

    # Add up totals for future steps
    for i in range(self.step_idx + 1, len(self.route)):
      total_distance += self.route[i]['distance']
      total_time += self.route[i]['duration']
      if self.route[i]['duration_typical'] is None:
        total_time_typical += self.route[i]['duration']
      else:
        total_time_typical += self.route[i]['duration_typical']

    msg.navInstruction.distanceRemaining = total_distance
    msg.navInstruction.timeRemaining = total_time
    msg.navInstruction.timeRemainingTypical = total_time_typical

    # Speed limit
    closest_idx, closest = min(enumerate(geometry), key=lambda p: p[1].distance_to(self.last_position))
    if closest_idx > 0:
      # If we are not past the closest point, show previous
      if along_geometry < distance_along_geometry(geometry, geometry[closest_idx]):
        closest = geometry[closest_idx - 1]

    if ('maxspeed' in closest.annotations) and self.localizer_valid:
      msg.navInstruction.speedLimit = closest.annotations['maxspeed']
      self.nav_speed_limit = closest.annotations['maxspeed']
    if not self.localizer_valid or ('maxspeed' not in closest.annotations):
      self.nav_speed_limit = 0

    # Speed limit sign type
    if 'speedLimitSign' in step:
      if step['speedLimitSign'] == 'mutcd':
        msg.navInstruction.speedLimitSign = log.NavInstruction.SpeedLimitSign.mutcd
      elif step['speedLimitSign'] == 'vienna':
        msg.navInstruction.speedLimitSign = log.NavInstruction.SpeedLimitSign.vienna

    self.pm.send('navInstruction', msg)

    # Transition to next route segment
    if distance_to_maneuver_along_geometry < -MANEUVER_TRANSITION_THRESHOLD:
      if self.step_idx + 1 < len(self.route):
        self.step_idx += 1
        self.reset_recompute_limits()
      else:
        cloudlog.warning("Destination reached")

        # Clear route if driving away from destination
        dist = self.nav_destination.distance_to(self.last_position)
        if dist > REROUTE_DISTANCE:
          self.params.remove("NavDestination")
          self.clear_route()

    # Build navigationData for control (stard.py integration)
    v_ego = self.sm['carState'].vEgo
    seconds_to_stop = interp(v_ego, [0, 22.5, 45], [5, 10, 10])

    closest_condition_indices = [idx for idx in self.stop_signal if idx >= closest_idx]
    if closest_condition_indices:
      closest_condition_index = min(closest_condition_indices, key=lambda idx: abs(closest_idx - idx))
      index = self.stop_signal.index(closest_condition_index)

      distance_to_condition = self.last_position.distance_to(self.stop_coord[index])
      self.approaching_intersection = distance_to_condition < max((seconds_to_stop * v_ego), 25)
    else:
      self.approaching_intersection = False

    self.approaching_turn = distance_to_maneuver_along_geometry < max((seconds_to_stop * v_ego), 25)

    # Populate navigationData message (3 proven fields from FrogPilot)
    # Uses generic naming for EOP, but keeps proven calculation logic IDENTICAL
    nav_data = nav_data_msg.navigationData
    nav_data.approachingIntersection = self.approaching_intersection
    nav_data.approachingTurn = self.approaching_turn
    nav_data.speedLimit = self.nav_speed_limit

    self.pm.send('navigationData', nav_data_msg)
    self._publish_nav_intent_hash(msg.navInstruction, maneuvers, total_distance, total_time)

  def send_route(self):
    coords = []

    if self.route is not None:
      for path in self.route_geometry:
        coords += [c.as_dict() for c in path]

    msg = messaging.new_message('navRoute', valid=True)
    msg.navRoute.coordinates = coords
    self.pm.send('navRoute', msg)

  def clear_route(self):
    self.route = None
    self.route_geometry = None
    self.step_idx = None
    self.nav_destination = None

  def reset_recompute_limits(self):
    self.recompute_backoff = 0
    self.recompute_countdown = 0
    self._reroute_alerted = False

  def should_recompute(self):
    if self.step_idx is None or self.route is None:
      return True

    # Don't recompute in last segment, assume destination is reached
    if self.step_idx == len(self.route) - 1:
      return False

    # Compute closest distance to all line segments in the current path
    min_d = REROUTE_DISTANCE + 1
    path = self.route_geometry[self.step_idx]
    for i in range(len(path) - 1):
      a = path[i]
      b = path[i + 1]

      if a.distance_to(b) < 1.0:
        continue

      min_d = min(min_d, minimum_distance(a, b, self.last_position))

    if min_d > REROUTE_DISTANCE:
      self.reroute_counter += 1
    else:
      self.reroute_counter = 0
      if self._reroute_alerted:
        cloudlog.info("navd reroute recovered")
        self._reroute_alerted = False
    if self.reroute_counter > REROUTE_COUNTER_MIN and not self._reroute_alerted:
      cloudlog.event("navd.reroute_trigger", counter=self.reroute_counter, min_distance=min_d, error=True)
      self._reroute_alerted = True
    return self.reroute_counter > REROUTE_COUNTER_MIN

  def _publish_nav_intent_hash(self, nav_instruction, maneuvers, total_distance, total_time):
    try:
      primary = getattr(nav_instruction, 'maneuverType', "") or ""
      modifier = getattr(nav_instruction, 'maneuverModifier', "") or ""
      distance = float(getattr(nav_instruction, 'maneuverDistance', 0.0) or 0.0)
      preview = []
      for maneuver in maneuvers[:3]:
        preview.append(f"{maneuver.get('type','')}:{maneuver.get('modifier','')}")
      signature = "|".join([
        primary,
        modifier,
        f"{distance:.1f}",
        f"{total_distance:.1f}",
        f"{total_time:.1f}",
        ";".join(preview),
      ])
      intent_hash = hashlib.sha1(signature.encode()).hexdigest()
      if intent_hash != self._last_intent_hash:
        self.mem_params.put("NavIntentHash", intent_hash)
        self._last_intent_hash = intent_hash
    except Exception:
      pass


def main():
  pm = messaging.PubMaster(['navInstruction', 'navRoute', 'navigationData'])
  sm = messaging.SubMaster(['carState', 'liveLocationKalman', 'managerState'])

  rk = Ratekeeper(1.0)
  route_engine = RouteEngine(sm, pm)
  while True:
    route_engine.update()
    rk.keep_time()


if __name__ == "__main__":
  main()
