#!/usr/bin/env python3
"""
Map data daemon (mapd) - Downloads and runs pfeiferj/openpilot-mapd binary.

NOO (Navigation On Openpilot) DISABLEMENT NOTICE:
=================================================
This map data daemon (mapd) has been temporarily disabled for testing purposes.
The source code is preserved here for future re-enablement.

DISABLED IN:
- system/manager/process_config.py (mapd process commented out)
- system/manager/process_config.py (mapd_manager process commented out)

PRESERVED SOURCE CODE:
- OSM (OpenStreetMap) data download and management
- mapd binary version tracking and auto-updates
- External mapd binary execution and monitoring
- Map data provision for MTSC (Map Turn Speed Control)

RELATIONSHIP TO NAVIGATION:
- mapd provides map data for MTSC (speed limit control)
- navd uses mapd data for navigation route planning
- Both are disabled together as part of NOO disablement

TO RE-ENABLE:
1. Uncomment mapd and mapd_manager processes in system/manager/process_config.py
2. Ensure navd is also re-enabled for full navigation functionality

This daemon manages the external mapd binary that provides OSM (OpenStreetMap)
road geometry data for MTSC (Map Turn Speed Control).

Based on FrogPilot's mapd wrapper, adapted for EnhancedOpenpilot.
Original: https://github.com/FrogAi/FrogPilot
mapd binary: https://github.com/pfeiferj/openpilot-mapd
"""

import hashlib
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
MANIFEST_PATH = Path(__file__).with_name("manifest_v2.json")

DOWNLOAD_BACKOFF_BASE_S = 30
DOWNLOAD_BACKOFF_MAX_S = 1800
RUN_FAILURE_BACKOFF_BASE_S = 5
RUN_FAILURE_BACKOFF_MAX_S = 300

try:
  with open(MANIFEST_PATH) as f:
    MAPD_MANIFEST = json.load(f)
except Exception:
  MAPD_MANIFEST = {}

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


def _expected_hash(version: str | None) -> str | None:
  entry = MAPD_MANIFEST.get(version, {})
  if isinstance(entry, dict):
    sha = entry.get("sha256")
    if isinstance(sha, str):
      return sha.lower()
  return None


def _compute_sha256(path: Path) -> str:
  h = hashlib.sha256()
  with open(path, "rb") as f:
    for chunk in iter(lambda: f.read(1024 * 1024), b""):
      if not chunk:
        break
      h.update(chunk)
  return h.hexdigest().lower()


def _verify_hash(path: Path, expected_hash: str | None, context: str) -> bool:
  if expected_hash is None:
    cloudlog.warning("mapd: Missing expected hash for %s, skipping verification", context)
    return True

  if not path.exists():
    return False

  actual_hash = _compute_sha256(path)
  if actual_hash != expected_hash:
    cloudlog.error("mapd: SHA256 mismatch for %s (expected %s, got %s)", context, expected_hash, actual_hash)
    cloudlog.event("mapd.hash_mismatch", error=True, expected_hash=expected_hash, actual_hash=actual_hash, context=context)
    return False
  return True


