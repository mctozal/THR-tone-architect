#!/usr/bin/env python3
"""Batch-convert the 'THR ii Preset Settings.xlsx' reference sheet into .thrl6p files.

Reads every preset row (Classic/Boutique/Modern category) and emits one correct preset
with the right amp asset, cabinet, EQ, and full FX chain — fixing the old batch that was
locked to a single amp. Uses only the standard library (parses the .xlsx zip directly).

    python3 scripts/from_xlsx.py "/path/to/THR ii Preset Settings.xlsx" -o output
"""
from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from thr_architect import builder  # noqa: E402

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

# Only genuine spelling typos in the sheet. 'Mods 4x12', 'British Blues 2x12' and
# 'American 4x10' are REAL cabinets (SpkSimType 6/9/14) — not aliased.
CAB_ALIASES = {
    "Amercan 4x12": "American 4x12",        # typo
}
ACOUSTIC_MIC = {"Classic": "Condenser", "Boutique": "Tube", "Modern": "Dynamic"}


def parse_sheet(xlsx_path: str) -> list[dict]:
    with zipfile.ZipFile(xlsx_path) as zf:
        shared = [
            "".join(t.text or "" for t in si.iter(NS + "t"))
            for si in ET.fromstring(zf.read("xl/sharedStrings.xml"))
        ]
        sheet = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))

    def colnum(ref: str) -> int:
        letters = re.match(r"[A-Z]+", ref).group()
        n = 0
        for ch in letters:
            n = n * 26 + (ord(ch) - 64)
        return n

    rows = []
    for row in sheet.iter(NS + "row"):
        cells = {}
        for c in row.findall(NS + "c"):
            v = c.find(NS + "v")
            if v is None:
                continue
            cells[colnum(c.get("r"))] = shared[int(v.text)] if c.get("t") == "s" else v.text
        rows.append(cells)
    return rows


def num(value):
    """Sheet value -> float, or None for blanks/'NA'."""
    if value is None:
        return None
    s = str(value).strip()
    if s == "" or s.upper() == "NA":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def amp_for(category: str, model: str) -> dict:
    if model in ("Clean", "Crunch", "Lead", "Hi Gain", "Special"):
        return {"category": category, "model": model}
    if model == "Bass":
        return {"category": "Bass", "model": category}
    if model == "Acoustic":
        return {"category": "Acoustic", "model": ACOUSTIC_MIC.get(category, "Condenser")}
    if model == "Flat":
        return {"category": "Flat", "model": category}   # per-category flat voicing
    raise builder.ToneSpecError(f"unknown model {model!r}")


def row_to_spec(r: dict, cab_warnings: list[str]) -> dict:
    cat, model = r.get(3), r.get(4)

    cab_name = r.get(10)
    if cab_name is None or str(cab_name).strip().upper() == "NA":
        cab = None
    else:
        cab_name = str(cab_name).strip()
        if cab_name in CAB_ALIASES:
            cab_warnings.append(f"{r.get(1)}: '{cab_name}' -> '{CAB_ALIASES[cab_name]}'")
            cab_name = CAB_ALIASES[cab_name]
        cab = cab_name

    spec = {
        "name": str(r.get(1)).strip(),
        "amp": amp_for(cat, model),
        "cab": cab,
        "eq": {
            "gain": num(r.get(5)) or 50,
            "master": num(r.get(6)) or 70,
            "bass": num(r.get(7)) or 50,
            "mid": num(r.get(8)) or 50,
            "treble": num(r.get(9)) or 50,
        },
    }

    # Compressor (cols 13 Sustain, 14 Level) — enabled when present
    sustain, level = num(r.get(13)), num(r.get(14))
    if sustain is not None or level is not None:
        spec["compressor"] = {"enabled": True, "sustain": sustain or 30, "level": level or 80}

    # Gate (cols 15 Threshold, 16 Decay)
    thresh, gdecay = num(r.get(15)), num(r.get(16))
    if thresh is not None:
        spec["gate"] = {"enabled": True, "thresh": thresh, "decay": gdecay or 20}

    # Modulation / Effect (17 Type, 18 Speed, 19 Depth, 20 PreDelay, 21 Feedback, 22 Mix)
    etype = r.get(17)
    if etype and etype.upper() != "NA":
        spec["modulation"] = {
            "enabled": True, "type": etype,
            "speed": num(r.get(18)), "freq": num(r.get(18)),
            "depth": num(r.get(19)), "pre": num(r.get(20)),
            "feedback": num(r.get(21)), "mix": num(r.get(22)),
        }

    # Echo (23 Type, 24 Time, 25 Feedback, 26 Bass, 27 Treble, 28 Mix)
    ectype = r.get(23)
    if ectype and ectype.upper() != "NA":
        spec["echo"] = {
            "enabled": True, "type": ectype,
            "time": num(r.get(24)), "feedback": num(r.get(25)),
            "bass": num(r.get(26)), "treble": num(r.get(27)), "mix": num(r.get(28)),
        }

    # Reverb (29 Type, 30 Spring-Time, 31 Decay, 32 PreDelay, 33 Tone, 34 Mix)
    rtype = r.get(29)
    if rtype and rtype.upper() != "NA":
        spec["reverb"] = {
            "enabled": True, "type": rtype,
            "time": num(r.get(30)), "decay": num(r.get(31)),
            "predelay": num(r.get(32)), "tone": num(r.get(33)), "mix": num(r.get(34)),
        }

    # drop None knob values so builder uses its neutral defaults
    for block in spec.values():
        if isinstance(block, dict):
            for k in [k for k, v in block.items() if v is None]:
                del block[k]
    return spec


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("xlsx", help="path to THR ii Preset Settings.xlsx")
    p.add_argument("-o", "--out", default="output", help="output directory (default: output)")
    args = p.parse_args(argv)

    rows = parse_sheet(args.xlsx)
    data = [r for r in rows if r.get(1) and r.get(3) in ("Classic", "Boutique", "Modern")]

    cab_warnings: list[str] = []
    written, errors = 0, []
    seen: dict[str, int] = {}
    for r in data:
        try:
            spec = row_to_spec(r, cab_warnings)
            name = spec["name"]
            seen[name] = seen.get(name, 0) + 1          # de-duplicate identical names
            safe = re.sub(r"[/\\:]+", "-", name)         # path-safe filename
            fname = safe if seen[name] == 1 else f"{safe} ({seen[name]})"
            builder.write_thrl6p(spec, out_dir=args.out, filename=fname)
            written += 1
        except builder.ToneSpecError as exc:
            errors.append(f"{r.get(1)}: {exc}")

    print(f"wrote {written}/{len(data)} presets to {args.out}/")
    if cab_warnings:
        print(f"\n{len(cab_warnings)} cabinet substitution(s) (sheet name not a native cab):")
        for w in cab_warnings:
            print(f"  {w}")
    if errors:
        print(f"\n{len(errors)} row(s) skipped:")
        for e in errors:
            print(f"  {e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
