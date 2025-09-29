"""
CAN Message Bridge for SocketCAN
Bridges SocketCAN messages to/from the messaging system
"""
import time
import threading
from typing import List

import cereal.messaging as messaging
from cereal import log
from selfdrive.socketcan.socketpanda import SocketPanda
from selfdrive.socketcan.can_message_conversion import socketcan_frame_to_can_message, can_message_to_socketcan_frame


class SocketCANMessageBridge:
    """Bridges SocketCAN messages to/from the messaging system"""

    def __init__(self, pandas: List[SocketPanda]):
        self.pandas = pandas
        self.running = False

        # Messaging
        self.pm = messaging.PubMaster(['can'])
        self.sm = messaging.SubMaster(['sendcan'])

        # Threading
        self.threads = []

    def start(self):
        """Start the CAN message bridge"""
        if self.running:
            return

        self.running = True

        # Start CAN receive threads (SocketCAN -> messaging)
        for i, panda in enumerate(self.pandas):
            thread = threading.Thread(
                target=self._can_recv_loop,
                args=(panda, i),
                name=f"CAN-Recv-{panda.interface}",
                daemon=True
            )
            thread.start()
            self.threads.append(thread)

        # Start CAN send thread (messaging -> SocketCAN)
        send_thread = threading.Thread(
            target=self._can_send_loop,
            name="CAN-Send",
            daemon=True
        )
        send_thread.start()
        self.threads.append(send_thread)

        print("✅ SocketCAN message bridge started")

    def stop(self):
        """Stop the CAN message bridge"""
        self.running = False

        # Wait for threads to finish
        for thread in self.threads:
            thread.join(timeout=1.0)

        print("✅ SocketCAN message bridge stopped")

    def _can_recv_loop(self, panda: SocketPanda, bus_id: int):
        """Receive CAN messages from SocketCAN and publish to messaging system"""
        print(f"📨 Starting CAN receive loop for {panda.interface}")

        while self.running:
            try:
                # Receive messages from SocketCAN
                messages = panda.can_recv()

                if messages:
                    # Convert to messaging format and publish
                    self._publish_can_messages(messages)

            except Exception as e:
                print(f"⚠️ Error in CAN receive loop for {panda.interface}: {e}")
                time.sleep(0.01)

            time.sleep(0.001)  # 1ms loop for real-time performance

    def _can_send_loop(self):
        """Receive CAN messages from messaging system and send to SocketCAN"""
        print("📤 Starting CAN send loop")

        while self.running:
            try:
                # Check for messages to send
                self.sm.update(0)  # Non-blocking update

                if self.sm.updated['sendcan']:
                    sendcan_msg = self.sm['sendcan']
                    self._process_sendcan_message(sendcan_msg)

            except Exception as e:
                print(f"⚠️ Error in CAN send loop: {e}")
                time.sleep(0.01)

            time.sleep(0.001)  # 1ms loop for real-time performance

    def _publish_can_messages(self, messages: List[tuple]):
        """Publish CAN messages to the messaging system"""
        if not messages:
            return

        # Create CAN message for messaging system
        msg = messaging.new_message('can', len(messages))

        for i, (can_id, data, bus) in enumerate(messages):
            msg.can[i].address = can_id
            msg.can[i].dat = data
            msg.can[i].src = bus

        # Publish to messaging system
        self.pm.send('can', msg)

    def _process_sendcan_message(self, sendcan_msg):
        """Process sendcan message and send to appropriate SocketCAN interface"""
        for can_msg in sendcan_msg.can:
            bus = can_msg.src
            address = can_msg.address
            data = bytes(can_msg.dat)

            # Find the appropriate panda for this bus
            if bus < len(self.pandas):
                try:
                    panda = self.pandas[bus]
                    panda.can_send(address, data, bus)
                except Exception as e:
                    print(f"⚠️ Error sending CAN message on bus {bus}: {e}")
            else:
                print(f"⚠️ Invalid bus number: {bus} (max: {len(self.pandas) - 1})")