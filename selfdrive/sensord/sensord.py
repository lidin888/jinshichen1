#!/usr/bin/env python3
import time
import threading

import cereal.messaging as messaging
from cereal.services import SERVICE_LIST
from openpilot.common.realtime import config_realtime_process, Ratekeeper, LITTLE_CORES
from openpilot.common.swaglog import cloudlog

from openpilot.system.hardware import HARDWARE
from openpilot.selfdrive.sensord.sensors.i2c_sensor import Sensor

# RK3588 polling sensors share a common I2C bus
from openpilot.selfdrive.sensord.sensors.bm8563_rtc import BM8563_RTC
from openpilot.selfdrive.sensord.sensors.bmm150_magn import BMM150_Magn
from openpilot.selfdrive.sensord.sensors.bh1750_light import BH1750_Light
from openpilot.selfdrive.sensord.sensors.lsm6ds3_accel_poll import LSM6DS3_Accel_Poll
from openpilot.selfdrive.sensord.sensors.lsm6ds3_gyro_poll import LSM6DS3_Gyro_Poll
from openpilot.selfdrive.sensord.sensors.rk3588_temp import RK3588_Temp

I2C_BUS_SENSORS = HARDWARE.get_sensor_i2c_bus()


def polling_loop(sensor: Sensor, service: str, event: threading.Event) -> None:
  pm = messaging.PubMaster([service])
  rk = Ratekeeper(SERVICE_LIST[service].frequency, print_delay_threshold=None)
  while not event.is_set():
    try:
      # Use polling-aware get_event for new sensors
      if hasattr(sensor, 'get_event_polling'):
        evt = sensor.get_event_polling()
      else:
        evt = sensor.get_event()

      if not sensor.is_data_valid():
        continue
      msg = messaging.new_message(service, valid=True)
      setattr(msg, service, evt)
      pm.send(service, msg)
    except Sensor.DataNotReady:
      continue  # Skip this cycle for polling sensors
    except Exception:
      cloudlog.exception(f"Error in {service} polling loop")
    rk.keep_time()

def main() -> None:
  # Run on little cores (A55) for IMU polling - support function, energy efficient
  config_realtime_process(LITTLE_CORES, 1)

  # RK3588 hardware with I2C0 polling sensors - dedicated configuration
  sensors_cfg = [
    (LSM6DS3_Accel_Poll(I2C_BUS_SENSORS), "accelerometer", False),  # LSM6DS3 accelerometer polling
    (LSM6DS3_Gyro_Poll(I2C_BUS_SENSORS), "gyroscope", False),       # LSM6DS3 gyroscope polling
    (RK3588_Temp(I2C_BUS_SENSORS), "temperatureSensor", False),     # RK3588 SoC temperature
    (BMM150_Magn(I2C_BUS_SENSORS), "magnetometer", False),          # BMM150 magnetometer polling
    (BH1750_Light(I2C_BUS_SENSORS), "lightSensor", False),          # BH1750 ambient light sensor polling
  ]

  # Initialize RTC separately for time synchronization (no service publication needed)
  try:
    rtc_sensor = BM8563_RTC(I2C_BUS_SENSORS)
    rtc_sensor.init()
    cloudlog.info("BM8563 RTC initialized for time synchronization")
  except Exception as e:
    cloudlog.warning(f"RTC initialization failed: {e}")

  cloudlog.info("RK3588 polling sensors initialized: LSM6DS3_Accel_Poll, LSM6DS3_Gyro_Poll, BMM150_Magn, RK3588_Temp")

  # Reset sensors
  for sensor, _, _ in sensors_cfg:
    try:
      sensor.reset()
    except Exception:
      cloudlog.exception(f"Error initializing {sensor} sensor")

  # Initialize sensors and start polling threads
  exit_event = threading.Event()
  threads = []

  for sensor, service, interrupt in sensors_cfg:
    try:
      sensor.init()
      # All RK3588 sensors are polling-mode (interrupt=False)
      threads.append(threading.Thread(
        target=polling_loop,
        args=(sensor, service, exit_event),
        daemon=True
      ))
    except Exception:
      cloudlog.exception(f"Error initializing {service} sensor")

  try:
    for t in threads:
      t.start()
    while any(t.is_alive() for t in threads):
      time.sleep(1)
  except KeyboardInterrupt:
    pass
  finally:
    exit_event.set()
    for t in threads:
      if t.is_alive():
        t.join()

    for sensor, _, _ in sensors_cfg:
      try:
        sensor.shutdown()
      except Exception:
        cloudlog.exception("Error shutting down sensor")

if __name__ == "__main__":
  main()
