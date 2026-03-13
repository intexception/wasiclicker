#!/bin/bash

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

xhost +local:root 2>/dev/null

doas env \
  DISPLAY="$DISPLAY" \
  XAUTHORITY="$XAUTHORITY" \
  WAYLAND_DISPLAY="$WAYLAND_DISPLAY" \
  XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" \
  QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-xcb}" \
  "$SCRIPT_DIR/.venv/bin/python" "$SCRIPT_DIR/main.py"