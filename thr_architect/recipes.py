"""Natural-language -> tone spec heuristics.

This is a deterministic fallback / building block. The Claude skill normally does the
musical interpretation itself (it has the full reference data), but `describe_to_spec`
gives a sensible spec for plain-language requests like "warm blues lead with a little
spring reverb" or "tight modern djent rhythm".

Strategy: start from a neutral base, find the best-matching *genre/role* recipe for the
overall character, then layer tone- and FX-descriptor adjustments on top.
"""
from __future__ import annotations

import copy

# --------------------------------------------------------------------------- #
# base + genre/role recipes (values are 0-100)
# --------------------------------------------------------------------------- #
_BASE: dict = {
    "amp": {"category": "Classic", "model": "Crunch"},
    "cab": "British 4x12",
    "eq": {"gain": 50, "bass": 50, "mid": 50, "treble": 50, "master": 70},
    "tempo": 110,
    "compressor": {"enabled": False, "sustain": 30, "level": 80},
    "gate": {"enabled": False, "thresh": 54, "decay": 20},
    "modulation": {"enabled": False, "type": "Chorus", "mix": 35, "depth": 25, "freq": 12, "feedback": 15, "pre": 50},
    "echo": {"enabled": False, "type": "Tape", "mix": 25, "time": 38, "bass": 30, "treble": 35, "feedback": 22},
    "reverb": {"enabled": False, "type": "Hall", "mix": 28, "decay": 30, "predelay": 20, "tone": 50, "time": 25},
}

# keyword -> partial spec override. First matching recipe wins for amp/cab/eq core;
# later we still layer descriptor tweaks.
_GENRE_RECIPES: list[tuple[tuple[str, ...], dict]] = [
    (("djent", "metalcore", "deathcore", "tight metal"),
     {"amp": {"category": "Modern", "model": "Hi Gain"}, "cab": "Fuel 4x12",
      "eq": {"gain": 75, "bass": 55, "mid": 35, "treble": 60, "master": 70},
      "gate": {"enabled": True, "thresh": 60, "decay": 18}}),
    (("metal", "thrash", "heavy", "brutal", "death"),
     {"amp": {"category": "Modern", "model": "Hi Gain"}, "cab": "Brown 4x12",
      "eq": {"gain": 78, "bass": 58, "mid": 40, "treble": 58, "master": 70},
      "gate": {"enabled": True, "thresh": 58, "decay": 20}}),
    (("hard rock", "80s", "hair", "shred", "satriani", "vai", "evh", "van halen", "brown sound"),
     {"amp": {"category": "Modern", "model": "Lead"}, "cab": "American 4x12",
      "eq": {"gain": 68, "bass": 50, "mid": 55, "treble": 62, "master": 72},
      "echo": {"enabled": True, "mix": 22, "type": "Tape"},
      "reverb": {"enabled": True, "type": "Plate", "mix": 22}}),
    (("blues", "srv", "stevie", "gilmour", "bb king", "texas"),
     {"amp": {"category": "Boutique", "model": "Crunch"}, "cab": "Boutique 2x12",
      "eq": {"gain": 52, "bass": 52, "mid": 60, "treble": 50, "master": 72},
      "reverb": {"enabled": True, "type": "Spring", "mix": 28, "time": 22, "tone": 52}}),
    (("classic rock", "acdc", "ac/dc", "marshall", "plexi", "led zeppelin", "rock"),
     {"amp": {"category": "Classic", "model": "Crunch"}, "cab": "British 4x12",
      "eq": {"gain": 58, "bass": 52, "mid": 58, "treble": 55, "master": 72}}),
    (("lead", "solo", "liquid", "singing", "sustain"),
     {"amp": {"category": "Boutique", "model": "Lead"}, "cab": "Vintage 4x12",
      "eq": {"gain": 65, "bass": 48, "mid": 62, "treble": 55, "master": 72},
      "compressor": {"enabled": True, "sustain": 45, "level": 80},
      "echo": {"enabled": True, "type": "Digital Delay", "mix": 28, "time": 42, "feedback": 30},
      "reverb": {"enabled": True, "type": "Hall", "mix": 30}}),
    (("jazz", "smooth", "mellow", "warm clean"),
     {"amp": {"category": "Classic", "model": "Clean"}, "cab": "American 2x12",
      "eq": {"gain": 30, "bass": 55, "mid": 55, "treble": 42, "master": 70},
      "reverb": {"enabled": True, "type": "Room", "mix": 22}}),
    (("funk", "funky", "nile", "wah"),
     {"amp": {"category": "Classic", "model": "Clean"}, "cab": "American 1x12",
      "eq": {"gain": 40, "bass": 48, "mid": 55, "treble": 60, "master": 70},
      "compressor": {"enabled": True, "sustain": 35, "level": 82}}),
    (("country", "twang", "tele", "telecaster", "chicken"),
     {"amp": {"category": "Classic", "model": "Clean"}, "cab": "California 1x12",
      "eq": {"gain": 42, "bass": 45, "mid": 50, "treble": 65, "master": 70},
      "compressor": {"enabled": True, "sustain": 30, "level": 80},
      "reverb": {"enabled": True, "type": "Spring", "mix": 25}}),
    (("clean", "ambient", "shimmer", "dreamy", "chime", "sparkle"),
     {"amp": {"category": "Modern", "model": "Clean"}, "cab": "California 1x12",
      "eq": {"gain": 28, "bass": 50, "mid": 48, "treble": 58, "master": 72},
      "modulation": {"enabled": True, "type": "Chorus", "mix": 38},
      "reverb": {"enabled": True, "type": "Hall", "mix": 35, "decay": 45}}),
    (("acoustic", "unplugged", "singer songwriter"),
     {"amp": {"category": "Acoustic", "model": "Condenser"}, "cab": None,
      "eq": {"gain": 25, "bass": 52, "mid": 50, "treble": 55, "master": 72},
      "reverb": {"enabled": True, "type": "Hall", "mix": 25}}),
    (("bass", "bassist", "low end"),
     {"amp": {"category": "Classic", "model": "Bass"}, "cab": None,
      "eq": {"gain": 45, "bass": 60, "mid": 45, "treble": 50, "master": 72},
      "compressor": {"enabled": True, "sustain": 35, "level": 80}}),
]