def download(version: str, expected_hash: str | None) -> tuple[bool, str]:
  """Download mapd binary from GitHub/GitLab."""
  MAPD_PATH.parent.mkdir(parents=True, exist_ok=True)

  # Wait for network
  while not (is_url_pingable("https://github.com") or is_url_pingable("https://gitlab.com")):
    cloudlog.info("mapd: Waiting for network connectivity...")
    time.sleep(60)

  urls = [
    f"https://github.com/pfeiferj/openpilot-mapd/releases/download/{version}/mapd",
    f"https://gitlab.com/FrogAi/FrogPilot-Resources/-/raw/Mapd/{version}"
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
      temp_hash = _compute_sha256(temp_file_path)
      if expected_hash and temp_hash != expected_hash:
        raise RuntimeError(f"sha mismatch (expected {expected_hash}, got {temp_hash})")

      with open(VERSION_PATH, "w") as version_file:
        version_file.write(version)
        os.fsync(version_file.fileno())

      cloudlog.info(f"mapd: Successfully downloaded version {version} from {url}")
      return True, ""

    except Exception as e:
      cloudlog.warning(f"mapd: Failed to download from {url}: {e}")
      if "temp_file_path" in locals() and temp_file_path.exists():
        temp_file_path.unlink(missing_ok=True)

  cloudlog.error("mapd: Failed to download from all sources")
  cloudlog.event("mapd.download_failed", error=True, version=version)
  return False, "download_failed"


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


def update_mapd() -> tuple[bool, str, str | None]:
  """
  Check if mapd binary needs updating and download if necessary.

  Returns:
    (ready, reason, version)
  """
  try:
    latest_version = get_latest_version()
  except Exception as e:
    cloudlog.warning(f"mapd: Unable to query latest version: {e}")
    return False, "version_lookup_failed", None

  expected_hash = _expected_hash(latest_version)

  def _local_version() -> str | None:
    try:
      if VERSION_PATH.exists():
        return VERSION_PATH.read_text().strip()
    except Exception as e:
      cloudlog.warning(f"mapd: Failed reading local version file: {e}")
    return None

  local_version = _local_version()
  binary_exists = MAPD_PATH.exists()

  if not binary_exists or not local_version:
    cloudlog.info("mapd: Missing binary or version metadata, downloading fresh copy")
    ok, reason = download(latest_version, expected_hash)
    if not ok:
      return False, reason, latest_version
    os.chmod(MAPD_PATH, os.stat(MAPD_PATH).st_mode | stat.S_IEXEC)
    return True, "", latest_version

  if local_version != latest_version:
    cloudlog.info(f"mapd: New version available ({local_version} → {latest_version}), updating...")
    ok, reason = download(latest_version, expected_hash)
    if not ok:
      return False, reason, latest_version
    os.chmod(MAPD_PATH, os.stat(MAPD_PATH).st_mode | stat.S_IEXEC)
    return True, "", latest_version

  if not os.access(MAPD_PATH, os.X_OK):
    cloudlog.warning("mapd: Binary not executable, fixing permissions...")
    try:
      os.chmod(MAPD_PATH, os.stat(MAPD_PATH).st_mode | stat.S_IEXEC)
    except Exception as e:
      cloudlog.error(f"mapd: Failed to set executable permissions: {e}")
      return False, "chmod_failed", local_version

  if not _verify_hash(MAPD_PATH, expected_hash, f"mapd-{local_version}"):
    MAPD_PATH.unlink(missing_ok=True)
    return False, "hash_mismatch", local_version

  cloudlog.debug(f"mapd: Version {local_version} verified and up to date")
  return True, "", local_version


def mapd_thread():
  """Main mapd management loop."""
  params_memory = Params("/dev/shm/params")

  # Set log level for mapd binary (passed via params)
  params_memory.put("MapdLogLevel", "disabled")

  cloudlog.info("mapd: Starting daemon")

  run_failures = 0
  while True:
    # Clean up old temp files
    try:
      cleanup_temp_files()
    except OSError as e:
      cloudlog.warning(f"mapd: Cleanup error: {e}")
      time.sleep(5)
      continue

    # Ensure binary is up to date
    update_failures = 0
    while True:
      ready, reason, version = update_mapd()
      if ready:
        update_failures = 0
        break

      update_failures += 1
      wait_time = min(DOWNLOAD_BACKOFF_BASE_S * (2 ** (update_failures - 1)), DOWNLOAD_BACKOFF_MAX_S)
      cloudlog.info(f"mapd: Update retry {update_failures} (reason={reason}, next in {wait_time}s)")
      cloudlog.event("mapd.update_retry", error=True, retry=update_failures, wait_s=wait_time, reason=reason, version=version or "")
      time.sleep(wait_time)

    # Run mapd binary
    try:
      cloudlog.info("mapd: Starting binary subprocess")
      process = subprocess.Popen(str(MAPD_PATH))
      ret = process.wait()
      if ret == 0:
        cloudlog.info("mapd: Binary exited cleanly")
        run_failures = 0
      else:
        cloudlog.warning(f"mapd: Binary exited with code {ret}")
        raise subprocess.CalledProcessError(ret, str(MAPD_PATH))
    except FileNotFoundError as e:
      cloudlog.error(f"mapd: Binary not found: {e}")
      MAPD_PATH.unlink(missing_ok=True)
      continue
    except subprocess.CalledProcessError as e:
      cloudlog.error(f"mapd: Subprocess error: {e}")
      run_failures += 1
      run_wait = min(RUN_FAILURE_BACKOFF_BASE_S * (2 ** (run_failures - 1)), RUN_FAILURE_BACKOFF_MAX_S)
      cloudlog.event("mapd.process_retry", error=True, retry=run_failures, wait_s=run_wait, exit_code=e.returncode)
      time.sleep(run_wait)
      continue
    except Exception as e:
      cloudlog.error(f"mapd: Subprocess error: {e}")
      run_failures += 1
      run_wait = min(RUN_FAILURE_BACKOFF_BASE_S * (2 ** (run_failures - 1)), RUN_FAILURE_BACKOFF_MAX_S)
      cloudlog.event("mapd.process_retry", error=True, retry=run_failures, wait_s=run_wait, exit_code=-1)
      time.sleep(run_wait)
      continue

    # Brief pause before restart
    time.sleep(5)


def main():
  """Entry point for mapd daemon."""
  mapd_thread()


if __name__ == "__main__":
  main()
