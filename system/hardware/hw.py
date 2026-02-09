import os
from pathlib import Path

DEFAULT_DOWNLOAD_CACHE_ROOT = "/tmp/comma_download_cache"

# Import storage manager for SD card support
try:
  from openpilot.common.hardware.rk3588.storage import get_storage_root
  STORAGE_MANAGER_AVAILABLE = True
except ImportError:
  STORAGE_MANAGER_AVAILABLE = False

class Paths:
  @staticmethod
  def comma_home() -> str:
    return os.path.join(str(Path.home()), ".comma" + os.environ.get("OPENPILOT_PREFIX", ""))

  @staticmethod
  def log_root() -> str:
    """Get log root directory (SD card or fallback to internal storage).

    Priority:
    1. LOG_ROOT environment variable
    2. SD card mount point (via storage manager)
    3. Internal storage fallback (/data/media/0/realdata/)
    """
    if os.environ.get('LOG_ROOT', False):
      return os.environ['LOG_ROOT']

    # Use storage manager if available (SD card with fallback)
    if STORAGE_MANAGER_AVAILABLE:
      try:
        storage_root = get_storage_root()
        log_dir = storage_root / "realdata"
        log_dir.mkdir(parents=True, exist_ok=True)
        return str(log_dir)
      except Exception:
        pass  # Fall through to default

    return '/data/media/0/realdata/'

  @staticmethod
  def swaglog_root() -> str:
    """Get system log directory (always on internal storage for safety)."""
    return "/data/log/"

  @staticmethod
  def swaglog_ipc() -> str:
    return "ipc:///tmp/logmessage" + os.environ.get("OPENPILOT_PREFIX", "")

  @staticmethod
  def download_cache_root() -> str:
    if os.environ.get('COMMA_CACHE', False):
      return os.environ['COMMA_CACHE'] + "/"
    return DEFAULT_DOWNLOAD_CACHE_ROOT + os.environ.get("OPENPILOT_PREFIX", "") + "/"

  @staticmethod
  def persist_root() -> str:
    return "/persist/"

  @staticmethod
  def stats_root() -> str:
    """Get stats directory (SD card or fallback to internal storage)."""
    if STORAGE_MANAGER_AVAILABLE:
      try:
        storage_root = get_storage_root()
        stats_dir = storage_root / "stats"
        stats_dir.mkdir(parents=True, exist_ok=True)
        return str(stats_dir)
      except Exception:
        pass
    return "/data/stats/"

  @staticmethod
  def config_root() -> str:
    return "/tmp/.comma"

  @staticmethod
  def shm_path() -> str:
    return "/dev/shm"

  @staticmethod
  def external_record_root() -> str:
    """
    Preferred base directory for persistent recorder outputs (loopd/crashd).

    Priority:
    1. RECORD_ROOT or EOP_RECORD_ROOT environment variables
    2. SD card mount point (via storage manager) + "crashes"
    3. /media/<user>/eop_recorder fallback

    With storage manager, automatically uses SD card if available.
    """
    for env_var in ("RECORD_ROOT", "EOP_RECORD_ROOT"):
      if env_var in os.environ:
        return os.environ[env_var]

    # Use storage manager for SD card support
    if STORAGE_MANAGER_AVAILABLE:
      try:
        storage_root = get_storage_root()
        crash_dir = storage_root / "crashes"
        crash_dir.mkdir(parents=True, exist_ok=True)
        return str(crash_dir)
      except Exception:
        pass

    # Fallback to traditional path
    username = Path.home().name or "comma"
    return str(Path("/media") / username / "eop_recorder")