# tone descriptors -> eq deltas (added to whatever the recipe set)
_TONE_TWEAKS: list[tuple[tuple[str, ...], dict]] = [
    (("warm", "dark", "smooth", "round"), {"treble": -12, "mid": +5}),
    (("bright", "crisp", "cutting", "sharp", "glassy"), {"treble": +14}),
    (("scooped", "modern metal"), {"mid": -18, "bass": +6}),
    (("fat", "thick", "beefy", "full"), {"mid": +12, "bass": +8}),
    (("tight", "punchy"), {"bass": -10}),
    (("boomy", "heavy low"), {"bass": +14}),
    (("crunchy", "gritty", "driven", "overdriven"), {"gain": +12}),
    (("high gain", "saturated", "heavy gain"), {"gain": +20}),
    (("low gain", "edge of breakup", "clean-ish"), {"gain": -18}),
]

# fx descriptors -> block enables/overrides
_FX_TWEAKS: list[tuple[tuple[str, ...], dict]] = [
    (("reverb", "spacious", "roomy", "cathedral", "hall"), {"reverb": {"enabled": True}}),
    (("spring reverb",), {"reverb": {"enabled": True, "type": "Spring"}}),
    (("plate",), {"reverb": {"enabled": True, "type": "Plate"}}),
    (("delay", "echo", "repeats"), {"echo": {"enabled": True}}),
    (("tape echo", "slapback"), {"echo": {"enabled": True, "type": "Tape"}}),
    (("digital delay",), {"echo": {"enabled": True, "type": "Digital Delay"}}),
    (("chorus", "lush", "wide"), {"modulation": {"enabled": True, "type": "Chorus"}}),
    (("tremolo",), {"modulation": {"enabled": True, "type": "Tremolo"}}),
    (("flanger",), {"modulation": {"enabled": True, "type": "Flanger"}}),
    (("phaser",), {"modulation": {"enabled": True, "type": "Phaser"}}),
    (("compressed", "compressor", "squashed", "sustain"), {"compressor": {"enabled": True}}),
    (("gate", "gated", "tight palm", "noise gate"), {"gate": {"enabled": True}}),
]


def _deep_merge(base: dict, override: dict) -> None:
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], val)
        else:
            base[key] = val


def _apply_eq_deltas(spec: dict, deltas: dict) -> None:
    eq = spec["eq"]
    for key, delta in deltas.items():
        eq[key] = max(0, min(100, eq.get(key, 50) + delta))


def describe_to_spec(text: str, name: str | None = None) -> dict:
    """Convert a free-text tone description into a tone spec (0-100 values)."""
    t = f" {text.lower()} "
    spec = copy.deepcopy(_BASE)

    # 1) pick the first genre/role recipe whose any keyword appears
    for keywords, recipe in _GENRE_RECIPES:
        if any(kw in t for kw in keywords):
            _deep_merge(spec, copy.deepcopy(recipe))
            break

    # 2) layer tone-descriptor EQ tweaks
    for keywords, deltas in _TONE_TWEAKS:
        if any(kw in t for kw in keywords):
            _apply_eq_deltas(spec, deltas)

    # 3) layer FX descriptor enables/overrides
    for keywords, override in _FX_TWEAKS:
        if any(kw in t for kw in keywords):
            _deep_merge(spec, copy.deepcopy(override))

    spec["name"] = name or _default_name(text)
    return spec


def _default_name(text: str) -> str:
    words = [w for w in text.strip().split() if w.isalnum()]
    return " ".join(w.capitalize() for w in words[:4]) or "Generated Tone"
