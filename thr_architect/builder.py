"""Core .thrl6p builder for the Yamaha THR-II.

A *spec* is a plain dict using musician-friendly 0-100 values, e.g.::

    {
      "name": "Warm Blues Lead",
      "amp": {"category": "Boutique", "model": "Crunch"},   # or {"asset": "THR10C_Mini"}
      "cab": "Boutique 2x12",                                # name, int SpkSimType, or None
      "eq": {"gain": 55, "bass": 50, "mid": 60, "treble": 48, "master": 70},
      "tempo": 110,
      "compressor": {"enabled": True, "sustain": 30, "level": 80},
      "gate":       {"enabled": False},
      "modulation": {"enabled": False, "type": "Chorus"},
      "echo":       {"enabled": True,  "type": "Tape", "mix": 25, "time": 35, "feedback": 20},
      "reverb":     {"enabled": True,  "type": "Spring", "mix": 30, "time": 20, "tone": 50},
    }

`build_preset` turns that into the exact JSON the THR Remote app / THR-II expects:
named amp/cab/FX assets and 0.0-1.0 floats.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def _reference_path() -> Path:
    """Locate thr_models.json, both in-repo and inside a PyInstaller bundle."""
    bundle = getattr(sys, "_MEIPASS", None)  # set by PyInstaller at runtime
    if bundle:
        return Path(bundle) / "reference" / "thr_models.json"
    return Path(__file__).resolve().parent.parent / "reference" / "thr_models.json"


_REFERENCE_PATH = _reference_path()

_DEFAULT = 50  # neutral 0-100 default for an unspecified knob


class ToneSpecError(ValueError):
    """Raised when a spec references an unknown amp, cabinet, or FX type."""


def load_reference() -> dict:
    with open(_REFERENCE_PATH, encoding="utf-8") as fh:
        return json.load(fh)


_REF = load_reference()


# --------------------------------------------------------------------------- #
# scaling helpers
# --------------------------------------------------------------------------- #
def _norm(value) -> float:
    """Map a 0-100 knob value to a clamped 0.0-1.0 float."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        v = float(_DEFAULT)
    return max(0.0, min(1.0, v / 100.0))


def _gate_thresh_db(ui_value) -> float:
    """Map a 0-100 gate-threshold UI value to the dB value the device stores.

    The noise-gate threshold is NOT normalized 0-1 — it is dB. Derived from factory
    presets (UI 59 -> -38.99, 65 -> -33.0, 83 -> -16.0): dB = (ui - 100) * slope.
    """
    cfg = _REF["envelope"]["gate_threshold_db"]
    try:
        ui = float(ui_value)
    except (TypeError, ValueError):
        ui = float(cfg["default_ui"])
    db = (ui - cfg["ui_offset"]) * cfg["slope"]
    return round(max(cfg["min_db"], min(cfg["max_db"], db)), 2)


# --------------------------------------------------------------------------- #
# amp / cab resolution
# --------------------------------------------------------------------------- #
def resolve_amp(category: str | None = None, model: str | None = None, *,
                asset: str | None = None) -> str:
    """Resolve an amp @asset from an explicit asset or a (category, model) pair.

    `category` is Classic/Boutique/Modern; `model` is Clean/Crunch/Lead/Hi Gain/Special.
    Also accepts category="Bass"/"Acoustic"/"Flat" with the model naming the variant.
    """
    if asset:
        if asset not in _REF["all_known_assets"]["amps"]:
            raise ToneSpecError(f"Unknown amp asset {asset!r}")
        return asset

    if not category:
        raise ToneSpecError("amp spec needs either 'asset' or 'category' (+ 'model')")

    cat = _canon_category(category)
    amps = _REF["amps"]

    if cat in amps["guitar"]:
        models = amps["guitar"][cat]
        key = _canon_model(model, models)
        return models[key]
    if cat == "Bass":
        if model and model in amps["bass"]:
            return amps["bass"][model]
        return amps["bass"].get(_canon_category(model or "Classic"), amps["bass"]["Classic"])
    if cat == "Acoustic":
        return amps["acoustic"].get(model or "Condenser", amps["acoustic"]["Condenser"])
    if cat == "Flat":
        return amps["flat"].get(model or "default", amps["flat"]["default"])
    raise ToneSpecError(f"Unknown amp category {category!r}")


