"""
click engine - produces timed mouse clicks via uinput virtual device

each ClickerEngine runs in its own thread and drives either BTN_LEFT or BTN_RIGHT through a shared uinput virtual mouse device
"""

import math
import random
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

import evdev
from evdev import UInput, ecodes

class DifferenceType(Enum):
    RANDOM = "Random"
    SPIKE = "Spike"
    DROP = "Drop"


@dataclass
class ClickerSettings:
    cps: float = 10.0                  # base clicks per second
    click_duration: float = 0.0        # hold time per click in ms (0 = instant)
    difference_chance: float = 0.0     # 0–100  probability of CPS deviation
    difference_strength: float = 0.0   # magnitude of CPS deviation
    difference_type: DifferenceType = DifferenceType.RANDOM
    human_patterns: bool = False       # sinusoidal drift + fatigue

# ---------------------------------------------------------------------------
# virtual device
# ---------------------------------------------------------------------------

_uinput_lock = threading.Lock()
_uinput_device: Optional[UInput] = None
_uinput_error: Optional[str] = None


def get_uinput_device() -> Optional[UInput]:
    global _uinput_device, _uinput_error
    with _uinput_lock:
        if _uinput_device is not None:
            return _uinput_device
        if _uinput_error is not None:
            return None  
        try:
            cap = {
                ecodes.EV_KEY: [
                    ecodes.BTN_LEFT,
                    ecodes.BTN_RIGHT,
                    ecodes.BTN_MIDDLE,
                ],
                ecodes.EV_REL: [
                    ecodes.REL_X,
                    ecodes.REL_Y,
                ],
            }
            _uinput_device = UInput(cap, name="wasiclicker-virtual-mouse")
            return _uinput_device
        except (evdev.uinput.UInputError, PermissionError, OSError) as e:
            _uinput_error = str(e)
            return None


def get_uinput_error() -> Optional[str]:
    with _uinput_lock:
        return _uinput_error


def reset_uinput():
    global _uinput_device, _uinput_error
    with _uinput_lock:
        _uinput_error = None
        if _uinput_device is not None:
            try:
                _uinput_device.close()
            except Exception:
                pass
            _uinput_device = None


def cleanup_uinput():
    global _uinput_device
    with _uinput_lock:
        if _uinput_device is not None:
            try:
                _uinput_device.close()
            except Exception:
                pass
            _uinput_device = None


# ---------------------------------------------------------------------------
# clicker engine
# ---------------------------------------------------------------------------

class ClickerEngine(threading.Thread):
    """
    Usage:
        engine = ClickerEngine(button="left")
        engine.update_settings(ClickerSettings(cps=15))
        engine.start()
        engine.activate()   # begin clicking
        engine.deactivate() # stop clicking
        engine.shutdown()   # stop thread entirely
    """

    def __init__(self, button: str = "left"):
        super().__init__(daemon=True)
        self.button = button
        self._btn_code = ecodes.BTN_LEFT if button == "left" else ecodes.BTN_RIGHT

        self._settings = ClickerSettings()
        self._settings_lock = threading.Lock()

        self._active = threading.Event()
        self._stop_event = threading.Event()

        # human-pattern state
        self._start_time: float = 0.0
        self._click_count: int = 0

        # error reporting
        self.last_error: Optional[str] = None

    # -- public API ----------------------------------------------------------

    def update_settings(self, settings: ClickerSettings):
        with self._settings_lock:
            self._settings = settings

    def get_settings(self) -> ClickerSettings:
        with self._settings_lock:
            return self._settings

    def activate(self):
        self._start_time = time.monotonic()
        self._click_count = 0
        self.last_error = None
        self._active.set()

    def deactivate(self):
        self._active.clear()

    @property
    def is_clicking(self) -> bool:
        return self._active.is_set()

    def shutdown(self):
        self._stop_event.set()
        self._active.set()  # unblock wait

    # -- internals -----------------------------------------------------------

    def _compute_interval(self, settings: ClickerSettings) -> float:
        cps = max(settings.cps, 0.1)

        # apply difference / deviation
        if settings.difference_chance > 0 and settings.difference_strength > 0:
            if random.random() * 100 < settings.difference_chance:
                strength = settings.difference_strength
                dtype = settings.difference_type

                if dtype == DifferenceType.RANDOM:
                    cps += random.uniform(-strength, strength)
                elif dtype == DifferenceType.SPIKE:
                    cps += random.uniform(0, strength)
                elif dtype == DifferenceType.DROP:
                    cps -= random.uniform(0, strength)

        # apply human-like patterns (sinusoidal drift + fatigue)
        if settings.human_patterns:
            elapsed = time.monotonic() - self._start_time
            # slow sine wave +-5% CPS
            drift = math.sin(elapsed * 0.4) * (cps * 0.05)
            # gradual fatigue
            fatigue_factor = 1.0 - min(elapsed / 60.0, 1.0) * 0.03
            cps = (cps + drift) * fatigue_factor

        # small per-click jitter
        jitter = 1.0 + random.uniform(-0.03, 0.03)
        cps = max(cps * jitter, 0.1)

        return 1.0 / cps

    def run(self):
        while not self._stop_event.is_set():
            # block until activated
            self._active.wait()
            if self._stop_event.is_set():
                break

            # acquire uinput device when clicking starts
            ui = get_uinput_device()
            if ui is None:
                self.last_error = get_uinput_error() or "cannot open /dev/uinput"
                self._active.clear()  # can't click without device
                continue

            while self._active.is_set() and not self._stop_event.is_set():
                with self._settings_lock:
                    settings = self._settings

                interval = self._compute_interval(settings)
                hold_sec = settings.click_duration / 1000.0

                # press
                try:
                    ui.write(ecodes.EV_KEY, self._btn_code, 1)
                    ui.syn()
                except Exception as e:
                    self.last_error = str(e)
                    self._active.clear()
                    break

                # hold duration
                if hold_sec > 0:
                    time.sleep(hold_sec)

                # release
                try:
                    ui.write(ecodes.EV_KEY, self._btn_code, 0)
                    ui.syn()
                except Exception as e:
                    self.last_error = str(e)
                    self._active.clear()
                    break

                self._click_count += 1

                # wait remainder of interval
                remaining = max(interval - hold_sec, 0.0001)
                # use short sleeps so we can react to deactivation quickly
                end_time = time.monotonic() + remaining
                while time.monotonic() < end_time:
                    if self._stop_event.is_set() or not self._active.is_set():
                        break
                    time.sleep(abs(min(0.001, end_time - time.monotonic())))
