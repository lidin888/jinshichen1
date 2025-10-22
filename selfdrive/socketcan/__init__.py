# SocketCAN implementation for NagasPilot RK3588
# Drop-in replacement for pandad functionality

from .can_message_conversion import can_capnp_to_list, can_list_to_can_capnp
from .socketcand import SocketCANTx

# Export functions for compatibility
__all__ = ['can_capnp_to_list', 'can_list_to_can_capnp', 'SocketCANTx']
