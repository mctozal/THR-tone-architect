"""Command-line interface for thr_architect.

Examples
--------
Natural language:
    python -m thr_architect --describe "warm boutique blues lead with spring reverb" -o output

Explicit:
    python -m thr_architect --name "Djent Rhythm" --amp "Modern/Hi Gain" --cab "Fuel 4x12" \\
        --gain 75 --bass 55 --mid 35 --treble 60 --gate \\
        --reverb "plate:mix=20" --echo "tape:mix=22,time=35" -o output

From a spec file:
    python -m thr_architect --spec my_tone.json -o output

List the available models:
    python -m thr_architect --list
"""
from __future__ import annotations

import argparse
import json
import sys

from . import builder
from .recipes import describe_to_spec


def _parse_fx(value: str) -> dict:
    """Parse 'type:key=val,key=val' into a spec FX block (enabled by default)."""
    block: dict = {"enabled": True}
    if not value:
        return block
    head, _, rest = value.partition(":")
    head = head.strip()
    if head:
        block["type"] = head.title() if head.lower() != "digital delay" else "Digital Delay"
    for pair in filter(None, (p.strip() for p in rest.split(","))):
        key, _, val = pair.partition("=")
        try:
            block[key.strip().lower()] = float(val)
        except ValueError:
            block[key.strip().lower()] = val
    return block


def _spec_from_args(args) -> dict:
    if args.spec:
        with open(args.spec, encoding="utf-8") as fh:
            spec = json.load(fh)
        if args.name:
            spec["name"] = args.name
        return spec

    if args.describe:
        spec = describe_to_spec(args.describe, name=args.name)
    else:
        spec = {"eq": {}}

    if args.name:
        spec["name"] = args.name

    if args.amp:
        category, _, model = args.amp.partition("/")
        spec["amp"] = {"category": category.strip(), "model": model.strip() or None}
    if args.cab is not None:
        spec["cab"] = None if args.cab.lower() in ("none", "flat", "") else args.cab

    eq = spec.setdefault("eq", {})
    for knob in ("gain", "bass", "mid", "treble", "master"):
        v = getattr(args, knob)
        if v is not None:
            eq[knob] = v
    if args.tempo is not None:
        spec["tempo"] = args.tempo
    if args.device is not None:
        spec["device"] = args.device

    if args.reverb is not None:
        spec["reverb"] = _parse_fx(args.reverb)
    if args.echo is not None:
        spec["echo"] = _parse_fx(args.echo)
    if args.mod is not None:
        spec["modulation"] = _parse_fx(args.mod)
    if args.comp:
        spec["compressor"] = {"enabled": True, "sustain": 35, "level": 80}
    if args.gate:
        spec.setdefault("gate", {})["enabled"] = True

    return spec


def _print_listing() -> None:
    ref = builder.load_reference()
    print("AMP GRID  (category / model -> @asset)")
    for cat, models in ref["amps"]["guitar"].items():
        for model, asset in models.items():
            print(f"  {cat:9} {model:8} -> {asset}")
    print("  Bass:", ", ".join(ref["amps"]["bass"].values()))
    print("  Acoustic:", ", ".join(ref["amps"]["acoustic"].values()))
    print("\nCABINETS:", ", ".join(k for k in ref["cabinets"] if not k.startswith("_")))
    print("\nFX TYPES:")
    for grp in ("modulation", "echo", "reverb"):
        print(f"  {grp:11}:", ", ".join(ref["fx"][grp]["types"]))


def _summary(preset: dict) -> str:
    tone = preset["data"]["tone"]
    amp = tone["THRGroupAmp"]["@asset"]
    cab = tone["THRGroupCab"]["SpkSimType"]
    on = [g.replace("THRGroup", "").replace("FX1", "").replace("FX2", "")
          .replace("FX3Effect", "").replace("FX4Effect", "")
          for g, b in tone.items()
          if isinstance(b, dict) and b.get("@enabled")]
    return (f"amp={amp}  cab.SpkSimType={cab}  "
            f"gain={tone['THRGroupAmp']['Drive']:.2f}  active_fx={on or 'none'}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="thr_architect", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--describe", help="natural-language tone description")
    p.add_argument("--spec", help="path to a JSON tone spec")
    p.add_argument("--name", help="preset name")
    p.add_argument("--amp", help="amp as 'Category/Model', e.g. 'Modern/Hi Gain'")
    p.add_argument("--cab", help="cabinet name, or 'none' for flat")
    for knob in ("gain", "bass", "mid", "treble", "master"):
        p.add_argument(f"--{knob}", type=float, help=f"{knob} 0-100")
    p.add_argument("--tempo", type=int, help="tempo (BPM-ish int)")
    p.add_argument("--device", type=int,
                   help="THR-II device id (default 2359296; must match your amp)")
    p.add_argument("--reverb", help="reverb 'type:key=val,...' e.g. 'hall:mix=34,decay=50'")
    p.add_argument("--echo", help="echo 'type:key=val,...' e.g. 'tape:mix=25'")
    p.add_argument("--mod", help="modulation 'type:key=val,...' e.g. 'chorus:mix=40'")
    p.add_argument("--comp", action="store_true", help="enable compressor")
    p.add_argument("--gate", action="store_true", help="enable noise gate")
    p.add_argument("-o", "--out", default="output", help="output directory (default: output)")
    p.add_argument("--print", dest="to_stdout", action="store_true",
                   help="print JSON to stdout instead of writing a file")
    p.add_argument("--list", action="store_true", help="list available amps/cabs/fx and exit")
    args = p.parse_args(argv)

    if args.list:
        _print_listing()
        return 0

    if not (args.describe or args.spec or args.amp):
        p.error("provide --describe, --spec, or --amp (see --help / --list)")

    try:
        spec = _spec_from_args(args)
        preset = builder.build_preset(spec)
    except builder.ToneSpecError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.to_stdout:
        json.dump(preset, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        dest = builder.write_thrl6p(spec, out_dir=args.out)
        print(f"wrote {dest}")
        print(f"  {_summary(preset)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
