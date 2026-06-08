# thr-tone-architect

Generate Yamaha **THR-II** guitar tones and export them as `.thrl6p` presets you can load
onto the amp through **THR Remote**. Drive it from natural language ("warm SRV blues lead"),
explicit amp/cab/EQ/FX choices, or a JSON spec — or use it as a Claude Code skill.

## Why this exists

A previous batch generator produced ~234 presets that were all silently stuck on **one amp**
(`THR10C_Mini`) — every "preset" sounded the same because the amp/cab asset was never set.
The root cause: the popular hand-written spec (`amp_id` / `amp_mode` / `cab_id` integers,
0–100 values) **does not match the real `.thrl6p` format**. This project reverse-engineers
the real format from the THR Remote app and writes correct files.

## The real `.thrl6p` format

- It's JSON with a fixed envelope (`schema: "L6Preset"`, `version: 5`, `device`).
- **`device` must match the connected amp.** If it doesn't, THR Remote imports the EQ and
  effects but **silently ignores the amp and cabinet** (they stay on whatever is loaded).
  The default is `2359296`; set yours with `--device` / `spec["device"]` — see
  [Find your device ID](#find-your-device-id).
- **The noise-gate `Thresh` is in dB, not 0–1** (e.g. `-33.0`). The 0–100 UI value maps via
  `dB = (ui − 100) × 0.96` over the engine range `[-96, 0]`; the builder converts
  automatically. Gate `Decay` is normalized 0–1.
- The amp and each effect are chosen by **named asset strings**, e.g.
  `"THRGroupAmp": {"@asset": "THR10X_Brown2", "Drive": 0.75, ...}` — not numeric IDs.
- The cabinet is an integer `THRGroupCab.SpkSimType`.
- **Every knob is a normalized float 0.0–1.0** (THR Remote shows 0–100; divide by 100).
  The "Gain" knob is stored as `Drive`.
- All **8 tone groups are always present**; effects toggle with `@enabled`:
  Gate, FX1 Compressor, FX2 Modulation, FX3 Echo, FX4 Reverb, Cab, Amp, and `global` (tempo).

The complete, authoritative mapping — amp grid, cabinets, FX assets and the exact parameter
ranges/curves — is in [`reference/thr_models.json`](reference/thr_models.json). It is taken
directly from the app's **`AssetDefs.plist`** engine catalog (`engineID`, display names,
value curves), which is ground truth. (An earlier version inferred the grid by joining
factory presets with the xlsx; that mislabeled 4 amp cells because the xlsx's own category
labels are wrong for some presets — `AssetDefs.plist` resolved it.)

### Amp grid (category × model → `@asset`)

|         | Classic | Boutique | Modern |
|---------|---------|----------|--------|
| Clean   | THR10C_Deluxe | THR10C_BJunior2 | THR30_Carmen |
| Crunch  | THR10C_DC30 | THR30_SR101 | THR10C_Mini |
| Lead    | THR10_Lead | THR30_Blondie | THR10X_Brown1 |
| Hi Gain | THR10_Modern | THR30_FLead | THR10X_Brown2 |
| Special | THR10_Brit | THR10X_South | THR30_Stealth |

