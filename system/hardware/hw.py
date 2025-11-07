import os
from pathlib import Path

DEFAULT_DOWNLOAD_CACHE_ROOT = "/tmp/comma_download_cache"

class Paths:
  @staticmethod
  def comma_home() -> str:
    return os.path.join(str(Path.home()), ".comma" + os.environ.get("OPENPILOT_PREFIX", ""))

  @staticmethod
  def log_root() -> str:
    if os.environ.get('LOG_ROOT', False):
      return os.environ['LOG_ROOT']
    return '/data/media/0/realdata/'

  @staticmethod
  def swaglog_root() -> str:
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
    Allows overriding via RECORD_ROOT or EOP_RECORD_ROOT env vars, otherwise
    defaults to /media/<user>/eop_recorder so it lands on external SD cards.
    """
    for env_var in ("RECORD_ROOT", "EOP_RECORD_ROOT"):
      if env_var in os.environ:
        return os.environ[env_var]
    username = Path.home().name or "comma"
    return str(Path("/media") / username / "eop_recorder")
