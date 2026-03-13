"""
JSON config manager

profiles are stored in ~/.config/wasiclicker/profiles/<name>.json
"""

import json
import os
from dataclasses import asdict
from pathlib import Path
from typing import Dict, List, Optional

from clicker_engine import ClickerSettings, DifferenceType
from input_listener import BindMode, name_to_code, code_to_name


# ---------------------------------------------------------------------------
# paths
# ---------------------------------------------------------------------------

CONFIG_DIR = Path(os.environ.get(
    "XDG_CONFIG_HOME", Path.home() / ".config"
)) / "wasiclicker"
PROFILES_DIR = CONFIG_DIR / "profiles"


def _ensure_dirs():
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# profile data
# ---------------------------------------------------------------------------

class Profile:
    def __init__(self, name: str = "default"):
        self.name = name
        self.left = ClickerSettings()
        self.right = ClickerSettings()
        # bindings
        self.left_bind_code: Optional[int] = None
        self.left_bind_mode: BindMode = BindMode.TOGGLE
        self.right_bind_code: Optional[int] = None
        self.right_bind_mode: BindMode = BindMode.TOGGLE

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "left": self._settings_to_dict(self.left),
            "right": self._settings_to_dict(self.right),
            "left_bind": self._bind_to_dict("left"),
            "right_bind": self._bind_to_dict("right"),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Profile":
        p = cls(data.get("name", "default"))
        if "left" in data:
            p.left = cls._dict_to_settings(data["left"])
        if "right" in data:
            p.right = cls._dict_to_settings(data["right"])
        if "left_bind" in data:
            p.left_bind_code, p.left_bind_mode = cls._dict_to_bind(data["left_bind"])
        if "right_bind" in data:
            p.right_bind_code, p.right_bind_mode = cls._dict_to_bind(data["right_bind"])
        return p

    # -- serialization helpers -----------------------------------------------

    @staticmethod
    def _settings_to_dict(s: ClickerSettings) -> dict:
        return {
            "cps": s.cps,
            "click_duration": s.click_duration,
            "difference_chance": s.difference_chance,
            "difference_strength": s.difference_strength,
            "difference_type": s.difference_type.value,
            "human_patterns": s.human_patterns,
        }

    @staticmethod
    def _dict_to_settings(d: dict) -> ClickerSettings:
        return ClickerSettings(
            cps=float(d.get("cps", 10.0)),
            click_duration=float(d.get("click_duration", 0.0)),
            difference_chance=float(d.get("difference_chance", 0.0)),
            difference_strength=float(d.get("difference_strength", 0.0)),
            difference_type=DifferenceType(d.get("difference_type", "Random")),
            human_patterns=bool(d.get("human_patterns", False)),
        )

    def _bind_to_dict(self, side: str) -> dict:
        code = self.left_bind_code if side == "left" else self.right_bind_code
        mode = self.left_bind_mode if side == "left" else self.right_bind_mode
        return {
            "key": code_to_name(code) if code is not None else "",
            "mode": mode.value,
        }

    @staticmethod
    def _dict_to_bind(d: dict) -> tuple:
        key_name = d.get("key", "")
        code = name_to_code(key_name) if key_name else None
        mode = BindMode(d.get("mode", "toggle"))
        return code, mode


# ---------------------------------------------------------------------------
# manager
# ---------------------------------------------------------------------------

class ConfigManager:
    def __init__(self):
        _ensure_dirs()
        self._profiles: Dict[str, Profile] = {}
        self._load_all()
        if not self._profiles:
            self._profiles["default"] = Profile("default")
            self.save_profile("default")

    def list_profiles(self) -> List[str]:
        return sorted(self._profiles.keys())

    def get_profile(self, name: str) -> Optional[Profile]:
        return self._profiles.get(name)

    def save_profile(self, name: str):
        profile = self._profiles.get(name)
        if profile is None:
            return
        filepath = PROFILES_DIR / f"{name}.json"
        with open(filepath, "w") as f:
            json.dump(profile.to_dict(), f, indent=2)

    def add_profile(self, name: str) -> Profile:
        p = Profile(name)
        self._profiles[name] = p
        self.save_profile(name)
        return p

    def remove_profile(self, name: str):
        if name in self._profiles:
            del self._profiles[name]
        filepath = PROFILES_DIR / f"{name}.json"
        if filepath.exists():
            filepath.unlink()

    def rename_profile(self, old_name: str, new_name: str):
        if old_name not in self._profiles:
            return
        profile = self._profiles.pop(old_name)
        profile.name = new_name
        self._profiles[new_name] = profile
        # remove old file, save new
        old_path = PROFILES_DIR / f"{old_name}.json"
        if old_path.exists():
            old_path.unlink()
        self.save_profile(new_name)

    def update_profile(self, profile: Profile):
        self._profiles[profile.name] = profile
        self.save_profile(profile.name)

    def _load_all(self):
        for filepath in PROFILES_DIR.glob("*.json"):
            try:
                with open(filepath) as f:
                    data = json.load(f)
                profile = Profile.from_dict(data)
                self._profiles[profile.name] = profile
            except (json.JSONDecodeError, KeyError, ValueError):
                continue
