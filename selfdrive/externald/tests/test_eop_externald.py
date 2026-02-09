#!/usr/bin/env python3
import time
import socket
import json
import threading
import numpy as np
import cereal.messaging as messaging
from openpilot.common.realtime import Ratekeeper
from openpilot.selfdrive.externald.eop_externald import EOP_UDP_IP, EOP_UDP_PORT

def mock_ecu_sender_controlled(stop_event):
  sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

  # Generate a circle trajectory
  t = np.linspace(0, 10, 33)

  rk = Ratekeeper(20)
  while not stop_event.is_set():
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

        # Create dummy pose (cameraOdometry)
        pose = {
            'trans': [10.0, 0.0, 0.0], # Moving forward 10m/s (simulated)
            'rot': [0.0, 0.0, 0.0],
            'trans_std': [0.1, 0.1, 0.1],
            'rot_std': [0.01, 0.01, 0.01]
        }

        # Create dummy modelExt
        model_ext = {
            'multi_camera_fusion': True,
            'rk3588_optimized': True,
            'inference_time_ms': 15.5,
            'npu_core_utilization': [0.5, 0.4, 0.6],
            'road_condition': "dry"
        }

        data = {
            'trajectory': traj,
            'grid': grid,
            'pose': pose,
            'model_ext': model_ext
        }

        msg = json.dumps(data).encode('utf-8')
        sock.sendto(msg, (EOP_UDP_IP, EOP_UDP_PORT))

        rk.monitor_time()
    except Exception as e:
        print(f"Sender error: {e}")
        break

def test_externald():
  # Start sender in background
  # Control flag
  stop_event = threading.Event()
  sender_thread = threading.Thread(target=mock_ecu_sender_controlled, args=(stop_event,), daemon=True)
  sender_thread.start()

  # Start externald (imported)
  from openpilot.selfdrive.externald.eop_externald import EopExternalD

  ext = EopExternalD()

  # Subscribe to relevant topics
  sm = messaging.SubMaster(['modelV2', 'gridObjects', 'cameraOdometry', 'modelExt'])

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

      if sm.updated['cameraOdometry']:
          print(f"Received cameraOdometry: trans={sm['cameraOdometry'].trans}")

      if sm.updated['modelExt']:
          print(f"Received modelExt: cond={sm['modelExt'].roadCondition}")

      if sm.updated['modelExt']:
          print(f"Received modelExt: cond={sm['modelExt'].roadCondition}")

      time.sleep(0.05)

  # Simulate disconnect
  print("\nSimulating disconnect (stopping sender)...")
  stop_event.set()

  # Wait for failsafe to kick in (>0.2s)
  time.sleep(0.5)

  # Run loop again to check forfailsafe messages
  print("Checking for failsafe messages...")
  for i in range(10):
      try:
         # No data should be received from socket now
         # But we still need to pump the 'ext' loop to trigger the timeout check
         # In this test harness, we are manually calling recv/publish.
         # The ext.sock.recvfrom will block or timeout.
         # We need to handle the timeout and let it check decay.
         try:
            data, addr = ext.sock.recvfrom(65536)
            # If we somehow got data, parse it
            parsed_data = ext.parser.parse(data)
            if parsed_data:
                ext.publish(parsed_data)
                ext.last_rcv_time = time.monotonic() # Update time if we got data (shouldn't happen)
         except socket.timeout:
            pass

         # Trigger the safety check manually since we aren't using ext.run() loop
         if time.monotonic() - ext.last_rcv_time > 0.2:
             ext.publish_failsafe()
             print("Failsafe triggered!")

      except Exception as e:
         print(f"Error: {e}")

      sm.update(0)

      if sm.updated['modelV2']:
          if not sm['modelV2'].valid:
             print(f"Received INVALID modelV2 (Safety Active)")
          else:
             print(f"Received valid modelV2")

      if sm.updated['cameraOdometry']:
          if not sm['cameraOdometry'].valid:
             print(f"Received INVALID cameraOdometry (Safety Active)")
             break # Success

      time.sleep(0.05)

  print("Test Complete.")


if __name__ == "__main__":
  test_externald()
