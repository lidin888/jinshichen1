#!/usr/bin/env python3
import dbus
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib
import logging
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

# Standard BlueZ D-Bus identifiers
BLUEZ_SERVICE_NAME = 'org.bluez'
GATT_MANAGER_IFACE = 'org.bluez.GattManager1'
DBUS_OM_IFACE = 'org.freedesktop.DBus.ObjectManager'
DBUS_PROP_IFACE = 'org.freedesktop.DBus.Properties'
GATT_SERVICE_IFACE = 'org.bluez.GattService1'
GATT_CHRC_IFACE = 'org.bluez.GattCharacteristic1'
GATT_DESC_IFACE = 'org.bluez.GattDescriptor1'
LE_ADVERTISING_MANAGER_IFACE = 'org.bluez.LEAdvertisingManager1'
LE_ADVERTISEMENT_IFACE = 'org.bluez.LEAdvertisement1'


class GattApplication(dbus.service.Object):
  """A GATT Application containing multiple services."""

  def __init__(self, bus):
    self.path = '/'
    self.services = []
    dbus.service.Object.__init__(self, bus, self.path)

  def add_service(self, service):
    self.services.append(service)

  def get_path(self):
    return dbus.ObjectPath(self.path)

  @dbus.service.method(DBUS_OM_IFACE, out_signature='a{oa{sa{sv}}}')
  def GetManagedObjects(self):
    response = {}
    for service in self.services:
      response[service.get_path()] = service.get_properties()
      for chrc in service.get_characteristics():
        response[chrc.get_path()] = chrc.get_properties()
        for desc in chrc.get_descriptors():
          response[desc.get_path()] = desc.get_properties()
    return response


class GattService(dbus.service.Object):
  """Base class for a GATT Service."""

  PATH_BASE = '/org/bluez/enhancedopenpilot/service'

  def __init__(self, bus, index, uuid, primary):
    self.path = f"{self.PATH_BASE}{index}"
    self.bus = bus
    self.uuid = uuid
    self.primary = primary
    self.characteristics = []
    dbus.service.Object.__init__(self, bus, self.path)

  def get_properties(self):
    return {GATT_SERVICE_IFACE: {'UUID': self.uuid, 'Primary': self.primary, 'Characteristics': dbus.Array(self.get_characteristic_paths(), signature='o')}}

  def get_path(self):
    return dbus.ObjectPath(self.path)

  def add_characteristic(self, characteristic):
    self.characteristics.append(characteristic)

  def get_characteristic_paths(self):
    return [chrc.get_path() for chrc in self.characteristics]

  def get_characteristics(self):
    return self.characteristics


class GattCharacteristic(dbus.service.Object):
  """Base class for a GATT Characteristic."""

  def __init__(self, bus, index, uuid, flags, service):
    self.path = f"{service.path}/char{index}"
    self.bus = bus
    self.uuid = uuid
    self.service = service
    self.flags = flags
    self.descriptors = []
    dbus.service.Object.__init__(self, bus, self.path)

  def get_properties(self):
    return {
      GATT_CHRC_IFACE: {
        'Service': self.service.get_path(),
        'UUID': self.uuid,
        'Flags': self.flags,
        'Descriptors': dbus.Array(self.get_descriptor_paths(), signature='o'),
      }
    }

  def get_path(self):
    return dbus.ObjectPath(self.path)

  def add_descriptor(self, descriptor):
    self.descriptors.append(descriptor)

  def get_descriptor_paths(self):
    return [desc.get_path() for desc in self.descriptors]

  def get_descriptors(self):
    return self.descriptors

  @dbus.service.method(GATT_CHRC_IFACE, in_signature='a{sv}', out_signature='ay')
  def ReadValue(self, options):
    raise NotImplementedError()

  @dbus.service.method(GATT_CHRC_IFACE, in_signature='aya{sv}')
  def WriteValue(self, value, options):
    raise NotImplementedError()

  @dbus.service.method(GATT_CHRC_IFACE)
  def StartNotify(self):
    raise NotImplementedError()

  @dbus.service.method(GATT_CHRC_IFACE)
  def StopNotify(self):
    raise NotImplementedError()

  @dbus.service.signal(DBUS_PROP_IFACE, signature='sa{sv}as')
  def PropertiesChanged(self, interface, changed, invalidated):
    pass


class Advertisement(dbus.service.Object):
  """Base class for LE Advertisement."""

  PATH_BASE = '/org/bluez/enhancedopenpilot/advertisement'

  def __init__(self, bus, index, ad_type, name='EnhancedOpenPilot'):
    self.path = f"{self.PATH_BASE}{index}"
    self.bus = bus
    self.ad_type = ad_type
    self.service_uuids = []
    self.local_name = name
    self.include_tx_power = True
    dbus.service.Object.__init__(self, bus, self.path)

  def get_properties(self):
    properties = {'Type': self.ad_type}
    if self.service_uuids:
      properties['ServiceUUIDs'] = dbus.Array(self.service_uuids, signature='s')
    if self.local_name:
      properties['LocalName'] = dbus.String(self.local_name)
    properties['IncludeTxPower'] = dbus.Boolean(self.include_tx_power)
    return {LE_ADVERTISEMENT_IFACE: properties}

  def get_path(self):
    return dbus.ObjectPath(self.path)

  @dbus.service.method(DBUS_PROP_IFACE, in_signature='s', out_signature='a{sv}')
  def GetAll(self, interface):
    if interface != LE_ADVERTISEMENT_IFACE:
      raise dbus.exceptions.DBusException('org.freedesktop.DBus.Error.InvalidArgs', 'Unknown interface')
    return self.get_properties()[LE_ADVERTISEMENT_IFACE]

  @dbus.service.method(LE_ADVERTISEMENT_IFACE, in_signature='', out_signature='')
  def Release(self):
    logger.info('Advertisement released')
