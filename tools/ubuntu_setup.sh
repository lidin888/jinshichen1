#!/usr/bin/env bash

set -e

DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" >/dev/null && pwd )"

# NOTE: keep this minimal; shared across automated setup scripts.

"$DIR"/install_ubuntu_dependencies.sh
"$DIR"/install_python_dependencies.sh