def _canon_category(category: str) -> str:
    table = {
        "classic": "Classic", "boutique": "Boutique", "modern": "Modern",
        "bass": "Bass", "acoustic": "Acoustic", "aco": "Acoustic", "flat": "Flat",
    }
    key = table.get(str(category).strip().lower())
    if not key:
        raise ToneSpecError(
            f"Unknown amp category {category!r} "
            "(expected Classic/Boutique/Modern/Bass/Acoustic/Flat)"
        )
    return key


def _canon_model(model: str | None, models: dict) -> str:
    if model is None:
        raise ToneSpecError(f"amp spec needs a 'model' (one of {list(models)})")
    aliases = {
        "clean": "Clean", "crunch": "Crunch", "lead": "Lead",
        "hi gain": "Hi Gain", "higain": "Hi Gain", "hi-gain": "Hi Gain",
        "high gain": "Hi Gain", "special": "Special",
    }
    key = aliases.get(str(model).strip().lower())
    if key is None or key not in models:
        raise ToneSpecError(f"Unknown amp model {model!r} (expected one of {list(models)})")
    return key


def resolve_cab(cab) -> int:
    """Resolve a cabinet to its SpkSimType integer. None -> flat/no-cab (16)."""
    cabs = _REF["cabinets"]
    if cab is None:
        return cabs["None"]
    if isinstance(cab, bool):  # guard: bool is an int subclass
        raise ToneSpecError(f"Invalid cab value {cab!r}")
    if isinstance(cab, int):
        return cab
    name = str(cab).strip()
    for key, val in cabs.items():
        if key.startswith("_"):
            continue
        if key.lower() == name.lower():
            return val
    raise ToneSpecError(
        f"Unknown cabinet {cab!r} (known: "
        f"{[k for k in cabs if not k.startswith('_')]})"
    )


# --------------------------------------------------------------------------- #
# FX block builders
# --------------------------------------------------------------------------- #
def _block_params(spec_block: dict, device_params: list[str]) -> dict:
    """Map friendly lowercase spec keys to device CamelCase keys, scaled to 0-1."""
    out = {}
    for dev_key in device_params:
        out[dev_key] = _norm(spec_block.get(dev_key.lower(), _DEFAULT))
    return out


def _build_typed_fx(spec_block: dict, fx_def: dict, default_type: str) -> dict:
    """Build a modulation/echo/reverb block, choosing the asset from its 'type'."""
    types = fx_def["types"]
    type_name = spec_block.get("type", default_type)
    chosen = _match_type(type_name, types)
    asset = types[chosen]["asset"]
    block = {"@asset": asset, "@enabled": bool(spec_block.get("enabled", False))}
    block.update(_block_params(spec_block, types[chosen]["params"]))
    if fx_def.get("has_wetDry"):
        block["@wetDry"] = _norm(spec_block.get("mix", _DEFAULT))
    return block


def _match_type(name, types: dict) -> str:
    for key in types:
        if key.lower() == str(name).strip().lower():
            return key
    raise ToneSpecError(f"Unknown FX type {name!r} (expected one of {list(types)})")


