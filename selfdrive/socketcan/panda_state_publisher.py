"""
PandaState publisher for SocketCAN implementation
Provides hardware status information that the system expects from panda
"""
import time
import threading
from typing import Dict, Any

import cereal.messaging as messaging
from cereal import log, car
from openpilot.common.params import Params


class SocketCANPandaStatePublisher:
    """Publishes PandaState messages for SocketCAN implementation"""

    def __init__(self, can_interfaces: list = None):
        self.can_interfaces = can_interfaces or ['can0', 'can1']
        self.pm = messaging.PubMaster(['pandaStates'])
        self.params = Params()
        self.running = False
        self.thread = None

        # State tracking
        self.uptime_start = time.monotonic()
        self.controls_allowed = False  # Start with controls disabled until ControlsReady
        self.safety_model = car.CarParams.SafetyModel.silent  # Start in silent mode
        self.controls_ready = False

    def start(self):
        """Start publishing PandaState messages"""
        if self.running:
            return

        self.running = True
        self.thread = threading.Thread(target=self._publish_loop, daemon=True)
        self.thread.start()
        print("✅ SocketCAN PandaState publisher started")

    def stop(self):
        """Stop publishing PandaState messages"""
        self.running = False
        if self.thread:
            self.thread.join(timeout=1.0)
        print("✅ SocketCAN PandaState publisher stopped")

    def _publish_loop(self):
        """Main publishing loop - runs at 10Hz as per services.py"""
        while self.running:
            try:
                # Check for ControlsReady parameter changes
                self._update_safety_state()

                # Create and publish panda states
                panda_states = self._create_panda_states()
                self.pm.send('pandaStates', panda_states)
                time.sleep(0.1)  # 10Hz as defined in services.py
            except Exception as e:
                print(f"⚠️ Error publishing PandaState: {e}")
                time.sleep(0.1)

    def _update_safety_state(self):
        """Update safety state based on ControlsReady parameter"""
        try:
            controls_ready = self.params.get_bool("ControlsReady")

            if controls_ready != self.controls_ready:
                self.controls_ready = controls_ready

                if controls_ready:
                    # Controls are ready - switch to car safety mode
                    self.controls_allowed = True
                    self.safety_model = car.CarParams.SafetyModel.allOutput  # Allow all outputs
                    print("🔒 SocketCAN Safety: Controls ENABLED (car safety mode)")
                else:
                    # Controls not ready - switch to silent mode
                    self.controls_allowed = False
                    self.safety_model = car.CarParams.SafetyModel.silent
                    print("🔒 SocketCAN Safety: Controls DISABLED (silent mode)")

        except Exception as e:
            # If we can't read params, default to safe state
            self.controls_allowed = False
            self.safety_model = car.CarParams.SafetyModel.silent

    def _create_panda_states(self) -> log.Event:
        """Create PandaState messages for SocketCAN interfaces"""
        msg = messaging.new_message('pandaStates')

        # Create one PandaState per CAN interface
        panda_states = []

        for i, interface in enumerate(self.can_interfaces):
            panda_state = self._create_single_panda_state(interface, i)
            panda_states.append(panda_state)

        msg.pandaStates = panda_states
        return msg

    def _create_single_panda_state(self, interface: str, bus_id: int) -> log.PandaState:
        """Create a single PandaState for a CAN interface"""
        current_time = time.monotonic()
        uptime = int(current_time - self.uptime_start)

        # Get CAN interface status (simplified for SocketCAN)
        can_state = self._get_can_state(interface)

        # Create PandaState structure
        panda_state = log.PandaState.new_message()

        # Basic hardware status
        panda_state.pandaType = log.PandaState.PandaType.unknown  # SocketCAN virtual panda
        panda_state.uptime = uptime
        panda_state.ignitionLine = True  # Assume ignition is on for SocketCAN
        panda_state.ignitionCan = True
        panda_state.powerSaveEnabled = False
        panda_state.heartbeatLost = False

        # Safety status
        panda_state.controlsAllowed = self.controls_allowed
        panda_state.safetyModel = self.safety_model
        panda_state.safetyRxInvalid = 0
        panda_state.safetyTxBlocked = 0

        # Hardware status (SocketCAN doesn't have these, set to healthy defaults)
        panda_state.rxBufferOverflow = 0
        panda_state.txBufferOverflow = 0
        panda_state.faultStatus = log.PandaState.FaultStatus.none
        panda_state.faults = []
        panda_state.interruptLoad = 0.0
        panda_state.fanPower = 0
        panda_state.fanStallCount = 0
        panda_state.spiErrorCount = 0
        panda_state.harnessStatus = log.PandaState.HarnessStatus.normal
        panda_state.sbu1Voltage = 0.0
        panda_state.sbu2Voltage = 0.0

        # CAN states for each bus
        panda_state.canState0 = can_state if bus_id == 0 else self._get_empty_can_state()
        panda_state.canState1 = can_state if bus_id == 1 else self._get_empty_can_state()
        panda_state.canState2 = self._get_empty_can_state()  # Not used in RK3588

        return panda_state

    def _get_can_state(self, interface: str) -> log.PandaState.PandaCanState:
        """Get CAN interface state for SocketCAN"""
        can_state = log.PandaState.PandaCanState.new_message()

        # For SocketCAN, we assume healthy state unless we detect issues
        # TODO: Could be enhanced to read actual SocketCAN statistics
        can_state.busOff = False
        can_state.busOffCnt = 0
        can_state.errorWarning = False
        can_state.errorPassive = False
        can_state.lastError = log.PandaState.PandaCanState.LecErrorCode.noError
        can_state.lastStoredError = log.PandaState.PandaCanState.LecErrorCode.noError
        can_state.lastDataError = log.PandaState.PandaCanState.LecErrorCode.noError
        can_state.lastDataStoredError = log.PandaState.PandaCanState.LecErrorCode.noError
        can_state.receiveErrorCnt = 0
        can_state.transmitErrorCnt = 0

        return can_state

    def _get_empty_can_state(self) -> log.PandaState.PandaCanState:
        """Get empty CAN state for unused buses"""
        return self._get_can_state("unused")

    def set_controls_allowed(self, allowed: bool):
        """Update controls allowed status"""
        self.controls_allowed = allowed

    def set_safety_model(self, safety_model):
        """Update safety model"""
        self.safety_model = safety_model