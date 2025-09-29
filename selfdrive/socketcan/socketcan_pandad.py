#!/usr/bin/env python3
"""
SocketCAN-based pandad replacement for RK3588
Replaces selfdrive/pandad/pandad.cc with pure SocketCAN implementation
"""
import time
import threading
from typing import List, Dict

from selfdrive.socketcan.socketpanda import SocketPanda
from selfdrive.socketcan.can_detection import detect_socketcan_interfaces, get_can_interface_status
from selfdrive.socketcan.panda_state_publisher import SocketCANPandaStatePublisher
from selfdrive.socketcan.can_message_bridge import SocketCANMessageBridge

class SocketCANPandad:
    """Main SocketCAN daemon replacing pandad.cc"""

    def __init__(self):
        self.pandas: List[SocketPanda] = []
        self.running = False
        self.threads: List[threading.Thread] = []
        self.panda_state_publisher = None
        self.message_bridge = None

    def initialize(self):
        """Initialize SocketCAN interfaces"""
        print("🚀 Initializing SocketCAN Pandad...")

        # Detect available CAN interfaces
        interfaces = detect_socketcan_interfaces()
        if not interfaces:
            raise RuntimeError("No SocketCAN interfaces found on RK3588")

        print(f"📡 Found CAN interfaces: {interfaces}")

        # Check interface status
        status = get_can_interface_status()
        for interface, info in status.items():
            if info['up']:
                print(f"✅ {interface}: UP and operational")
            else:
                print(f"⚠️  {interface}: DOWN or not operational")

        # Create SocketPanda instances for each interface
        for i, interface in enumerate(interfaces):
            try:
                panda = SocketPanda(interface=interface, bus=i)
                self.pandas.append(panda)
                print(f"✅ Created SocketPanda for {interface} (bus {i})")
            except Exception as e:
                print(f"❌ Failed to create SocketPanda for {interface}: {e}")

        if not self.pandas:
            raise RuntimeError("Failed to initialize any SocketCAN interfaces")

        # Initialize PandaState publisher
        interface_names = [panda.interface for panda in self.pandas]
        self.panda_state_publisher = SocketCANPandaStatePublisher(interface_names)
        print("✅ PandaState publisher initialized")

        # Initialize CAN message bridge
        self.message_bridge = SocketCANMessageBridge(self.pandas)
        print("✅ CAN message bridge initialized")

    def start(self):
        """Start the pandad main loop"""
        if not self.pandas:
            raise RuntimeError("No pandas initialized - call initialize() first")

        self.running = True
        print(f"🔥 Starting SocketCAN pandad with {len(self.pandas)} interfaces...")

        # Start CAN message bridge (handles all CAN communication)
        if self.message_bridge:
            self.message_bridge.start()

        # Start PandaState publisher
        if self.panda_state_publisher:
            self.panda_state_publisher.start()

        print("✅ SocketCAN pandad started successfully")

        # Main loop
        try:
            while self.running:
                time.sleep(0.1)  # 10Hz main loop
                # TODO: Add health monitoring, statistics, etc.
        except KeyboardInterrupt:
            print("\n🛑 Shutting down SocketCAN pandad...")
            self.stop()

    def stop(self):
        """Stop the pandad"""
        self.running = False

        # Stop message bridge
        if self.message_bridge:
            self.message_bridge.stop()

        # Stop PandaState publisher
        if self.panda_state_publisher:
            self.panda_state_publisher.stop()

        # Wait for threads to finish
        for thread in self.threads:
            thread.join(timeout=1.0)

        # Cleanup pandas
        for panda in self.pandas:
            try:
                del panda
            except Exception as e:
                print(f"⚠️  Error cleaning up panda: {e}")

        print("✅ SocketCAN pandad stopped")

# CAN message processing is now handled by SocketCANMessageBridge

def main():
    """Main entry point for SocketCAN pandad"""
    try:
        pandad = SocketCANPandad()
        pandad.initialize()
        pandad.start()
    except Exception as e:
        print(f"❌ Fatal error in SocketCAN pandad: {e}")
        return 1

    return 0

if __name__ == "__main__":
    exit(main())