Plus Bass / Acoustic / Flat amps. Cabinets map to `SpkSimType` 0–16 (`16` = BYPASS / flat).
This grid and the cabinet indices are taken **verbatim from the app's `AssetDefs.plist`**
(the engine's own `engineID` ↔ display-name catalog), and a test asserts they stay in sync.

## Install

Pure standard-library Python 3.9+. No dependencies.

```bash
git clone <this repo> && cd thr-tone-architect
python3 -m thr_architect --list      # sanity check
```

## Windows app (no Python needed)

Prefer a double-click app? Download **`THR-Tone-Architect.exe`** from the
[Releases](../../releases) page (or the latest *Build Windows EXE* run under
[Actions](../../actions) → artifacts). Run it, type the tone you want (e.g. *"warm boutique
blues lead with light spring reverb"*), pick a save folder, and click **Generate Preset** —
it shows the amp/cab/EQ it chose and writes the `.thrl6p`. It auto-detects your device ID
from THR Remote when possible.

The `.exe` is produced automatically by `.github/workflows/build-windows.yml` (PyInstaller on
a Windows runner). To build it yourself on Windows:

```bat
pip install pyinstaller
pyinstaller --onefile --windowed --name "THR-Tone-Architect" ^
    --add-data "reference/thr_models.json;reference" gui.py
```

You can also run the app from source on any OS: `python3 gui.py` (or `python3 gui.py
--console` for a text wizard).

## Usage (command line)

```bash
# Natural language
python3 -m thr_architect --describe "tight modern djent rhythm" --name "Djent" -o output

# Explicit
python3 -m thr_architect --name "Blues Lead" --amp "Boutique/Crunch" --cab "Boutique 2x12" \
    --gain 52 --mid 60 --reverb "spring:mix=28,tone=55" -o output

# From a spec file
python3 -m thr_architect --spec my_tone.json -o output

# Inspect available models / cabs / fx
python3 -m thr_architect --list
```

FX flags use `type:key=val,key=val` with 0–100 values, e.g.
`--reverb "hall:mix=34,decay=50"`, `--echo "tape:mix=25,time=38"`, `--mod "chorus:mix=40"`.

### Batch-generate from a spreadsheet

`scripts/from_xlsx.py` turns a settings spreadsheet (columns: preset name, amp
category/model, gain, EQ, cabinet, and per-effect type/values) into one `.thrl6p` per row:

```bash
python3 scripts/from_xlsx.py "THR ii Preset Settings.xlsx" -o output
```

It uses only the standard library (reads the `.xlsx` zip directly) and reports any cabinet
names it couldn't match.

## Find your device ID

The default device id (`2359296`) may not be your amp. Two ways to find yours:

```bash
# macOS, while THR Remote has connected to your amp at least once:
cat "$HOME/Library/Application Support/Yamaha/THR Remote/deviceConnection.json"
#   -> {"lastDeviceID": 2359296}
```

Or save any preset from your amp to a file via THR Remote and read its `"device"` field.
Then pass it: `--device <id>` (CLI) or `"device": <id>` (spec / Python API).

### Python API

```python
from thr_architect import build_preset, write_thrl6p

spec = {
    "name": "Crunch Rhythm",
    "amp": {"category": "Classic", "model": "Crunch"},   # or {"asset": "THR10C_DC30"}
    "cab": "British 4x12",
    "eq": {"gain": 58, "bass": 52, "mid": 58, "treble": 55, "master": 72},
    "reverb": {"enabled": True, "type": "Room", "mix": 22},
}
write_thrl6p(spec, "output")          # -> output/Crunch Rhythm.thrl6p
```

## Loading onto the THR-II

Generated files land in `output/`. Open **THR Remote**, import the `.thrl6p`, and save it to
a user memory slot on the amp (or drag it in). The amp/cab now actually change per preset.

## As a Claude Code skill

`.claude/skills/thr-tone-generator/SKILL.md` lets Claude generate tones conversationally —
just ask for "a THR tone for …" and it picks the amp/cab/EQ/FX and exports the file.

## Tests

```bash
python3 -m pytest tests/        # golden-fixture tests use the installed THR Remote app if present
```

## Verification notes

- **Amp grid & cabinets** are asserted against the live `AssetDefs.plist` by
  `tests/test_builder.py` (skipped if the app isn't installed), so they can't silently drift.
- **The xlsx is not authoritative for amp category.** Cross-checking the 41 presets that
  also ship as factory files, ~9 have an xlsx category label that disagrees with the real
  file (e.g. the sheet calls a `THR10C_Mini` preset "Boutique Crunch" but the app shows it as
  "Modern Crunch"). The generator follows the **app's** mapping, so the category shown in THR
  Remote matches the xlsx label's intent. If you want presets that *also* exist as factory
  files to copy their exact factory amp/cab instead, that overlay can be added.
- **Device id** must match your amp (`--device`); default `2359296`. See
  [Find your device ID](#find-your-device-id).

## Disclaimer

Independent, unofficial project — not affiliated with or endorsed by Yamaha. "THR" is a
Yamaha trademark. The amp/cabinet/effect mappings were derived by inspecting the THR Remote
application's own published asset catalog for interoperability. Use at your own risk; always
keep backups of presets you care about.

## License

MIT — see [LICENSE](LICENSE).
