#!/bin/bash
# Verify big core allocation for safety-critical daemons
# Usage: ./scripts/verify_big_core_allocation.sh

set -e

echo "====================================================================="
echo "Big Core Allocation Verification"
echo "====================================================================="
echo ""

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

check_daemon_affinity() {
    local daemon_name=$1
    local expected_cores=$2

    # Find PID
    PID=$(pgrep -f "$daemon_name" | head -1)

    if [ -z "$PID" ]; then
        echo -e "${YELLOW}⚠️  $daemon_name${NC}: NOT RUNNING"
        return
    fi

    # Get actual affinity
    ACTUAL=$(taskset -cp $PID 2>/dev/null | grep -oP "list: \K.*")

    if [ -z "$ACTUAL" ]; then
        echo -e "${RED}❌ $daemon_name${NC}: Cannot read affinity (PID: $PID)"
        return
    fi

    # Check if matches expected
    if [[ "$ACTUAL" == *"$expected_cores"* ]]; then
        echo -e "${GREEN}✅ $daemon_name${NC}: Cores $ACTUAL (PID: $PID, Priority: $(chrt -p $PID 2>/dev/null | grep -oP 'priority: \K.*' || echo 'N/A'))"
    else
        echo -e "${RED}❌ $daemon_name${NC}: Expected cores $expected_cores, got $ACTUAL (PID: $PID)"
    fi
}

echo "ASIL-B Perception (BIG Cores 4,6,7, Priority 51-53)"
echo "---------------------------------------------------------------------"
check_daemon_affinity "stereod" "6,7"
check_daemon_affinity "voxeld" "4"
check_daemon_affinity "trackd" "4"
echo ""

echo "ASIL-D Control (BIG Cores 4-7, Priority 53+) - Already Configured"
echo "---------------------------------------------------------------------"
check_daemon_affinity "controlsd" "4,5,6,7"
check_daemon_affinity "card" "4,5,6,7"
check_daemon_affinity "modeld" "4,5,6,7"
echo ""

echo "QM Non-Safety (LITTLE Cores 0-3, Priority 5)"
echo "---------------------------------------------------------------------"
check_daemon_affinity "gridd" "0,1,2,3"
check_daemon_affinity "groundd" "0,1,2,3"
check_daemon_affinity "sensord" "0,1,2,3"
check_daemon_affinity "locationd" "0,1,2,3"
echo ""

echo "====================================================================="
echo "Core Utilization Summary"
echo "====================================================================="
echo ""

# Show per-core CPU usage
if command -v mpstat &> /dev/null; then
    echo "Per-Core CPU Usage (5 second average):"
    mpstat -P ALL 1 5 | tail -8
else
    echo "Install sysstat for per-core CPU monitoring: sudo apt-get install sysstat"
fi

echo ""
echo "====================================================================="
echo "Verification Complete"
echo "====================================================================="
echo ""
echo "Expected allocation:"
echo "  BIG Core 4:    voxeld, trackd (ASIL-B)"
echo "  BIG Core 5:    controlsd, card (ASIL-D/C)"
echo "  BIG Core 6-7:  stereod, modeld (ASIL-B)"
echo "  LITTLE 0-3:    gridd, groundd, sensord, locationd (QM)"
echo ""
echo "To monitor real-time: htop (press 't' for tree view)"
echo "To test latency: cyclictest -p 99 -m -c 4 -i 10000 -l 10000"
echo ""
