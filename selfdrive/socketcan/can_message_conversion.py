"""
SocketCAN message conversion functions
Replacement for pandad can_capnp_to_list and can_list_to_can_capnp
"""
import struct
from typing import List, Tuple

# CAN message format constants
CAN_HEADER_FMT = "=IBB2x"
CAN_HEADER_LEN = struct.calcsize(CAN_HEADER_FMT)
CAN_MAX_DLEN = 8


def can_capnp_to_list(can_capnp_data) -> List[Tuple[int, bytes, int]]:
    """
    Convert Cap'n Proto CAN messages to list format
    Replacement for pandad.can_capnp_to_list

    Returns: List of (address, data, bus) tuples
    """
    can_list = []

    # Handle different input formats (Cap'n Proto or direct messages)
    if hasattr(can_capnp_data, 'can'):
        # Cap'n Proto format
        for msg in can_capnp_data.can:
            can_list.append((
                msg.address,
                bytes(msg.dat),
                msg.src
            ))
    else:
        # Direct message format or other
        # For now, pass through - this can be enhanced based on actual usage
        can_list = can_capnp_data if isinstance(can_capnp_data, list) else []

    return can_list


def can_list_to_can_capnp(can_list: List[Tuple[int, bytes, int]]):
    """
    Convert list format CAN messages to Cap'n Proto format
    Replacement for pandad.can_list_to_can_capnp

    Args: List of (address, data, bus) tuples
    Returns: Cap'n Proto compatible structure
    """
    # For SocketCAN implementation, we'll create a simple structure
    # that can be used by existing code

    class CanMessage:
        def __init__(self, address, dat, src):
            self.address = address
            self.dat = dat
            self.src = src

    class CanCapnpStruct:
        def __init__(self, can_list):
            self.can = [CanMessage(addr, data, bus) for addr, data, bus in can_list]

    return CanCapnpStruct(can_list)


def socketcan_frame_to_can_message(frame_data: bytes) -> Tuple[int, bytes, int]:
    """
    Convert raw SocketCAN frame to CAN message format

    Args: Raw SocketCAN frame bytes
    Returns: (address, data, bus) tuple
    """
    if len(frame_data) < CAN_HEADER_LEN:
        raise ValueError(f"Invalid SocketCAN frame: too short ({len(frame_data)} bytes)")

    # Parse SocketCAN header
    can_id, msg_len, flags = struct.unpack(CAN_HEADER_FMT, frame_data[:CAN_HEADER_LEN])

    # Extract message data
    msg_data = frame_data[CAN_HEADER_LEN:CAN_HEADER_LEN + msg_len]

    # For now, assume bus 0 (can be enhanced with interface mapping)
    bus = 0

    return (can_id, msg_data, bus)


def can_message_to_socketcan_frame(address: int, data: bytes, bus: int = 0) -> bytes:
    """
    Convert CAN message to raw SocketCAN frame

    Args: address, data bytes, bus number
    Returns: Raw SocketCAN frame bytes
    """
    msg_len = len(data)
    if msg_len > CAN_MAX_DLEN:
        raise ValueError(f"CAN message too long: {msg_len} > {CAN_MAX_DLEN}")

    # Pad data to CAN_MAX_DLEN
    padded_data = data.ljust(CAN_MAX_DLEN, b'\x00')

    # Create SocketCAN frame
    flags = 0  # Standard CAN frame
    frame = struct.pack(CAN_HEADER_FMT, address, msg_len, flags) + padded_data

    return frame