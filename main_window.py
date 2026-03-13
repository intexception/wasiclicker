"""
WasiClicker - main GUI window 
"""

import os
import sys
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont, QFontDatabase, QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListView,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from clicker_engine import ClickerEngine, ClickerSettings, DifferenceType, get_uinput_error
from config_manager import ConfigManager, Profile
from input_listener import BindMode, InputListener, code_to_name


VERSION = "0.0.1"
HERE = Path(__file__).parent


# ---------------------------------------------------------------------------
# side panel (one per tab - left / right)
# ---------------------------------------------------------------------------

class SidePanel(QWidget):
    def __init__(self, side: str, parent=None):
        super().__init__(parent)
        self.side = side
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)

        # cps
        layout.addLayout(self._make_row(
            "CPS",
            self._make_spin(0.1, 1000.0, 10.0, 2, "cps_spin", suffix=" cps"),
        ))

        layout.addWidget(self._separator())

        # click duration
        layout.addLayout(self._make_row(
            "Click Duration",
            self._make_spin(0.0, 500.0, 0.0, 2, "duration_spin", suffix=" ms"),
        ))

        layout.addWidget(self._separator())

        # difference chance
        layout.addLayout(self._make_row(
            "Difference Chance",
            self._make_spin(0.0, 100.0, 0.0, 2, "diff_chance_spin", suffix=" %"),
        ))

        layout.addWidget(self._separator())

        # difference strength
        layout.addLayout(self._make_row(
            "Difference Strength",
            self._make_spin(0.0, 50.0, 0.0, 2, "diff_strength_spin", suffix=" cps"),
        ))

        layout.addWidget(self._separator())

        # difference type
        self.diff_type_combo = QComboBox()
        self.diff_type_combo.setView(QListView())
        self.diff_type_combo.addItems(["Random", "Spike", "Drop"])
        layout.addLayout(self._make_row("Difference Type", self.diff_type_combo))

        layout.addWidget(self._separator())

        # human patterns
        self.human_check = QCheckBox()
        self.human_check.setToolTip(
            "Enable sinusoidal CPS drift and fatigue simulation"
        )
        layout.addLayout(self._make_row("Human Patterns", self.human_check))

        layout.addWidget(self._separator())

        # button (keybind)
        self.bind_button = QPushButton("None")
        self.bind_button.setObjectName("bindButton")
        self.bind_button.setToolTip("Click to rebind - then press any key or mouse button")
        layout.addLayout(self._make_row("Button", self.bind_button))

        layout.addWidget(self._separator())

        # toggle / hold
        self.toggle_check = QCheckBox()
        self.toggle_check.setChecked(True)
        self.toggle_check.setToolTip("ON = Toggle mode, OFF = Hold mode")
        layout.addLayout(self._make_row("Toggle", self.toggle_check))

        layout.addStretch()

    # helpers
    def _make_row(self, label_text: str, widget) -> QHBoxLayout:
        row = QHBoxLayout()
        lbl = QLabel(label_text)
        lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row.addWidget(lbl)
        if isinstance(widget, QWidget):
            row.addWidget(widget)
        elif isinstance(widget, QHBoxLayout):
            row.addLayout(widget)
        return row

    def _make_spin(
        self, lo: float, hi: float, default: float, decimals: int, name: str,
        suffix: str = "",
    ) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(lo, hi)
        spin.setValue(default)
        spin.setDecimals(decimals)
        spin.setSingleStep(0.5 if hi > 10 else 0.1)
        spin.setObjectName(name)
        if suffix:
            spin.setSuffix(suffix)
        setattr(self, name, spin)
        return spin

    def _separator(self) -> QFrame:
        line = QFrame()
        line.setObjectName("separator")
        return line

    # data access
    def get_settings(self) -> ClickerSettings:
        dtype_map = {
            "Random": DifferenceType.RANDOM,
            "Spike": DifferenceType.SPIKE,
            "Drop": DifferenceType.DROP,
        }
        return ClickerSettings(
            cps=self.cps_spin.value(),
            click_duration=self.duration_spin.value(),
            difference_chance=self.diff_chance_spin.value(),
            difference_strength=self.diff_strength_spin.value(),
            difference_type=dtype_map.get(
                self.diff_type_combo.currentText(), DifferenceType.RANDOM
            ),
            human_patterns=self.human_check.isChecked(),
        )

    def set_settings(self, s: ClickerSettings):
        self.cps_spin.setValue(s.cps)
        self.duration_spin.setValue(s.click_duration)
        self.diff_chance_spin.setValue(s.difference_chance)
        self.diff_strength_spin.setValue(s.difference_strength)
        idx = self.diff_type_combo.findText(s.difference_type.value)
        if idx >= 0:
            self.diff_type_combo.setCurrentIndex(idx)
        self.human_check.setChecked(s.human_patterns)

    def set_bind_code(self, code: Optional[int]):
        self._bind_code = code
        self.bind_button.setText(code_to_name(code) if code else "None")

    def get_bind_code(self) -> Optional[int]:
        return getattr(self, "_bind_code", None)

    def get_bind_mode(self) -> BindMode:
        return BindMode.TOGGLE if self.toggle_check.isChecked() else BindMode.HOLD


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("WasiClicker")
        self.setMinimumSize(420, 540)
        self.resize(460, 580)

        # systems
        self.config = ConfigManager()
        self.left_engine = ClickerEngine("left")
        self.right_engine = ClickerEngine("right")
        self.listener = InputListener()

        # track whether permission warning has been shown
        self._perm_warned = False

        # ui
        self._build_ui()
        self._load_stylesheet()

        # load first profile
        names = self.config.list_profiles()
        if names:
            self.profile_combo.addItems(names)
            self._load_profile(names[0])

        # connect signals
        self.listener.signals.clicker_toggled.connect(self._on_clicker_toggled)
        self.listener.signals.key_captured.connect(self._on_key_captured)
        self.listener.signals.error.connect(self._on_listener_error)
        self.listener.signals.devices_found.connect(self._on_devices_found)

        self.profile_combo.currentTextChanged.connect(self._on_profile_changed)
        self.add_btn.clicked.connect(self._on_add_profile)
        self.remove_btn.clicked.connect(self._on_remove_profile)
        self.apply_btn.clicked.connect(self._on_apply)
        self.left_panel.bind_button.clicked.connect(lambda: self._start_capture("left"))
        self.right_panel.bind_button.clicked.connect(lambda: self._start_capture("right"))

        # -- start background threads -------------------------------------
        self.left_engine.start()
        self.right_engine.start()
        self.listener.start()

        # status timer
        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._update_status)
        self._status_timer.start(250)

        # capture state
        self._capture_side: Optional[str] = None

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 4)
        root.setSpacing(6)

        # top bar: profile selector
        top_bar = QHBoxLayout()

        self.profile_combo = QComboBox()
        self.profile_combo.setView(QListView())
        self.profile_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        top_bar.addWidget(self.profile_combo)

        self.remove_btn = QPushButton("Remove")
        self.remove_btn.setObjectName("removeButton")
        top_bar.addWidget(self.remove_btn)

        self.add_btn = QPushButton("Add")
        self.add_btn.setObjectName("addButton")
        top_bar.addWidget(self.add_btn)

        root.addLayout(top_bar)

        # tabs
        self.tabs = QTabWidget()
        self.left_panel = SidePanel("left")
        self.right_panel = SidePanel("right")
        self.tabs.addTab(self.left_panel, "Left")
        self.tabs.addTab(self.right_panel, "Right")
        root.addWidget(self.tabs)

        # bottom bar
        bottom_bar = QGridLayout()

        menu_btn = QPushButton("≡")
        menu_btn.setObjectName("menuButton")
        menu_btn.setToolTip("Menu")
        menu_btn.clicked.connect(self._show_about)
        bottom_bar.addWidget(menu_btn, 0, 0, alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.apply_btn = QPushButton("Apply")
        self.apply_btn.setObjectName("applyButton")
        bottom_bar.addWidget(self.apply_btn, 0, 1, alignment=Qt.AlignmentFlag.AlignCenter)

        version_label = QLabel(f"v{VERSION}")
        version_label.setObjectName("versionLabel")
        bottom_bar.addWidget(version_label, 0, 2, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        bottom_bar.setColumnStretch(0, 1)
        bottom_bar.setColumnStretch(1, 0)
        bottom_bar.setColumnStretch(2, 1)

        root.addLayout(bottom_bar)

        # -- status bar ---------------------------------------------------
        self.status_label = QLabel("Idle")
        self.status_label.setObjectName("statusLabel")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.status_label)

    def _load_stylesheet(self):
        qss_path = HERE / "styles.qss"
        if qss_path.exists():
            with open(qss_path) as f:
                self.setStyleSheet(f.read())

    # permission / device error handling
    def _on_listener_error(self, msg: str):
        if not self._perm_warned:
            self._perm_warned = True
            self.status_label.setText("⚠ No input access - see warning")
            self.status_label.setStyleSheet("color: #e74c3c;")
            QMessageBox.warning(
                self,
                "Input Permission Error",
                msg + "\n\nThe application will keep retrying in the background.",
            )

    def _on_devices_found(self, count: int):
        if count > 0:
            self.status_label.setText(f"Ready - {count} input device(s)")
            self.status_label.setStyleSheet("color: #aaaaaa;")
            QTimer.singleShot(3000, self._update_status)
        else:
            self.status_label.setText("⚠ No input devices found - retrying...")
            self.status_label.setStyleSheet("color: #e67e22;")

    # profile management
    def _load_profile(self, name: str):
        profile = self.config.get_profile(name)
        if not profile:
            return
        self.left_panel.set_settings(profile.left)
        self.right_panel.set_settings(profile.right)
        self.left_panel.set_bind_code(profile.left_bind_code)
        self.right_panel.set_bind_code(profile.right_bind_code)
        self.left_panel.toggle_check.setChecked(
            profile.left_bind_mode == BindMode.TOGGLE
        )
        self.right_panel.toggle_check.setChecked(
            profile.right_bind_mode == BindMode.TOGGLE
        )

    def _save_current_profile(self):
        name = self.profile_combo.currentText()
        profile = self.config.get_profile(name)
        if not profile:
            return
        profile.left = self.left_panel.get_settings()
        profile.right = self.right_panel.get_settings()
        profile.left_bind_code = self.left_panel.get_bind_code()
        profile.right_bind_code = self.right_panel.get_bind_code()
        profile.left_bind_mode = self.left_panel.get_bind_mode()
        profile.right_bind_mode = self.right_panel.get_bind_mode()
        self.config.update_profile(profile)

    def _on_profile_changed(self, name: str):
        if name:
            self._load_profile(name)

    def _on_add_profile(self):
        name, ok = QInputDialog.getText(
            self, "New Profile", "Profile name:",
        )
        if ok and name and name not in self.config.list_profiles():
            self.config.add_profile(name)
            self.profile_combo.addItem(name)
            self.profile_combo.setCurrentText(name)

    def _on_remove_profile(self):
        name = self.profile_combo.currentText()
        if not name:
            return
        if len(self.config.list_profiles()) <= 1:
            QMessageBox.warning(self, "Cannot Remove", "At least one profile must exist.")
            return
        self.config.remove_profile(name)
        idx = self.profile_combo.findText(name)
        if idx >= 0:
            self.profile_combo.removeItem(idx)

    # apply
    def _on_apply(self):
        self._save_current_profile()

        # update engines
        self.left_engine.update_settings(self.left_panel.get_settings())
        self.right_engine.update_settings(self.right_panel.get_settings())

        # update bindings
        left_code = self.left_panel.get_bind_code()
        right_code = self.right_panel.get_bind_code()
        if left_code is not None:
            self.listener.set_binding(
                "left", left_code, self.left_panel.get_bind_mode()
            )
        if right_code is not None:
            self.listener.set_binding(
                "right", right_code, self.right_panel.get_bind_mode()
            )

        # check for uinput errors proactively
        uinput_err = get_uinput_error()
        if uinput_err:
            self.status_label.setText("⚠ uinput unavailable — check permissions")
            self.status_label.setStyleSheet("color: #e74c3c;")
            QMessageBox.warning(
                self,
                "uinput Error",
                f"Cannot create virtual mouse device:\n\n{uinput_err}\n\n"
                "Make sure your user is in the 'input' group and "
                "/dev/uinput is accessible.\n"
                "Run: doas bash setup_udev.sh\n"
                "Then log out and log back in.",
            )
        else:
            self.status_label.setText("Settings applied ✓")
            self.status_label.setStyleSheet("color: #27ae60;")
            QTimer.singleShot(2000, lambda: self._update_status())

    # key capture
    def _start_capture(self, side: str):
        self._capture_side = side
        panel = self.left_panel if side == "left" else self.right_panel
        panel.bind_button.setText("Press a key...")
        self.listener.start_capture()

    def _on_key_captured(self, code: int):
        side = self._capture_side
        if not side:
            return
        panel = self.left_panel if side == "left" else self.right_panel
        panel.set_bind_code(code)
        self._capture_side = None

    # clicker toggle
    def _on_clicker_toggled(self, side: str, active: bool):
        engine = self.left_engine if side == "left" else self.right_engine
        if active:
            engine.activate()
        else:
            engine.deactivate()
        self._update_status()

    def _update_status(self):
        parts = []
        if self.left_engine.is_clicking:
            cps = self.left_engine.get_settings().cps
            parts.append(f"L: {cps:.1f} CPS")
        if self.right_engine.is_clicking:
            cps = self.right_engine.get_settings().cps
            parts.append(f"R: {cps:.1f} CPS")

        # check for engine errors
        for engine in (self.left_engine, self.right_engine):
            if engine.last_error:
                self.status_label.setText(f"⚠ {engine.button}: {engine.last_error}")
                self.status_label.setStyleSheet("color: #e74c3c;")
                return

        if parts:
            self.status_label.setText("Active - " + "  |  ".join(parts))
            self.status_label.setStyleSheet("color: #27ae60;")
        else:
            self.status_label.setText("Idle")
            self.status_label.setStyleSheet("color: #aaaaaa;")

    # menu / about
    def _show_about(self):
        QMessageBox.about(
            self,
            "WasiClicker",
            f"<h3>WasiClicker v{VERSION}</h3>"
            "<p>Autoclicker for Wayland KDE</p>"
            "<p>Built with PyQt6 + python-evdev</p>"
            "<hr>"
            "<p><b>Tips:</b></p>"
            "<ul>"
            "<li>Click <i>Button</i> field and press any key/mouse button to bind</li>"
            "<li>Toggle ON = press to start/stop, OFF = hold to click</li>"
            "<li>Requires <code>input</code> group or root access</li>"
            "</ul>",
        )

    # cleanup
    def closeEvent(self, event):
        self.left_engine.shutdown()
        self.right_engine.shutdown()
        self.listener.shutdown()
        from clicker_engine import cleanup_uinput
        cleanup_uinput()
        event.accept()
