"""Best-effort detection of the connected THR-II device id.

THR Remote records the last connected amp in a small JSON file. We probe the known
locations on Windows and macOS. If nothing is found we fall back to the project default.
The device id MUST match the amp or THR Remote ignores the amp & cabinet on import.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULT_DEVICE = 2359296


def _candidate_paths() -> list[Path]:
    paths: list[Path] = []
    rel = ("Yamaha", "THR Remote", "deviceConnection.json")

    # Windows
    for env in ("APPDATA", "LOCALAPPDATA", "USERPROFILE"):
        base = os.environ.get(env)
        if base:
            paths.append(Path(base).joinpath(*rel))
            paths.append(Path(base).joinpath("AppData", "Roaming", *rel))

    # macOS
    home = Path.home()
    paths.append(home / "Library" / "Application Support" / rel[0] / rel[1] / rel[2])

    # Linux / generic
    paths.append(home / ".config" / rel[0] / rel[1] / rel[2])
    return paths


def detect_device_id() -> tuple[int, str | None]:
    """Return (device_id, source_path). Falls back to DEFAULT_DEVICE with source None."""
    for p in _candidate_paths():
        try:
            if p.is_file():
                data = json.loads(p.read_text(encoding="utf-8"))
                dev = data.get("lastDeviceID")
                if isinstance(dev, int):
                    return dev, str(p)
        except (OSError, ValueError):
            continue
    return DEFAULT_DEVICE, None
