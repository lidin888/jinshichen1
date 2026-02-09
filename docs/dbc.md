
# EnhancedOpenPilot DBC Documentation

This document describes the structure and purpose of the DBC (Database CAN) files used in EnhancedOpenPilot.

## Overview

EnhancedOpenPilot uses DBC files to decode signals from the vehicle's CAN bus and to generate messages for vehicle control. These files are located in `opendbc/` and are essential for vehicle integration.

## Files Structure

*   `opendbc/can/dbc_out/`: Generated DBC files.
*   `opendbc/generator/`: Scripts to generate DBC files from the message dictionary.

## BYD Atto 3 Implementation

The **BYD Atto 3** implementation is now complete and actively maintained.
Key modifications include:

*   **Signals**: Added support for steering, gas, brake, and button event signals.
*   **Safety**: Enhanced checks for torque limits and counter validation.
*   **Architecture**: fully integrated with the BrownPanda framework.
*   **Missing Files**: During the recent audit, `mpc_fool.c/.h` were identified as critical missing components for the fool logic implementation.

## Message Classification

For detailed message classification strategies, please refer to [dbc_message_classification.md](dbc_message_classification.md).
