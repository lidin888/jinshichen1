#!/usr/bin/env python3
import time
import socket
import json
import threading
import numpy as np
import cereal.messaging as messaging
from openpilot.common.realtime import Ratekeeper
from openpilot.selfdrive.externald.externald import UDP_IP, UDP_PORT

def mock_ecu_sender():
  sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

  # Generate a circle trajectory
  t = np.linspace(0, 10, 33)

  rk = Ratekeeper(20)
  while True:
    try:
        # Create dummy trajectory
        traj = {
            'x': (t * 2).tolist(),
            'y': (np.sin(t) * 2).tolist(),
            'yaw': (np.cos(t) * 0.5).tolist()
        }

        # Create dummy grid
        grid = {
            'width': 10,
            'height': 10,
            'resolution': 1.0,
            'occupancy': ([0.0]*50 + [1.0]*50), # Half free, half occupied
            'cost': ([0]*50 + [100]*50)
        }

        data = {
            'trajectory': traj,
            'grid': grid
        }

        msg = json.dumps(data).encode('utf-8')
        sock.sendto(msg, (UDP_IP, UDP_PORT))

        rk.monitor_time()
    except Exception as e:
        print(f"Sender error: {e}")
        break

def test_externald():
  # Start sender in background
  sender_thread = threading.Thread(target=mock_ecu_sender, daemon=True)
  sender_thread.start()

  # Start externald (imported)
  from openpilot.selfdrive.externald.externald import ExternalD

  ext = ExternalD()

  # Subscribe to relevant topics
  sm = messaging.SubMaster(['modelV2', 'gridObjects'])

  print("Testing externald integration...")
  for i in range(20): # Run for 1 second
      # Run one step of externald
      # We need to simulate the run loop or just call the logic
      # But externald.run() is a blocking loop.
      # Better to run it in a thread or refactor run to step.
      # For this test, let's just use the recv/publish logic manually
      try:
        data, addr = ext.sock.recvfrom(65536)
        parsed_data = ext.parser.parse(data)
        if parsed_data:
            ext.publish(parsed_data)
      except socket.timeout:
        pass

      # Check messaging
      sm.update(0)

      if sm.updated['modelV2']:
          print(f"Received modelV2: frame={sm['modelV2'].frameId} pos_x[0]={sm['modelV2'].position.x[0]}")

      if sm.updated['gridObjects']:
          print(f"Received gridObjects: w={sm['gridObjects'].width} h={sm['gridObjects'].height}")

      time.sleep(0.05)

if __name__ == "__main__":
  test_externald()
