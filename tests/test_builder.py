"""Unit + golden-fixture tests for thr_architect.

The golden fixtures are the 91 factory presets shipped inside the THR Remote app. They
are only used if present on this machine; otherwise those tests skip.
"""
import glob
import json
import os
import plistlib

import pytest

from thr_architect import builder
from thr_architect.builder import build_preset, resolve_amp, resolve_cab, ToneSpecError
from thr_architect.recipes import describe_to_spec

FACTORY_DIR = "/Applications/THR Remote.app/Contents/Resources"
FACTORY_PRESETS = sorted(glob.glob(os.path.join(FACTORY_DIR, "*.thrl6p")))
REF = builder.load_reference()

TONE_GROUPS = {
    "THRGroupGate", "THRGroupFX1Compressor", "THRGroupFX2Effect",
    "THRGroupFX3EffectEcho", "THRGroupFX4EffectReverb",
    "THRGroupCab", "THRGroupAmp", "global",
}


# --------------------------------------------------------------------------- #
# structure / envelope
# --------------------------------------------------------------------------- #
def test_envelope_matches_format():
    p = build_preset({"amp": {"category": "Modern", "model": "Hi Gain"}, "cab": "Fuel 4x12"})
    assert p["schema"] == "L6Preset"
    assert p["version"] == 5
    assert p["data"]["device"] == 2359296   # matches the user's connected THR-II
    assert p["meta"] == {"original": 0, "pbn": 0, "premium": 0}


def test_device_can_be_overridden_per_spec():
    p = build_preset({"amp": {"asset": "THR10_Lead"}, "device": 2359298})
    assert p["data"]["device"] == 2359298


def test_gate_threshold_is_db_not_normalized():
    p = build_preset({"amp": {"asset": "THR10_Lead"},
                      "gate": {"enabled": True, "thresh": 65, "decay": 20}})
    gate = p["data"]["tone"]["THRGroupGate"]
    assert gate["Thresh"] == pytest.approx(-33.6, abs=0.3)   # UI 65 over [-96,0] -> -33.6 dB
    assert -96.0 <= gate["Thresh"] <= 0.0
    assert gate["Decay"] == pytest.approx(0.20, abs=0.02)
    assert set(p["data"]["tone"]) == TONE_GROUPS


def test_all_eight_groups_always_present_even_when_minimal():
    p = build_preset({"amp": {"asset": "THR10_Flat_V"}})
    assert set(p["data"]["tone"]) == TONE_GROUPS


def test_every_knob_is_float_in_unit_range():
    spec = describe_to_spec("tight modern djent rhythm scooped with gate and delay")
    tone = build_preset(spec)["data"]["tone"]
    for group, block in tone.items():
        if group == "global":
            continue
        for key, val in block.items():
            if key in ("@asset", "@enabled"):
                continue
            if key == "SpkSimType":
                assert isinstance(val, int)
                continue
            if group == "THRGroupGate" and key == "Thresh":
                assert isinstance(val, float) and -95.0 <= val <= 0.0  # dB, not 0-1
                continue
            assert isinstance(val, float), f"{group}.{key} not float"
            assert 0.0 <= val <= 1.0, f"{group}.{key}={val} out of range"


def test_value_scaling_divides_by_100():
    p = build_preset({"amp": {"category": "Classic", "model": "Clean"},
                      "eq": {"gain": 50, "bass": 100, "treble": 0, "master": 74}})
    amp = p["data"]["tone"]["THRGroupAmp"]
    assert amp["Drive"] == 0.5
    assert amp["Bass"] == 1.0
    assert amp["Treble"] == 0.0
    assert amp["Master"] == pytest.approx(0.74)


def test_out_of_range_values_are_clamped():
    p = build_preset({"amp": {"asset": "THR10_Lead"}, "eq": {"gain": 150, "bass": -20}})
    amp = p["data"]["tone"]["THRGroupAmp"]
    assert amp["Drive"] == 1.0
    assert amp["Bass"] == 0.0


# --------------------------------------------------------------------------- #
# amp / cab resolution
# --------------------------------------------------------------------------- #
def test_amp_grid_is_a_bijection():
    assets = [a for models in REF["amps"]["guitar"].values() for a in models.values()]
    assert len(assets) == 15
    assert len(set(assets)) == 15  # no asset reused across cells


def test_resolve_amp_accepts_aliases():
    assert resolve_amp("modern", "hi-gain") == "THR10X_Brown2"
    assert resolve_amp("Boutique", "Lead") == "THR30_Blondie"
    assert resolve_amp(asset="THR30_Carmen") == "THR30_Carmen"


def test_resolve_amp_rejects_unknown():
    with pytest.raises(ToneSpecError):
        resolve_amp("Vintage", "Clean")
    with pytest.raises(ToneSpecError):
        resolve_amp(asset="NotARealAmp")


def test_resolve_cab():
    assert resolve_cab("Fuel 4x12") == 4
    assert resolve_cab("fuel 4x12") == 4   # case-insensitive
    assert resolve_cab(None) == 16         # flat / no cab
    assert resolve_cab(7) == 7
    with pytest.raises(ToneSpecError):
        resolve_cab("Imaginary 8x12")


