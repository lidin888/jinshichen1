"""Default inference allocator for PC/development environments.

This allocator is used when running on PC or unsupported platforms.
It doesn't override any allocation - models use their registry defaults.
"""

from typing import Optional

from openpilot.common.inference.types import ModelSpec


class DefaultInferenceAllocator:
  """Default allocator that preserves registry defaults.

  This allocator is used for:
  - PC development environments
  - Unknown/unsupported hardware platforms
  - Testing without platform-specific allocation

  It does not modify ModelSpec - all models use their registry defaults.
  """

  @classmethod
  def get_allocation(cls, model_id: str) -> None:
    """Get allocation strategy for a model.

    Args:
      model_id: Model identifier

    Returns:
      None (no platform-specific allocation)
    """
    return None

  @classmethod
  def apply_allocation(cls, spec: ModelSpec) -> ModelSpec:
    """Apply platform allocation to a ModelSpec.

    For the default allocator, this is a no-op - the spec is returned unchanged.

    Args:
      spec: ModelSpec from registry

    Returns:
      Unmodified ModelSpec
    """
    # No platform-specific allocation - use registry defaults
    return spec

  @classmethod
  def validate_allocation(cls) -> bool:
    """Validate allocation.

    Always returns True for default allocator.

    Returns:
      True
    """
    return True
