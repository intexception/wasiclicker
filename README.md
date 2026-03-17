# WasiClicker

A high-performance, Wayland compatible autoclicker built with Python, PyQt6, and evdev. Optimized for KDE/Wayland specifically on Arch Linux.

## Features

- **Wayland Compatibility**: Uses `evdev` to capture global hotkeys and `uinput` to simulate mouse events, bypassing Wayland's security restrictions on X11-style input simulation.
- **Dual Button Support**: Configure independent settings for Left and Right mouse buttons.
- **Human Patterns**: Sinusoidal CPS drift and fatigue simulation to mimic human clicking behavior.
- **Randomization**: Adjustable difference chance and strength for natural variability.
- **Profile Management**: Save and switch between multiple clicking configurations.
- **Modern UI**: Sleek, dark theme with a responsive GUI.

## Requirements

- Python 3.9+
- PyQt6
- python-evdev
- Linux with `uinput` support

## Installation

1. Clone the repository.
2. Install dependencies:
   ```bash
   pip install PyQt6 evdev
   ```
3. Set up permissions for `uinput` and input devices:
   ```bash
   doas bash setup_udev.sh
   # Or using sudo
   sudo bash setup_udev.sh
   ```
4. Log out and log back in to apply group changes.

## Usage

Run the application:
```bash
./run.sh
```
Or directly:
```bash
python main.py
```

## Configuration

Settings are stored in `~/.config/wasiclicker/profiles/`.

## License

The Unlicense
