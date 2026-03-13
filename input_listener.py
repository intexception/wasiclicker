"""
global input listener
captures hotkeys via evdev for wayland compatibility

scans all /dev/input devices for keyboards and mice, reads raw events in a background thread, and sends callbacks when bound keys/buttons are pressed
"""

import select
import threading
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set

import evdev
from evdev import InputDevice, categorize, ecodes

from PyQt6.QtCore import QObject, pyqtSignal


# ---------------------------------------------------------------------------
# key / button name mapping
# ---------------------------------------------------------------------------

# friendly names for common mouse buttons (found in most similar clickers)
MOUSE_BUTTON_NAMES = {
    ecodes.BTN_LEFT: "LeftClick",
    ecodes.BTN_RIGHT: "RightClick",
    ecodes.BTN_MIDDLE: "MiddleClick",
    ecodes.BTN_SIDE: "XButton1",
    ecodes.BTN_EXTRA: "XButton2",
    ecodes.BTN_FORWARD: "XButton2",
    ecodes.BTN_BACK: "XButton1",
}

MOUSE_NAME_TO_CODES = {}
for code, name in MOUSE_BUTTON_NAMES.items():
    MOUSE_NAME_TO_CODES.setdefault(name, []).append(code)


def code_to_name(code: int) -> str:
    if code in MOUSE_BUTTON_NAMES:
        return MOUSE_BUTTON_NAMES[code]
    name = ecodes.KEY.get(code, ecodes.BTN.get(code, None))
    if name:
        if isinstance(name, list):
            name = name[0]
        for prefix in ("KEY_", "BTN_"):
            if name.startswith(prefix):
                return name[len(prefix):]
        return name
    return f"Code_{code}"


def name_to_code(name: str) -> Optional[int]:
    # check mouse buttons first
    if name in MOUSE_NAME_TO_CODES:
        return MOUSE_NAME_TO_CODES[name][0]
    # try KEY_ prefix
    attr = f"KEY_{name.upper()}"
    code = getattr(ecodes, attr, None)
    if code is not None:
        return code
    # try BTN_ prefix
    attr = f"BTN_{name.upper()}"
    code = getattr(ecodes, attr, None)
    if code is not None:
        return code
    # try as-is
    code = getattr(ecodes, name, None)
    if code is not None:
        return code
    if name.startswith("Code_"):
        try:
            return int(name[5:])
        except ValueError:
            pass
    return None


# ---------------------------------------------------------------------------
# binding mode
# ---------------------------------------------------------------------------

class BindMode(Enum):
    TOGGLE = "toggle"
    HOLD = "hold"


# ---------------------------------------------------------------------------
# signals bridge for thread-safe Qt communication
# ---------------------------------------------------------------------------

class InputSignals(QObject):
    clicker_toggled = pyqtSignal(str, bool)
    key_captured = pyqtSignal(int)
    error = pyqtSignal(str)
    devices_found = pyqtSignal(int)


# ---------------------------------------------------------------------------
# listener
# ---------------------------------------------------------------------------

class InputListener(threading.Thread):
    """
    reads raw input events from all keyboard/mouse devices.

    bindings:
        set_binding("left", code=ecodes.BTN_SIDE, mode=BindMode.TOGGLE)
        set_binding("right", code=ecodes.KEY_F6, mode=BindMode.HOLD)
    """

    def __init__(self):
        super().__init__(daemon=True)
        self.signals = InputSignals()

        # binding config:
        #   side -> (code, mode)
        self._bindings: Dict[str, tuple] = {}
        self._bindings_lock = threading.Lock()

        # toggle state per side
        self._toggle_state: Dict[str, bool] = {"left": False, "right": False}

        # capture mode
        # when set, next key event is captured instead of being processed as a binding
        self._capture_mode = threading.Event()

        self._stop_event = threading.Event()

        # set of codes currently used as bindings (avoid feeding clicks back)
        self._bound_codes: Set[int] = set()

        # the uinput virtual mouse device fd
        # we skip events from this
        self._virtual_device_name = "wasiclicker-virtual-mouse"

    def set_binding(self, side: str, code: int, mode: BindMode):
        with self._bindings_lock:
            self._bindings[side] = (code, mode)
            self._bound_codes = {b[0] for b in self._bindings.values()}

    def get_binding(self, side: str) -> Optional[tuple]:
        with self._bindings_lock:
            return self._bindings.get(side)

    def start_capture(self):
        self._capture_mode.set()

    def cancel_capture(self):
        self._capture_mode.clear()

    def shutdown(self):
        self._stop_event.set()

    def _find_devices(self) -> List[InputDevice]:
        devices = []
        permission_denied = 0
        for path in sorted(Path("/dev/input/").glob("event*")):
            try:
                dev = InputDevice(str(path))
                # skip our own virtual device
                if dev.name == self._virtual_device_name:
                    dev.close()
                    continue
                caps = dev.capabilities(verbose=False)
                # accept devices that have EV_KEY
                if ecodes.EV_KEY in caps:
                    devices.append(dev)
                else:
                    dev.close()
            except PermissionError:
                permission_denied += 1
                continue
            except OSError:
                continue

        if not devices and permission_denied > 0:
            self.signals.error.emit(
                f"permission denied on {permission_denied} input device(s).\n"
                "make sure your user is in the 'input' group:\n"
                "  doas usermod -aG input $USER\n"
                "then log out and log back in." 
            )
        return devices

    def run(self):
        devices = []
        retry_interval = 2.0
        while not devices and not self._stop_event.is_set():
            devices = self._find_devices()
            if not devices:
                self.signals.devices_found.emit(0)
                # wait before retrying
                for _ in range(int(retry_interval * 10)):
                    if self._stop_event.is_set():
                        return
                    self._stop_event.wait(0.1)
                retry_interval = min(retry_interval * 1.5, 10.0)
            else:
                self.signals.devices_found.emit(len(devices))

        while not self._stop_event.is_set():
            try:
                r, _, _ = select.select(devices, [], [], 0.1)
            except (OSError, ValueError):
                # device removed - rescan
                for d in devices:
                    try:
                        d.close()
                    except Exception:
                        pass
                devices = self._find_devices()
                if not devices:
                    self._stop_event.wait(2.0)
                    devices = self._find_devices()
                continue

            for dev in r:
                try:
                    for event in dev.read():
                        if event.type != ecodes.EV_KEY:
                            continue
                        self._handle_key_event(event.code, event.value)
                except (OSError, IOError):
                    # device disconnected,rescan next loop
                    for d in devices:
                        try:
                            d.close()
                        except Exception:
                            pass
                    devices = self._find_devices()
                    break

        for d in devices:
            try:
                d.close()
            except Exception:
                pass

    def _handle_key_event(self, code: int, value: int):
        # value: 0 = release, 1 = press, 2 = repeat (autorepeat)
        if self._capture_mode.is_set() and value == 1:
            self._capture_mode.clear()
            self.signals.key_captured.emit(code)
            return

        with self._bindings_lock:
            bindings = dict(self._bindings)

        for side, (bound_code, mode) in bindings.items():
            if code != bound_code:
                continue

            if mode == BindMode.TOGGLE:
                if value == 1:  # press
                    self._toggle_state[side] = not self._toggle_state[side]
                    self.signals.clicker_toggled.emit(
                        side, self._toggle_state[side]
                    )
            elif mode == BindMode.HOLD:
                if value == 1:  # press
                    self._toggle_state[side] = True
                    self.signals.clicker_toggled.emit(side, True)
                elif value == 0:  # release
                    self._toggle_state[side] = False
                    self.signals.clicker_toggled.emit(side, False)
