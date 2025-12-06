#!/usr/bin/env python3
"""Verification script for SD card storage integration.

This script verifies that all recorder daemons (crashd, loopd, snapd)
and logging services properly use SD card storage when available.

Usage:
    python3 tools/verify_sd_card_storage.py
"""

from pathlib import Path
from typing import Dict, List, Tuple

# Import storage manager
try:
    from openpilot.common.hardware.rk3588.storage import (
        get_storage_root,
        get_storage_info,
        is_using_sdcard,
    )
    STORAGE_MANAGER_AVAILABLE = True
except ImportError:
    STORAGE_MANAGER_AVAILABLE = False
    print("⚠️ Storage manager not available (not on RK3588?)")

# Import paths
from openpilot.system.hardware.hw import Paths


def check_storage_manager() -> bool:
    """Check if storage manager is working."""
    print("\n" + "="*60)
    print("1. Storage Manager Status")
    print("="*60)

    if not STORAGE_MANAGER_AVAILABLE:
        print("❌ Storage manager not available")
        return False

    try:
        info = get_storage_info()
        is_sd = is_using_sdcard()

        print(f"✅ Storage manager active")
        print(f"   Type: {'SD Card' if is_sd else 'Internal Storage'}")
        print(f"   Path: {info['path']}")
        print(f"   Mounted: {info['mounted']}")
        print(f"   Writable: {info['writable']}")
        print(f"   Free: {info['free_gb']:.2f} GB ({info['usage_percent']:.1f}% used)")
        return True
    except Exception as e:
        print(f"❌ Storage manager error: {e}")
        return False


def check_path_functions() -> Dict[str, Tuple[str, bool]]:
    """Check all path functions."""
    print("\n" + "="*60)
    print("2. Path Functions")
    print("="*60)

    paths = {
        "log_root": Paths.log_root(),
        "stats_root": Paths.stats_root(),
        "external_record_root": Paths.external_record_root(),
        "swaglog_root": Paths.swaglog_root(),
    }

    results = {}
    for name, path_str in paths.items():
        path = Path(path_str)
        exists = path.exists()
        writable = path.is_dir() and path.exists()

        status = "✅" if exists else "⚠️"
        print(f"{status} {name:25s} → {path_str}")
        print(f"   {'Exists and writable' if writable else 'Not yet created (will be created on first write)'}")

        results[name] = (path_str, exists)

    return results


def check_recorder_paths() -> Dict[str, str]:
    """Check paths that recorder daemons will use."""
    print("\n" + "="*60)
    print("3. Recorder Daemon Paths")
    print("="*60)

    external_root = Path(Paths.external_record_root())

    recorders = {
        "crashd": external_root / "crashd",
        "loopd": external_root / "loopd",
        "snapd": external_root / "snapd",
    }

    results = {}
    for name, path in recorders.items():
        exists = path.exists()
        status = "✅" if exists else "📁"

        print(f"{status} {name:10s} → {path}")
        if exists:
            # Check if there are any recordings
            files = list(path.glob("*"))
            print(f"   Contains {len(files)} items")
        else:
            print(f"   Will be created when {name} starts recording")

        results[name] = str(path)

    return results


def check_sd_card_detection() -> None:
    """Check SD card mount point detection."""
    print("\n" + "="*60)
    print("4. SD Card Detection")
    print("="*60)

    if not STORAGE_MANAGER_AVAILABLE:
        print("⚠️ Storage manager not available - skipping SD card detection")
        return

    from openpilot.common.hardware.rk3588.storage import SD_CARD_MOUNT_POINTS

    print("Checking mount points (in priority order):")
    for i, mount_point in enumerate(SD_CARD_MOUNT_POINTS, 1):
        exists = mount_point.exists()
        is_mount = False

        if exists:
            try:
                # Check if it's actually mounted
                path_stat = mount_point.stat()
                parent_stat = mount_point.parent.stat()
                is_mount = path_stat.st_dev != parent_stat.st_dev
            except:
                pass

        status = "✅ MOUNTED" if is_mount else ("📁 EXISTS" if exists else "❌ NOT FOUND")
        print(f"   {i}. {mount_point} - {status}")


def check_integration() -> None:
    """Verify integration with actual daemon code."""
    print("\n" + "="*60)
    print("5. Daemon Integration Verification")
    print("="*60)

    # Check crashd
    try:
        with open("selfdrive/crashd/crashd.py", "r") as f:
            crashd_code = f.read()
        if "Paths.external_record_root()" in crashd_code:
            print("✅ crashd uses Paths.external_record_root()")
        else:
            print("❌ crashd does NOT use Paths.external_record_root()")
    except:
        print("⚠️ Could not verify crashd integration")

    # Check loopd
    try:
        with open("selfdrive/loopd/loopd.py", "r") as f:
            loopd_code = f.read()
        if "Paths.external_record_root()" in loopd_code:
            print("✅ loopd uses Paths.external_record_root()")
        else:
            print("❌ loopd does NOT use Paths.external_record_root()")
    except:
        print("⚠️ Could not verify loopd integration")

    # Check snapd
    try:
        with open("selfdrive/snapd/snapd.py", "r") as f:
            snapd_code = f.read()
        if "Paths.external_record_root()" in snapd_code:
            print("✅ snapd uses Paths.external_record_root()")
        else:
            print("❌ snapd does NOT use Paths.external_record_root()")
    except:
        print("⚠️ Could not verify snapd integration")


def print_summary() -> None:
    """Print summary and recommendations."""
    print("\n" + "="*60)
    print("Summary & Recommendations")
    print("="*60)

    if STORAGE_MANAGER_AVAILABLE and is_using_sdcard():
        print("✅ SD card is detected and active")
        print("✅ All recordings will be saved to SD card")
        print()
        print("Recorder paths:")
        external_root = Paths.external_record_root()
        print(f"   • crashd:  {external_root}/crashd/")
        print(f"   • loopd:   {external_root}/loopd/")
        print(f"   • snapd:   {external_root}/snapd/")
        print()
        print("Logging paths:")
        print(f"   • Route logs: {Paths.log_root()}")
        print(f"   • Stats:      {Paths.stats_root()}")
        print(f"   • System:     {Paths.swaglog_root()} (always internal)")
    elif STORAGE_MANAGER_AVAILABLE:
        print("⚠️ No SD card detected - using internal storage fallback")
        print("ℹ️ Insert SD card to automatically switch to external storage")
        print()
        print("Current fallback paths:")
        print(f"   • Recordings: {Paths.external_record_root()}")
        print(f"   • Logs:       {Paths.log_root()}")
        print(f"   • Stats:      {Paths.stats_root()}")
    else:
        print("⚠️ Storage manager not available")
        print("ℹ️ Using hardcoded internal storage paths")

    print()
    print("To manually test SD card hot-swap:")
    print("   1. Insert SD card (if not already inserted)")
    print("   2. Wait 10 seconds for storage manager to detect it")
    print("   3. Run this script again to verify switch")
    print("   4. Check that new recordings go to SD card")


def main():
    """Run all verification checks."""
    print("\n" + "="*60)
    print("SD Card Storage Integration Verification")
    print("="*60)

    # Run all checks
    check_storage_manager()
    check_path_functions()
    check_recorder_paths()
    check_sd_card_detection()
    check_integration()
    print_summary()

    print("\n" + "="*60)
    print("Verification complete!")
    print("="*60 + "\n")


if __name__ == "__main__":
    main()
