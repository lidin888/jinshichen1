#!/usr/bin/env python3
"""Base types for hardware acceleration interfaces.

Defines common interfaces used across all hardware backends (RGA, RKNN, MPP, AXCL, Hailo).
Following lubancat proven patterns for hardware abstraction.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SessionHandle:
  """Handle for an opened accelerator session.

  Returned by backend.open() and passed to backend.process() and backend.close().
  Carries metadata about the session configuration.
  """

  name: str
  metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class AccelerationTask:
  """Describes a task to be accelerated.

  Used to specify what operation should be performed by the backend.
  """

  name: str
  operation: str  # "resize", "nv12", "inference", "encode", etc.
  metadata: dict[str, Any] = field(default_factory=dict)


class MppNotAvailable(Exception):
  """Raised when MPP encoder hardware is not available.

  This can happen when:
  - Running on non-RK3588 platform
  - MPP drivers not loaded
  - All encoder slots already reserved
  """


class HardwareBackend:
  """Base interface for hardware acceleration backends.

  All backends (RGA, RKNN, MPP, AXCL, Hailo) should follow this pattern:
  1. open() - Initialize session and return SessionHandle
  2. process() - Execute acceleration task
  3. close() - Release resources
  """

  backend_name: str = "base"

  def open(self, **kwargs: Any) -> SessionHandle:
    """Open a session with the backend.

    Args:
        **kwargs: Backend-specific configuration

    Returns:
        SessionHandle for this session
    """
    raise NotImplementedError

  def close(self, handle: SessionHandle) -> None:
    """Close a session and release resources.

    Args:
        handle: SessionHandle from open()
    """
    raise NotImplementedError

  def process(self, handle: SessionHandle, task: AccelerationTask, **kwargs: Any) -> Any:
    """Process an acceleration task.

    Args:
        handle: SessionHandle from open()
        task: Task to execute
        **kwargs: Task-specific parameters

    Returns:
        Task-specific result (numpy array, bytes, InferenceResult, etc.)
    """
    raise NotImplementedError


__all__ = [
  'SessionHandle',
  'AccelerationTask',
  'HardwareBackend',
  'MppNotAvailable',
]
