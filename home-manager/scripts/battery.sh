#!/bin/bash
# Usage: battery 60|80|100   (no argument: show current limit)
set -eu

f=$(ls /sys/class/power_supply/BAT*/charge_control_end_threshold 2>/dev/null | head -n1)
[ -n "$f" ] || { echo "Charge limit not supported on this machine." >&2; exit 1; }

case "${1:-}" in
    60|80|100) echo "$1" | sudo tee "$f" >/dev/null && echo "Limit set to $1%" ;;
    "")        echo "Current limit: $(cat "$f")%" ;;
    *)         echo "Usage: battery [60|80|100]" >&2; exit 2 ;;
esac
