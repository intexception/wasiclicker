#!/bin/bash
xhost +local:root 2>/dev/null

doas env \
  DISPLAY="$DISPLAY" \
  XAUTHORITY="$XAUTHORITY" \
  WAYLAND_DISPLAY="$WAYLAND_DISPLAY" \
  XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" \
  QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-xcb}" \
  /home/nquantum/Documents/coding/wasiclicker/.venv/bin/python main.py