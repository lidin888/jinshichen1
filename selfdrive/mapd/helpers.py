"""
Map data helper utilities - replaces deleted navd.helpers module.

This module provides coordinate handling for mapd (offline OSM map data).
Previously part of navd (Navigation On Openpilot), now standalone for mapd.
"""

from collections import namedtuple
import math


class Coordinate(namedtuple('Coordinate', ['latitude', 'longitude'])):
  """Geographic coordinate with distance calculation.

  Args:
    latitude: Latitude in degrees (-90 to 90)
    longitude: Longitude in degrees (-180 to 180)
  """

  def distance_to(self, other: 'Coordinate') -> float:
    """Calculate Haversine distance to another coordinate.

    Args:
      other: Destination coordinate

    Returns:
      Distance in meters
    """
    R = 6371000  # Earth radius in meters

    lat1, lon1 = math.radians(self.latitude), math.radians(self.longitude)
    lat2, lon2 = math.radians(other.latitude), math.radians(other.longitude)

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

    return R * c
