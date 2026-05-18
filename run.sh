#!/bin/bash
echo "============================================"
echo " ArduPilot Flight Log Analyzer"
echo " Checking dependencies..."
echo "============================================"

# Check Python
if ! command -v python3 &>/dev/null; then
    echo "ERROR: python3 not found."
    echo "Install it from https://python.org or via your package manager."
    exit 1
fi

echo "Python found: $(python3 --version)"
echo ""
echo "Installing / checking required packages..."
python3 -m pip install pandas numpy matplotlib reportlab --quiet

# Try optional drag-and-drop
python3 -m pip install tkinterdnd2 --quiet 2>/dev/null && echo "Drag-and-drop enabled." || echo "(Drag-and-drop not available — use Browse button instead)"

echo ""
echo "Starting application..."
cd "$(dirname "$0")"
python3 main.py
