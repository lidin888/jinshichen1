#!/usr/bin/env python3
"""
Map data daemon (mapd) - Downloads and runs pfeiferj/openpilot-mapd binary.

This daemon manages the external mapd binary that provides OSM (OpenStreetMap)
road geometry data for MTSC (Map Turn Speed Control).

Based on FrogPilot's mapd wrapper, adapted for EnhancedOpenpilot.
Original: https://github.com/FrogAi/FrogPilot
mapd binary: https://github.com/pfeiferj/openpilot-mapd
"""

import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog

# Version tracking for auto-updates
VERSION = "v2"

# Download sources
GITHUB_VERSION_URL = f"https://github.com/FrogAi/FrogPilot-Resources/raw/Versions/mapd_version_{VERSION}.json"
GITLAB_VERSION_URL = f"https://gitlab.com/FrogAi/FrogPilot-Resources/-/raw/Versions/mapd_version_{VERSION}.json"

# Storage paths
MAPD_PATH = Path("/data/media/0/osm/mapd")
VERSION_PATH = Path("/data/media/0/osm/mapd_version")


def is_url_pingable(url: str, timeout: int = 5) -> bool:
  """Check if URL is reachable."""
  try:
    urllib.request.urlopen(url, timeout=timeout)
    return True
  except Exception:
    return False


def cleanup_temp_files():
  """Remove temporary mapd download files."""
  parent = MAPD_PATH.parent
  try:
    if not parent.exists() or not parent.is_dir():
      return
  except OSError as e:
    cloudlog.debug(f"Skipping cleanup; cannot access {parent}: {e}")
    return

  try:
    for file in parent.glob("mapd*"):
      # Keep the actual binary and version file
      if file == MAPD_PATH or file == VERSION_PATH:
        continue
      if file.is_file():
        try:
          file.unlink()
        except Exception as e:
          cloudlog.debug(f"Failed to delete leftover file {file}: {e}")
  except OSError as e:
    cloudlog.debug(f"Skipping cleanup in {parent} due to I/O error: {e}")


def download():
  """Download mapd binary from GitHub/GitLab."""
  MAPD_PATH.parent.mkdir(parents=True, exist_ok=True)

  # Wait for network
  while not (is_url_pingable("https://github.com") or is_url_pingable("https://gitlab.com")):
    cloudlog.info("mapd: Waiting for network connectivity...")
    time.sleep(60)

  latest_version = get_latest_version()
  urls = [
    f"https://github.com/pfeiferj/openpilot-mapd/releases/download/{latest_version}/mapd",
    f"https://gitlab.com/FrogAi/FrogPilot-Resources/-/raw/Mapd/{latest_version}"
  ]

  for url in urls:
    try:
      cloudlog.info(f"mapd: Downloading from {url}")
      with urllib.request.urlopen(url, timeout=60) as response:
        with tempfile.NamedTemporaryFile("wb", delete=False, dir=MAPD_PATH.parent) as temp_file:
          shutil.copyfileobj(response, temp_file)
          temp_file_path = Path(temp_file.name)
          os.fsync(temp_file.fileno())

      # Make executable
      os.chmod(temp_file_path, os.stat(temp_file_path).st_mode | stat.S_IEXEC)
      # Atomic rename
      os.rename(temp_file_path, MAPD_PATH)

      # Save version
      with open(VERSION_PATH, "w") as version_file:
        version_file.write(latest_version)
        os.fsync(version_file.fileno())

      cloudlog.info(f"mapd: Successfully downloaded version {latest_version}")
      return

    except Exception as e:
      cloudlog.warning(f"mapd: Failed to download from {url}: {e}")
      if "temp_file_path" in locals() and temp_file_path.exists():
        temp_file_path.unlink(missing_ok=True)

  cloudlog.error("mapd: Failed to download from all sources")


def get_latest_version() -> str:
  """Fetch latest mapd version from GitHub/GitLab."""
  # Wait for network
  while not (is_url_pingable("https://github.com") or is_url_pingable("https://gitlab.com")):
    time.sleep(60)

  for url in [GITHUB_VERSION_URL, GITLAB_VERSION_URL]:
    try:
      with urllib.request.urlopen(url, timeout=10) as response:
        version = json.loads(response.read().decode("utf-8"))["version"]
        cloudlog.debug(f"mapd: Latest version from {url}: {version}")
        return version
    except Exception as e:
      cloudlog.debug(f"mapd: Error fetching version from {url}: {e}")

  # Fallback to v0 if both sources fail
  cloudlog.warning("mapd: Could not fetch version, using v0")
  return "v0"


def update_mapd() -> bool:
  """
  Check if mapd binary needs updating and download if necessary.

  Returns:
    True if mapd is ready to run, False if it needs more time
  """
  # Download if binary missing
  if not MAPD_PATH.exists():
    cloudlog.info("mapd: Binary not found, downloading...")
    download()
    return False

  # Download if version file missing
  if not VERSION_PATH.exists():
    cloudlog.info("mapd: Version file not found, downloading...")
    download()
    return False

  # Check for updates if network available
  if is_url_pingable("https://github.com") or is_url_pingable("https://gitlab.com"):
    try:
      with open(VERSION_PATH) as version_file:
        local_version = version_file.read().strip()

      latest_version = get_latest_version()
      if local_version != latest_version:
        cloudlog.info(f"mapd: New version available ({local_version} → {latest_version}), updating...")
        download()
        return False
      else:
        cloudlog.debug(f"mapd: Version {local_version} is up to date")
        return True
    except Exception as e:
      cloudlog.warning(f"mapd: Error checking version: {e}")
      return False

  # Fix permissions if needed
  if not os.access(MAPD_PATH, os.X_OK):
    cloudlog.warning("mapd: Binary not executable, fixing permissions...")
    try:
      os.chmod(MAPD_PATH, os.stat(MAPD_PATH).st_mode | stat.S_IEXEC)
    except Exception as e:
      cloudlog.error(f"mapd: Failed to set executable permissions: {e}")
    return False

  return True


def mapd_thread():
  """Main mapd management loop."""
  params_memory = Params("/dev/shm/params")

  # Set log level for mapd binary (passed via params)
  params_memory.put("MapdLogLevel", "disabled")

  cloudlog.info("mapd: Starting daemon")

  while True:
    # Clean up old temp files
    try:
      cleanup_temp_files()
    except OSError as e:
      cloudlog.warning(f"mapd: Cleanup error: {e}")
      time.sleep(5)
      continue

    # Ensure binary is up to date
    while not update_mapd():
      cloudlog.info("mapd: Waiting for binary to be ready...")
      time.sleep(60)
      continue

    # Run mapd binary
    try:
      cloudlog.info("mapd: Starting binary subprocess")
      process = subprocess.Popen(str(MAPD_PATH))
      process.wait()
      cloudlog.warning(f"mapd: Binary exited with code {process.returncode}")
    except FileNotFoundError as e:
      cloudlog.error(f"mapd: Binary not found: {e}")
      download()
    except Exception as e:
      cloudlog.error(f"mapd: Subprocess error: {e}")

    # Brief pause before restart
    time.sleep(5)


def main():
  """Entry point for mapd daemon."""
  mapd_thread()


if __name__ == "__main__":
  main()
