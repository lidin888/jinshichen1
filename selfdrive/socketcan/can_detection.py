"""
CAN interface detection for RK3588 platform
"""
import subprocess
import os

def detect_socketcan_interfaces():
    """Detect available SocketCAN interfaces on RK3588"""
    interfaces = []

    try:
        # Use ip command to list CAN interfaces
        result = subprocess.run(['ip', 'link', 'show', 'type', 'can'],
                              capture_output=True, text=True, check=True)

        for line in result.stdout.split('\n'):
            if 'can' in line and ':' in line:
                # Extract interface name (e.g., "2: can0: <NOARP,UP,LOWER_UP>")
                interface = line.split(':')[1].strip()
                if interface.startswith('can'):
                    interfaces.append(interface)
    except subprocess.CalledProcessError:
        # Fallback: check standard RK3588 CAN interfaces
        for can_if in ['can0', 'can1']:
            if os.path.exists(f'/sys/class/net/{can_if}'):
                interfaces.append(can_if)

    return interfaces

def is_can_interface_up(interface):
    """Check if CAN interface is up and operational"""
    try:
        result = subprocess.run(['ip', 'link', 'show', interface],
                              capture_output=True, text=True, check=True)
        return 'UP' in result.stdout and 'LOWER_UP' in result.stdout
    except subprocess.CalledProcessError:
        return False

def get_can_interface_status():
    """Get status of all CAN interfaces"""
    interfaces = detect_socketcan_interfaces()
    status = {}

    for interface in interfaces:
        status[interface] = {
            'up': is_can_interface_up(interface),
            'exists': os.path.exists(f'/sys/class/net/{interface}')
        }

    return status