from ..ble_manager import GattService, GattCharacteristic
import dbus
import logging

logger = logging.getLogger(__name__)

# Nordic UART Service (NUS) UUIDs - used for ELM327 emulation
UART_SERVICE_UUID = '6E400001-B5A3-F393-E0A9-E50E24DCCA9E'
UART_RX_CHAR_UUID = '6E400002-B5A3-F393-E0A9-E50E24DCCA9E'
UART_TX_CHAR_UUID = '6E400003-B5A3-F393-E0A9-E50E24DCCA9E'


class ELM327Service(GattService):
  def __init__(self, bus, index):
    super().__init__(bus, index, UART_SERVICE_UUID, True)
    self.tx_char = TxCharacteristic(bus, 0, self)
    self.add_characteristic(self.tx_char)
    self.add_characteristic(RxCharacteristic(bus, 1, self, self.tx_char))


class TxCharacteristic(GattCharacteristic):
  def __init__(self, bus, index, service):
    super().__init__(bus, index, UART_TX_CHAR_UUID, ['notify'], service)
    self.notifying = False

  def StartNotify(self):
    self.notifying = True

  def StopNotify(self):
    self.notifying = False

  def send_data(self, data):
    if self.notifying:
      value = [dbus.Byte(c) for c in data.encode('utf-8')]
      self.PropertiesChanged('org.bluez.GattCharacteristic1', {'Value': value}, [])


class RxCharacteristic(GattCharacteristic):
  def __init__(self, bus, index, service, tx_char):
    super().__init__(bus, index, UART_RX_CHAR_UUID, ['write', 'write-without-response'], service)
    self.tx_char = tx_char
    # This would typically connect to a separate ELM327 handler process via IPC
    # For now, we'll implement a stub or link it.
    from openpilot.selfdrive.elm327d.elm327d import ELM327SocketCANBridge

    self.handler = ELM327SocketCANBridge().process_elm_command

  def WriteValue(self, value, options):
    data = ''.join([chr(byte) for byte in value])
    response = self.handler(data.strip())
    self.tx_char.send_data(response + '\r\n>')