def test_modulation_type_picks_correct_asset():
    p = build_preset({"amp": {"asset": "THR10_Lead"},
                      "modulation": {"enabled": True, "type": "Tremolo", "depth": 40, "speed": 30}})
    mod = p["data"]["tone"]["THRGroupFX2Effect"]
    assert mod["@asset"] == "BiasTremolo"
    assert set(mod) == {"@asset", "@enabled", "@wetDry", "Depth", "Speed"}


def test_reverb_spring_uses_distinct_schema():
    p = build_preset({"amp": {"asset": "THR10_Lead"},
                      "reverb": {"enabled": True, "type": "Spring", "time": 20, "tone": 50}})
    rev = p["data"]["tone"]["THRGroupFX4EffectReverb"]
    assert rev["@asset"] == "StandardSpring"
    assert set(rev) == {"@asset", "@enabled", "@wetDry", "Time", "Tone"}


# --------------------------------------------------------------------------- #
# golden fixtures: our output must use the same vocabulary as the factory presets
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not FACTORY_PRESETS, reason="THR Remote app not installed")
def test_factory_presets_use_only_known_assets():
    known_amps = set(REF["all_known_assets"]["amps"])
    known_fx = set(REF["all_known_assets"]["fx_assets"])
    for f in FACTORY_PRESETS:
        tone = json.load(open(f))["data"]["tone"]
        assert tone["THRGroupAmp"]["@asset"] in known_amps, f
        for grp, block in tone.items():
            if isinstance(block, dict) and "@asset" in block:
                a = block["@asset"]
                if a not in ("speakerSimulator",):
                    assert a in known_amps | known_fx, f"{a} in {f}"


@pytest.mark.skipif(not FACTORY_PRESETS, reason="THR Remote app not installed")
def test_our_output_shape_matches_a_factory_preset_of_same_amp():
    """Generated preset has the same JSON skeleton as the real thing."""
    sample = json.load(open(FACTORY_PRESETS[0]))
    spec = {"amp": {"asset": sample["data"]["tone"]["THRGroupAmp"]["@asset"]}}
    ours = build_preset(spec)
    assert set(ours["data"]["tone"]) == set(sample["data"]["tone"])
    assert set(ours["data"]["tone"]["THRGroupAmp"]) == set(sample["data"]["tone"]["THRGroupAmp"])
    assert set(ours["data"]) == set(sample["data"])


# --------------------------------------------------------------------------- #
# authoritative cross-check against the app's AssetDefs.plist (ground truth)
# --------------------------------------------------------------------------- #
ASSETDEFS = "/Applications/THR Remote.app/Contents/Resources/AssetDefs.plist"


def _assetdefs():
    with open(ASSETDEFS, "rb") as fh:
        return plistlib.load(fh)


@pytest.mark.skipif(not os.path.exists(ASSETDEFS), reason="THR Remote app not installed")
def test_amp_grid_matches_assetdefs():
    d = _assetdefs()
    amp_root = next(c for c in d["Categories"] if len(c.get("childCategories", [])) == 3)
    expected = {}  # (category, model) -> engineID
    models = ["Clean", "Crunch", "Lead", "Hi Gain", "Special"]
    for group in amp_root["childCategories"]:
        for a in group["assets"]:
            long = a.get("friendlyNameLong", "")
            for cat in ("Classic", "Boutique", "Modern"):
                for m in models:
                    if long == f"{cat} {m}":
                        expected[(cat, m)] = a["engineID"]
    assert len(expected) == 15
    for (cat, model), asset in expected.items():
        assert resolve_amp(cat, model) == asset, f"{cat}/{model}: ours != app"


@pytest.mark.skipif(not os.path.exists(ASSETDEFS), reason="THR Remote app not installed")
def test_cabinet_indices_match_assetdefs():
    d = _assetdefs()

    def find_cabs(cats):
        for c in cats:
            if c.get("categoryID") == "cabinetsCategory":
                return c["assets"]
            r = find_cabs(c.get("childCategories", []))
            if r:
                return r
        return None

    cabs = find_cabs(d["Categories"])
    for a in cabs:
        name = a.get("friendlyNameLong")
        idx = a.get("indexInParentArray")
        if name == "BYPASS":
            continue
        assert resolve_cab(name) == idx, f"{name}: ours={resolve_cab(name)} app={idx}"


# --------------------------------------------------------------------------- #
# natural language
# --------------------------------------------------------------------------- #
def test_describe_djent_is_high_gain_gated():
    spec = describe_to_spec("tight modern djent rhythm", name="Djent")
    p = build_preset(spec)
    tone = p["data"]["tone"]
    assert tone["THRGroupAmp"]["@asset"] == "THR10X_Brown2"  # Modern / Hi Gain
    assert tone["THRGroupGate"]["@enabled"] is True
    assert tone["THRGroupAmp"]["Drive"] >= 0.7


def test_describe_blues_lead_builds_cleanly():
    spec = describe_to_spec("warm boutique blues lead with spring reverb")
    p = build_preset(spec)
    assert p["data"]["tone"]["THRGroupFX4EffectReverb"]["@asset"] == "StandardSpring"
    assert p["data"]["tone"]["THRGroupFX4EffectReverb"]["@enabled"] is True
