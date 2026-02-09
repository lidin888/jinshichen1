#!/usr/bin/env python3
import dbus
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib
import logging
import sys

from .ble_manager import GattApplication, Advertisement, BLUEZ_SERVICE_NAME, GATT_MANAGER_IFACE, LE_ADVERTISING_MANAGER_IFACE, DBUS_OM_IFACE

# Import services
from .services.elm327 import ELM327Service

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("bluetoothd")


class BluetoothDaemon:
  def __init__(self):
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    self.bus = dbus.SystemBus()
    self.mainloop = GLib.MainLoop()

    self.adapter = self._find_adapter()
    if not self.adapter:
      logger.error('Bluetooth adapter not found')
      sys.exit(1)

    self.app = GattApplication(self.bus)
    self.adv = Advertisement(self.bus, 0, 'peripheral', name='EnhancedOpenPilot-BLE')

    # Register services
    self._setup_services()

  def _find_adapter(self):
    remote_om = dbus.Interface(self.bus.get_object(BLUEZ_SERVICE_NAME, '/'), DBUS_OM_IFACE)
    objects = remote_om.GetManagedObjects()
    for o, props in objects.items():
      if GATT_MANAGER_IFACE in props.keys():
        return o
    return None

  def _setup_services(self):
    # ELM327 Service (for diagnostics)
    elm_service = ELM327Service(self.bus, 0)
    self.app.add_service(elm_service)
    self.adv.service_uuids.append(elm_service.uuid)

  def _register_callback(self):
    logger.info('GATT application and advertisement registered')

  def _register_error(self, error):
    logger.error(f'Failed to register: {error}')
    self.mainloop.quit()

  def run(self):
    service_manager = dbus.Interface(self.bus.get_object(BLUEZ_SERVICE_NAME, self.adapter), GATT_MANAGER_IFACE)
    ad_manager = dbus.Interface(self.bus.get_object(BLUEZ_SERVICE_NAME, self.adapter), LE_ADVERTISING_MANAGER_IFACE)

    service_manager.RegisterApplication(self.app.get_path(), {}, reply_handler=self._register_callback, error_handler=self._register_error)

    ad_manager.RegisterAdvertisement(self.adv.get_path(), {}, reply_handler=self._register_callback, error_handler=self._register_error)

    logger.info('Bluetooth daemon started - Multiple services ready')
    try:
      self.mainloop.run()
    except KeyboardInterrupt:
      self.mainloop.quit()


if __name__ == '__main__':
  daemon = BluetoothDaemon()
  daemon.run()
