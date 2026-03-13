#!/usr/bin/env python3
"""
WasiClicker - Autoclicker for Wayland KDE

Usage:
    python main.py

Requirements:
    pip install PyQt6 evdev
    User must be in the 'input' group (or run with doas)
    See setup_udev.sh for automated setup
"""

import os
import sys

# wayland backend for qt
if "WAYLAND_DISPLAY" in os.environ:
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland")


def main():
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtGui import QFont

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("WasiClicker")
    app.setApplicationVersion("0.0.1")

    font = QFont("Inter", 10)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(font)

    from main_window import MainWindow

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
