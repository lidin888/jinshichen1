# RK3588 Native C++ Code

This directory contains RK3588-specific native (C++) implementations.

## Files

- **rga_pool.cc** - RGA hardware acceleration (C++ implementation)
- **rga_pool.h** - Header for rga_pool.cc

## Usage

These files are compiled as part of the native vision pipeline via SCons.

Python code should import from:
- `openpilot.common.hardware.rk3588.acceleration.rga` (Python API)

C++ code should include:
- `#include "common/hardware/rk3588/native/rga_pool.h"`

## Build

Compiled by SCons build system. See parent directory's SConscript.