# --------------------------------------------------------------------------- #
# top-level builder
# --------------------------------------------------------------------------- #
def build_preset(spec: dict) -> dict:
    """Build a complete .thrl6p document (dict) from a tone spec."""
    fx = _REF["fx"]
    env = _REF["envelope"]

    amp_spec = spec.get("amp", {})
    amp_asset = resolve_amp(
        amp_spec.get("category"), amp_spec.get("model"), asset=amp_spec.get("asset")
    )
    cab_type = resolve_cab(spec.get("cab"))

    eq = spec.get("eq", {})
    amp_block = {
        "@asset": amp_asset,
        "Drive": _norm(eq.get("gain", _DEFAULT)),       # 'Gain' knob -> Drive
        "Bass": _norm(eq.get("bass", _DEFAULT)),
        "Mid": _norm(eq.get("mid", _DEFAULT)),
        "Treble": _norm(eq.get("treble", _DEFAULT)),
        "Master": _norm(eq.get("master", 70)),
    }

    comp_spec = spec.get("compressor", {})
    comp_block = {
        "@asset": fx["compressor"]["asset"],
        "@enabled": bool(comp_spec.get("enabled", False)),
        "Sustain": _norm(comp_spec.get("sustain", 30)),
        "Level": _norm(comp_spec.get("level", 80)),
    }

    gate_spec = spec.get("gate", {})
    gate_block = {
        "@asset": fx["gate"]["asset"],
        "@enabled": bool(gate_spec.get("enabled", False)),
        "Thresh": _gate_thresh_db(gate_spec.get("thresh", env["gate_threshold_db"]["default_ui"])),
        "Decay": _norm(gate_spec.get("decay", 20)),
    }

    tone = {
        "THRGroupGate": gate_block,
        "THRGroupFX1Compressor": comp_block,
        "THRGroupFX2Effect": _build_typed_fx(
            spec.get("modulation", {}), fx["modulation"], "Chorus"),
        "THRGroupFX3EffectEcho": _build_typed_fx(
            spec.get("echo", {}), fx["echo"], "Tape"),
        "THRGroupFX4EffectReverb": _build_typed_fx(
            spec.get("reverb", {}), fx["reverb"], "Hall"),
        "THRGroupCab": {"@asset": fx["cab"]["asset"], "SpkSimType": cab_type},
        "THRGroupAmp": amp_block,
        "global": {"THRPresetParamTempo": int(spec.get("tempo", env["default_tempo"]))},
    }

    return {
        "data": {
            "meta": {"name": str(spec.get("name", "Untitled")), "tnid": 0},
            "device": int(spec.get("device", env["device"])),
            "tone": tone,
            "device_version": int(spec.get("device_version", env["device_version"])),
        },
        "meta": dict(env["outer_meta"]),
        "schema": env["schema"],
        "version": env["version"],
    }


def amp_label(asset: str) -> str:
    """Reverse-map an amp @asset to its display name, e.g. 'Modern Hi Gain'."""
    for cat, models in _REF["amps"]["guitar"].items():
        for model, a in models.items():
            if a == asset:
                return f"{cat} {model}"
    for cat, a in _REF["amps"]["bass"].items():
        if a == asset:
            return f"{cat} Bass"
    for mic, a in _REF["amps"]["acoustic"].items():
        if a == asset:
            return f"Acoustic ({mic})"
    return asset


def cab_name(spk_sim_type: int) -> str:
    """Reverse-map a SpkSimType int to its cabinet name."""
    if spk_sim_type >= 16:
        return "BYPASS / no cab"
    for name, val in _REF["cabinets"].items():
        if name.startswith("_") or name in ("Flat", "BYPASS", "None"):
            continue
        if val == spk_sim_type:
            return name
    return f"SpkSimType {spk_sim_type}"


def preset_summary(preset: dict) -> dict:
    """Human-readable summary of a built preset (for UIs / logging)."""
    tone = preset["data"]["tone"]
    amp = tone["THRGroupAmp"]
    active = []
    label = {"THRGroupFX1Compressor": "Compressor", "THRGroupFX2Effect": "Modulation",
             "THRGroupFX3EffectEcho": "Echo", "THRGroupFX4EffectReverb": "Reverb",
             "THRGroupGate": "Gate"}
    for grp, name in label.items():
        blk = tone.get(grp, {})
        if blk.get("@enabled"):
            extra = blk.get("@asset", "")
            active.append(f"{name} ({extra})" if extra and name != "Gate" else name)
    return {
        "name": preset["data"]["meta"]["name"],
        "device": preset["data"]["device"],
        "amp": amp_label(amp["@asset"]),
        "amp_asset": amp["@asset"],
        "cab": cab_name(tone["THRGroupCab"]["SpkSimType"]),
        "gain": round(amp["Drive"] * 100),
        "eq": {k: round(amp[k.capitalize()] * 100) for k in ("bass", "mid", "treble")},
        "master": round(amp["Master"] * 100),
        "active_fx": active,
    }


def write_thrl6p(spec: dict, out_dir="output", filename: str | None = None) -> Path:
    """Build the preset and write it as <name>.thrl6p in `out_dir`. Returns the path."""
    preset = build_preset(spec)
    name = filename or f"{preset['data']['meta']['name']}.thrl6p"
    if not name.endswith(".thrl6p"):
        name += ".thrl6p"
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    dest = out_path / name
    with open(dest, "w", encoding="utf-8") as fh:
        json.dump(preset, fh, indent=2)
        fh.write("\n")
    return dest
