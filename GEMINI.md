# GEMINI.md

## Project Overview

This project is **EnhancedOpenPilot**, a specialized fork of the open-source driver-assistance system, **openpilot**. It is designed to run on **RK3588-based hardware** (e.g., Orange Pi 5, Khadas Edge 2) and integrates with the **BrownPanda** Chinese EV framework.

The primary goal of EnhancedOpenPilot is to provide advanced driver-assistance features for a specific set of vehicles, with a focus on Chinese electric vehicles and Teslas. It features a robust **6-camera vision pipeline** optimized for the RK3588 NPU.

The software is written in a combination of Python and C++, and uses the SCons build system.

## Building and Running

### Building

The project uses SCons for building. The main build script is `SConstruct`. To build the project, run the following command from the root directory:

```bash
scons
```

There are several build options available, which can be viewed in the `SConstruct` file. For example, to build in release mode, you can use:

```bash
scons --minimal
```

### Running

The main entry point for the application is `system/manager/manager.py`. To run the software, use the `launch_openpilot.sh` script:

```bash
./launch_openpilot.sh
```

## Development Conventions

### C++

*   The project uses `clang-tidy` to enforce C++ code quality. The configuration is in the `.clang-tidy` file.
*   The checks are focused on bug prevention, performance, and modernization.

### Python and Cython

*   The project follows the common Python convention of using 2 spaces for indentation, as specified in the `.editorconfig` file.
*   The project uses Cython to optimize Python code.

## Key Files and Directories

*   `SConstruct`: The main build script for the SCons build system.
*   `launch_openpilot.sh`: The script to launch the EnhancedOpenPilot software.
*   `README.md`: The main documentation file for the project.
*   `GEMINI.md`: This file, which provides a quick overview of the project for Gemini.
*   `cereal/`: Contains the schema definitions for the data serialization format used in openpilot.
*   `common/`: Contains common utilities and helper functions.
*   `docs/`: Contains documentation for the project.
*   `opendbc/`: Contains the database of CAN messages for various car models.
*   `selfdrive/`: The main source code for the openpilot software.
*   `system/`: Contains system-level services and daemons.
*   `third_party/`: Contains third-party libraries and dependencies.
*   `tools/`: Contains various tools for development and debugging.
