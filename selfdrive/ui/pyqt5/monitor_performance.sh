#!/bin/bash
# Monitor PyQt5 UI performance during parallel testing

echo "╔════════════════════════════════════════════════════════════╗"
echo "║      Phase 5 - PyQt5 UI Performance Monitor                ║"
echo "╚════════════════════════════════════════════════════════════╝"
echo ""

# Check if both UIs are running
echo "1. Checking process status..."
echo ""

C_UI_PID=$(pgrep -f "selfdrive/ui/ui" | head -1)
PY_UI_PID=$(pgrep -f "pyqt5_ui" | head -1)

if [ -n "$C_UI_PID" ]; then
    echo "   ✅ C++ UI running (PID: $C_UI_PID)"
else
    echo "   ❌ C++ UI not running"
fi

if [ -n "$PY_UI_PID" ]; then
    echo "   ✅ PyQt5 UI running (PID: $PY_UI_PID)"
else
    echo "   ❌ PyQt5 UI not running"
    echo ""
    echo "   Start with: sudo systemctl restart comma"
    exit 1
fi

echo ""
echo "2. Performance monitoring (Ctrl+C to stop)..."
echo "   Time       | PyQt5 CPU | PyQt5 MEM | C++ CPU | C++ MEM | Thermal"
echo "   -----------|-----------|-----------|---------|---------|--------"

# Log file
LOG_FILE="/tmp/pyqt5_performance_$(date +%Y%m%d_%H%M%S).log"
echo "Logging to: $LOG_FILE"
echo ""

# Monitor loop
while true; do
    TIMESTAMP=$(date +%H:%M:%S)

    # PyQt5 UI stats
    if [ -n "$PY_UI_PID" ]; then
        PY_CPU=$(ps -p $PY_UI_PID -o %cpu= 2>/dev/null | tr -d ' ' || echo "0")
        PY_MEM=$(ps -p $PY_UI_PID -o rss= 2>/dev/null | awk '{print $1/1024}' || echo "0")
        PY_MEM=$(printf "%.0f" $PY_MEM)
    else
        PY_CPU="--"
        PY_MEM="--"
    fi

    # C++ UI stats
    if [ -n "$C_UI_PID" ]; then
        C_CPU=$(ps -p $C_UI_PID -o %cpu= 2>/dev/null | tr -d ' ' || echo "0")
        C_MEM=$(ps -p $C_UI_PID -o rss= 2>/dev/null | awk '{print $1/1024}' || echo "0")
        C_MEM=$(printf "%.0f" $C_MEM)
    else
        C_CPU="--"
        C_MEM="--"
    fi

    # Thermal
    if [ -f /sys/class/thermal/thermal_zone0/temp ]; then
        TEMP=$(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null | awk '{printf "%.1f", $1/1000}')
    else
        TEMP="--"
    fi

    # Display and log
    OUTPUT=$(printf "   %s | %6s%% | %7sMB | %5s%% | %5sMB | %5s°C" \
             "$TIMESTAMP" "$PY_CPU" "$PY_MEM" "$C_CPU" "$C_MEM" "$TEMP")

    echo "$OUTPUT"
    echo "$TIMESTAMP,$PY_CPU,$PY_MEM,$C_CPU,$C_MEM,$TEMP" >> "$LOG_FILE"

    sleep 5

    # Check if processes still alive
    if ! ps -p $PY_UI_PID > /dev/null 2>&1; then
        echo ""
        echo "   ⚠️  PyQt5 UI process died!"
        break
    fi
done

echo ""
echo "╔════════════════════════════════════════════════════════════╗"
echo "║      Performance log saved to:                             ║"
echo "║      $LOG_FILE"
echo "╚════════════════════════════════════════════════════════════╝"
