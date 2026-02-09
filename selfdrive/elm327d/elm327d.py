#!/usr/bin/env python3
"""ELM327 WiFi/Bluetooth emulator bridge to SocketCAN for BYD diagnostics.

Enables iOS Car Scanner apps to read vehicle diagnostics via the RK3588's SocketCAN interface.
This version acts as a backend for bluetoothd while providing its own WiFi server.
"""

import can
import socket
import threading
import time
import logging
from typing import Optional

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class ELM327SocketCANBridge:
  """ELM327 protocol emulator bridging iOS apps to SocketCAN"""

  def __init__(self, can_interface='can0', wifi_port=35000):
    self.can_interface = can_interface
    self.wifi_port = wifi_port
    self.bus: Optional[can.Bus] = None
    self.server_socket: Optional[socket.socket] = None
    self.running = False
    self._init_can()

  def _init_can(self):
    """Initialize SocketCAN for use by both WiFi and Bluetooth"""
    try:
      self.bus = can.interface.Bus(channel=self.can_interface, bustype='socketcan')
      logger.info(f"Connected to SocketCAN interface: {self.can_interface}")
    except Exception as e:
      logger.error(f"Failed to init SocketCAN: {e}")

  def start(self):
    """Start the ELM327 WiFi bridge"""
    try:
      self.running = True
      # Start WiFi server in background thread
      wifi_thread = threading.Thread(target=self.start_wifi_server, daemon=True)
      wifi_thread.start()

      logger.info("ELM327 bridge running (WiFi active, Bluetooth managed by bluetoothd)")
      while self.running:
        time.sleep(1)

    except Exception as e:
      logger.error(f"Failed to start bridge: {e}")
      raise

  def stop(self):
    """Stop the bridge"""
    self.running = False
    if self.server_socket:
      self.server_socket.close()
    if self.bus:
      self.bus.shutdown()

  def start_wifi_server(self):
    """Start WiFi server for iOS/Android Car Scanner apps"""
    try:
      self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
      self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
      self.server_socket.bind(('0.0.0.0', self.wifi_port))
      self.server_socket.listen(5)
      logger.info(f"ELM327 WiFi server listening on 0.0.0.0:{self.wifi_port}")

      while self.running:
        client_socket, addr = self.server_socket.accept()
        logger.info(f"WiFi client connected from {addr}")
        client_thread = threading.Thread(target=self.handle_wifi_client, args=(client_socket,), daemon=True)
        client_thread.start()
    except Exception as e:
      if self.running:
        logger.error(f"WiFi server error: {e}")

  def handle_wifi_client(self, client_socket: socket.socket):
    """Handle ELM327 commands from WiFi client"""
    try:
      buffer = ""
      while self.running:
        data = client_socket.recv(1024).decode('ascii', errors='ignore')
        if not data:
          break
        buffer += data
        while '\r' in buffer or '\n' in buffer:
          if '\r' in buffer:
            cmd, buffer = buffer.split('\r', 1)
          else:
            cmd, buffer = buffer.split('\n', 1)
          cmd = cmd.strip()
          if cmd:
            response = self.process_elm_command(cmd)
            client_socket.send((response + '\r\n>').encode('ascii'))
    except Exception as e:
      logger.error(f"WiFi client handler error: {e}")
    finally:
      client_socket.close()

  def process_elm_command(self, cmd: str) -> str:
    """The central ELM command processor used by both WiFi and Bluetooth"""
    cmd = cmd.upper().strip()

    # ELM327 initialization commands
    if cmd == 'ATZ':
      return 'ELM327 v1.5\r\n'
    elif cmd in ('ATE0', 'ATE1'):
      return 'OK'
    elif cmd in ('ATL0', 'ATL1'):
      return 'OK'
    elif cmd in ('ATH0', 'ATH1'):
      return 'OK'
    elif cmd in ('ATS0', 'ATS1'):
      return 'OK'
    elif cmd == 'ATSP0':  # Auto protocol
      return 'OK'
    elif cmd == 'ATSP6':  # ISO 15765-4 CAN (11 bit, 500 kbaud)
      return 'OK'
    elif cmd == 'ATDPN':  # Display protocol number
      return 'A6'
    elif cmd == 'ATDP':  # Display protocol
      return 'ISO 15765-4 (CAN 11/500)'
    elif cmd == 'ATI':  # Version
      return 'ELM327 v1.5'
    elif cmd == 'AT@1':  # Device description
      return 'EnhancedOpenPilot ELM327'
    elif cmd.startswith('ATST'):  # Set timeout
      return 'OK'
    elif cmd.startswith('ATAT'):  # Adaptive timing
      return 'OK'

    # OBD-II requests
    elif cmd.startswith('01'):  # Mode 01 - Current data
      return self.handle_obd_mode01(cmd)
    elif cmd.startswith('03'):  # Mode 03 - DTCs
      return self.handle_obd_mode03()
    elif cmd.startswith('04'):  # Mode 04 - Clear DTCs
      return '44'
    elif cmd.startswith('09'):  # Mode 09 - Vehicle info
      return self.handle_obd_mode09(cmd)
    elif cmd.startswith('22'):  # Mode 22 - BYD custom PIDs
      return self.handle_byd_custom_pid(cmd)
    else:
      return '?'

  def handle_obd_mode01(self, cmd: str) -> str:
    pid = cmd[2:4] if len(cmd) >= 4 else '00'
    try:
      can_id = 0x7DF
      can_data = bytes.fromhex(f'02 01 {pid} 00 00 00 00 00')
      msg = can.Message(arbitration_id=can_id, data=can_data, is_extended_id=False)
      self.bus.send(msg)
      response_msg = self.bus.recv(timeout=1.0)
      return self.format_obd_response(response_msg) if response_msg else 'NO DATA'
    except Exception as e:
      logger.error(f"Mode 01 error: {e}")
      return 'NO DATA'

  def handle_obd_mode03(self) -> str:
    try:
      can_id = 0x7DF
      can_data = bytes.fromhex('01 03 00 00 00 00 00 00')
      msg = can.Message(arbitration_id=can_id, data=can_data, is_extended_id=False)
      self.bus.send(msg)
      response_msg = self.bus.recv(timeout=1.0)
      return self.format_obd_response(response_msg) if response_msg else '43 00'
    except Exception as e:
      logger.error(f"Mode 03 error: {e}")
      return '43 00'

  def handle_obd_mode09(self, cmd: str) -> str:
    pid = cmd[2:4] if len(cmd) >= 4 else '00'
    if pid == '02':  # VIN request
      return '49 02 01 4C 47 58 43 55 45 52 4E 35 4E 30 30 30 30 30 30 30'
    return 'NO DATA'

  def handle_byd_custom_pid(self, cmd: str) -> str:
    pid = cmd[2:] if len(cmd) > 2 else ''
    try:
      can_id = 0x7E0
      can_data = bytes.fromhex(f'03 22 {pid} 00 00 00 00 00')
      msg = can.Message(arbitration_id=can_id, data=can_data, is_extended_id=False)
      self.bus.send(msg)
      response_msg = self.bus.recv(timeout=1.0)
      return self.format_obd_response(response_msg) if response_msg else 'NO DATA'
    except Exception as e:
      logger.error(f"BYD custom PID error: {e}")
      return 'NO DATA'

  def format_obd_response(self, msg: can.Message) -> str:
    return ' '.join(f'{b:02X}' for b in msg.data)


def main():
  import argparse

  parser = argparse.ArgumentParser(description='ELM327 SocketCAN Bridge')
  parser.add_argument('--can', default='can0', help='SocketCAN interface')
  parser.add_argument('--port', type=int, default=35000, help='WiFi port')
  args = parser.parse_args()
  bridge = ELM327SocketCANBridge(can_interface=args.can, wifi_port=args.port)
  try:
    bridge.start()
  except KeyboardInterrupt:
    bridge.stop()


if __name__ == '__main__':
  main()
