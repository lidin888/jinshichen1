#!/usr/bin/env python3
"""CAN bridge daemon for RK3588 BrownPanda.

This replaces raw SocketCAN consumers with a single process that proxies
CAN <-> messaging (can/sendcan) and optional direct TX helpers.
"""
from __future__ import annotations

import os
import socket
import struct
import threading
import time
from typing import Iterable, List, Optional, Sequence, Tuple

import cereal.messaging as messaging
from openpilot.system.hardware import HARDWARE
from .can_capnp import encode_can_id, sanitize_can_id

# Typing alias used for CAN tuples (address, data, bus)
CANMsg = Tuple[int, bytes, int]

CAN_HEADER_FMT = "=IBB2x"
CAN_HEADER_LEN = struct.calcsize(CAN_HEADER_FMT)
CAN_MAX_DLEN = 8
CANFD_MAX_DLEN = 64
CANFD_BRS = 0x01
CANFD_FDF = 0x04
SO_RXQ_OVFL = 40
DEFAULT_BITRATE = int(os.getenv("SOCKETCAN_BITRATE", str(HARDWARE.get_can_bitrate())))


def create_raw_socket(interface: str, recv_buffer_size: int, fd: bool) -> socket.socket:
  sock = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
  if fd:
    sock.setsockopt(socket.SOL_CAN_RAW, socket.CAN_RAW_FD_FRAMES, 1)
  sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, recv_buffer_size)
  try:
    sock.setsockopt(socket.SOL_SOCKET, SO_RXQ_OVFL, 1)
  except OSError:
    pass
  sock.bind((interface,))
  return sock


class candevice:
  """Simple wrapper around a raw CAN socket (used by socketd)."""

  def __init__(self, interface: str, bus: int, fd: bool = False, recv_buffer_size: int = 212992) -> None:
    self.interface = interface
    self.bus = bus
    self.fd = fd
    self.flags = CANFD_BRS | CANFD_FDF if fd else 0
    self.data_len = CANFD_MAX_DLEN if fd else CAN_MAX_DLEN
    self.recv_buffer_size = recv_buffer_size
    self.socket = create_raw_socket(interface, recv_buffer_size, fd)

  def send(self, address: int, data: bytes) -> None:
    msg_len = len(data)
    if msg_len > self.data_len:
      raise ValueError(f"CAN payload too large for bus {self.bus}: {msg_len} bytes")
    can_id = encode_can_id(address)
    frame = struct.pack(CAN_HEADER_FMT, can_id, msg_len, self.flags) + data.ljust(self.data_len, b'\x00')
    self.socket.send(frame)

  def recv(self) -> list[CANMsg]:
    msgs: list[CANMsg] = []
    while True:
      try:
        payload = self.socket.recv(self.recv_buffer_size, socket.MSG_DONTWAIT)
        if not payload:
          break
        can_id, msg_len, _ = struct.unpack(CAN_HEADER_FMT, payload[:CAN_HEADER_LEN])
        data = payload[CAN_HEADER_LEN:CAN_HEADER_LEN + msg_len]
        address = sanitize_can_id(can_id)
        if address is None:
          continue
        msgs.append((address, data[:self.data_len], self.bus))
      except BlockingIOError:
        break
      except OSError:
        break
    return msgs

  def close(self) -> None:
    try:
      self.socket.close()
    except Exception:
      pass

  def __del__(self) -> None:
    self.close()


class cansend:
  """Thread-safe helper that multicasts CAN frames to SocketCAN interfaces.

  Follows Linux SocketCAN naming convention (cansend utility).
  """

  def __init__(self, interfaces: Optional[Sequence[str]] = None) -> None:
    if interfaces is None:
      interfaces = HARDWARE.get_can_interfaces()
    if not interfaces:
      raise RuntimeError("No SocketCAN interfaces found for direct TX")

    self._lock = threading.Lock()
    self._interfaces = list(interfaces)
    self._devices = [candevice(interface=iface, bus=idx) for idx, iface in enumerate(self._interfaces)]

  def send_batch(self, can_msgs: Iterable[CANMsg]) -> None:
    with self._lock:
      for address, data, bus in can_msgs:
        if 0 <= bus < len(self._devices):
          self._devices[bus].send(address, data)

  def close(self) -> None:
    with self._lock:
      for device in self._devices:
        device.close()
      self._devices = []
      self._interfaces = []

  def __del__(self) -> None:
    self.close()

  @property
  def interfaces(self) -> Sequence[str]:
    return list(self._interfaces)


