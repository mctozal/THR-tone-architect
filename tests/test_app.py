"""Tests for the desktop-app core (no window needed) and summary helpers."""
import json

from thr_architect.app import generate
from thr_architect.builder import amp_label, cab_name, build_preset, preset_summary
from thr_architect.device import detect_device_id, DEFAULT_DEVICE


def test_amp_label_reverse_maps():
    assert amp_label("THR10X_Brown2") == "Modern Hi Gain"
    assert amp_label("THR30_SR101") == "Boutique Crunch"
    assert amp_label("THR10C_DC30") == "Classic Crunch"
    assert amp_label("Unknown") == "Unknown"   # falls back to the raw asset


def test_cab_name_reverse_maps():
    assert cab_name(4) == "Fuel 4x12"
    assert cab_name(6) == "Mods 4x12"
    assert cab_name(16).lower().startswith("bypass")


def test_preset_summary_shape():
    p = build_preset({"amp": {"category": "Modern", "model": "Hi Gain"}, "cab": "Fuel 4x12",
                      "eq": {"gain": 75}, "gate": {"enabled": True}})
    s = preset_summary(p)
    assert s["amp"] == "Modern Hi Gain"
    assert s["cab"] == "Fuel 4x12"
    assert s["gain"] == 75
    assert "Gate" in s["active_fx"]


def test_generate_writes_file(tmp_path):
    path, summary = generate("tight modern djent rhythm", "Djent", 2359296, str(tmp_path))
    assert path.is_file()
    doc = json.loads(path.read_text())
    assert doc["data"]["device"] == 2359296
    assert doc["data"]["tone"]["THRGroupAmp"]["@asset"] == "THR10X_Brown2"
    assert summary["amp"] == "Modern Hi Gain"


def test_detect_device_returns_int():
    dev, source = detect_device_id()
    assert isinstance(dev, int)
    # source is a path string when found, else None (falls back to default)
    assert source is None or isinstance(source, str)
    if source is None:
        assert dev == DEFAULT_DEVICE
