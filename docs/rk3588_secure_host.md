# RK3588 Secure Host Helper

`scripts/rk3588_secure_host.sh` lives in `EnhancedOpenpilot/scripts` and locks an RK3588/RK3588S2 host so that only UVC cameras and OpenBLT flashing hardware enumerate over USB while SSH access is limited to your approved key.

## Modes

* `--lock` (default) – installs the USB deny rules, disables `adb`/`getty` services, enforces SSH public‑key auth, and records state in `/var/lib/rk3588-secure`.
* `--unlock` – removes the deny rules, re-enables masked services, restores `/etc/ssh/sshd_config`, and clears the state cache.
* `--status` – prints the current state plus any masked services.
* `--flash` – compiles OpenBLT’s BootCommander (if needed) from `~/openblt/Host/Source/BootCommander` and flashes the newest SREC/S19/SX/MOT image under `~/tc275_freertos` (or the `--image` you provide).

All modes must be run as root (`sudo`).

## Typical Flow

1. Copy your host PC’s SSH public key onto the LubanCat (or pass `--ssh-key /path/to/key.pub`).
2. Run `sudo ./rk3588_secure_host.sh --lock --ssh-user root --ssh-key /root/.ssh/id_ed25519.pub`.
   * USB devices are rejected unless they are UVC (`ID_USB_INTERFACES` `0x0e`) or an OpenBLT VID (1d6b/16d0/15a2/03eb/0483/2207).
   * `adb`/`adbd` and the default `getty` consoles are masked so physical keyboards, ADB shells, and serial consoles cannot be used.
   * `/etc/ssh/sshd_config` is backed up to `/etc/ssh/sshd_config.rk3588-secure.bak` and rewritten to disable password & challenge auth.
3. From a host that owns the private key, SSH in and call `sudo ./rk3588_secure_host.sh --flash --image /path/to/firmware.srec` when you need to update the TC275.
   * Add extra BootCommander arguments with `--boot-opt` (repeat as needed) and wipe the defaults via `--clear-boot-opts`.
   * Replace the OpenBLT or tc275 roots with `--openblt-root` / `--tc275-root` if your layout differs.
4. When physical access is safe again, unlock via `sudo ./rk3588_secure_host.sh --unlock`.

## Integration Pointers

* EnhancedOpenpilot components can shell out to the script directly (e.g., gate SSH unlock flows on existing key verification before running with `--unlock`).
* The script keeps all of its state under `/var/lib/rk3588-secure`; wipe this directory if you need to reset manually.
* BootCommander builds are cached in `~/openblt/Host/Source/BootCommander/build`. Delete that directory to force a rebuild.

## Safety Notes

* If you rely on additional USB peripherals (LiDAR, CAN adapters, etc.), add their VID/PID to `ALLOWED_OPENBLT_VENDORS` inside the script before locking.
* Physical tamper protection (epoxying unused ports, removing spare USB headers) is still recommended because a determined attacker with physical access can bypass software-only controls.
* Keep an offline copy of your sshd config. If `/etc/ssh/sshd_config.rk3588-secure.bak` disappears, unlocking will fall back to the default packaged config.