class canbridge:
  """Bridges SocketCAN messages to/from the messaging system."""

  def __init__(self, devices: List[candevice], enable_send: bool = True):
    self.devices = devices
    self.enable_send = enable_send
    self.running = False

    self.pm = messaging.PubMaster(['can'])
    self.sm = messaging.SubMaster(['sendcan'])
    self.threads: list[threading.Thread] = []

  def start(self) -> None:
    if self.running:
      return
    self.running = True

    for device in self.devices:
      thread = threading.Thread(target=self._can_recv_loop, args=(device,), name=f"CAN-Recv-{device.interface}", daemon=True)
      thread.start()
      self.threads.append(thread)

    send_thread = threading.Thread(target=self._can_send_loop, name="CAN-Send", daemon=True)
    send_thread.start()
    self.threads.append(send_thread)

    print("✅ CAN bridge started")

  def stop(self) -> None:
    self.running = False
    for thread in self.threads:
      thread.join(timeout=1.0)
    print("✅ CAN bridge stopped")

  def _can_recv_loop(self, device: candevice) -> None:
    print(f"📨 starting CAN receive loop for {device.interface}")
    while self.running:
      try:
        messages = device.recv()
        if messages:
          msg = messaging.new_message('can', len(messages))
          msg.valid = True
          for i, (can_id, data, bus) in enumerate(messages):
            msg.can[i].address = can_id
            msg.can[i].dat = data
            msg.can[i].src = bus
          self.pm.send('can', msg)
      except Exception as e:
        print(f"⚠️ CAN receive error on {device.interface}: {e}")
        time.sleep(0.01)
      time.sleep(0.001)

  def _can_send_loop(self) -> None:
    print("📤 starting CAN send loop")
    while self.running:
      try:
        self.sm.update(0)
        if self.enable_send and self.sm.updated['sendcan']:
          sendcan_msg = self.sm['sendcan']
          for can_msg in sendcan_msg.can:
            bus = can_msg.src
            if 0 <= bus < len(self.devices):
              try:
                self.devices[bus].send(can_msg.address, bytes(can_msg.dat))
              except Exception as e:
                print(f"⚠️ CAN send error on bus {bus}: {e}")
            else:
              print(f"⚠️ Invalid bus number: {bus} (max {len(self.devices) - 1})")
      except Exception as e:
        print(f"⚠️ CAN send loop error: {e}")
        time.sleep(0.01)
      time.sleep(0.001)


class socketd:
  """Main SocketCAN daemon replacing the legacy pandad process."""

  def __init__(self) -> None:
    self.devices: List[candevice] = []
    self.running = False
    self.message_bridge: Optional[canbridge] = None
    self.disable_bridge_tx = os.getenv("SOCKETCAN_DISABLE_BRIDGE_TX", "0").lower() in ("1", "true", "on")

  def initialize(self) -> None:
    print("🚀 Initializing CAN bridge daemon...")

    interfaces = HARDWARE.get_can_interfaces()
    if not interfaces:
      raise RuntimeError("No SocketCAN interfaces found on RK3588")
    print(f"📡 Found CAN interfaces: {interfaces}")

    status = HARDWARE.get_can_interface_status()
    for iface, info in status.items():
      print(f"{'✅' if info['up'] else '⚠️'} {iface}: {'UP' if info['up'] else 'DOWN'}")

    for idx, interface in enumerate(interfaces):
      try:
        if not HARDWARE.configure_can_interface(interface, DEFAULT_BITRATE, fd=False):
          print(f"⚠️ Skipping {interface}; failed to configure")
          continue
        device = candevice(interface=interface, bus=idx)
        self.devices.append(device)
        print(f"✅ Created CAN device for {interface} (bus {idx})")
      except Exception as e:
        print(f"❌ Failed to create CAN device for {interface}: {e}")

    if not self.devices:
      raise RuntimeError("Failed to initialize any SocketCAN interfaces")

    enable_bridge_send = not self.disable_bridge_tx
    self.message_bridge = canbridge(self.devices, enable_send=enable_bridge_send)
    if enable_bridge_send:
      print("✅ CAN bridge initialized")
    else:
      print("✅ CAN bridge initialized (TX forwarding disabled)")

  def start(self) -> None:
    if not self.devices:
      raise RuntimeError("No CAN devices initialized - call initialize() first")

    self.running = True
    print(f"🔥 Starting socketd with {len(self.devices)} interfaces...")

    if self.message_bridge:
      self.message_bridge.start()

    try:
      while self.running:
        time.sleep(0.1)
    except KeyboardInterrupt:
      print("\n🛑 Shutting down SocketCAN daemon...")
      self.stop()

  def stop(self) -> None:
    self.running = False
    if self.message_bridge:
      self.message_bridge.stop()
    for device in self.devices:
      device.close()
    print("✅ SocketCAN daemon stopped")


def main() -> int:
  try:
    daemon = socketd()
    daemon.initialize()
    daemon.start()
  except Exception as e:
    print(f"❌ Fatal error in SocketCAN daemon: {e}")
    return 1
  return 0


if __name__ == "__main__":
  exit(main())
