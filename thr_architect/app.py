"""THR Tone Architect — simple desktop app.

Type the tone you want in plain English, click Generate, and it writes a .thrl6p file
you can import in THR Remote. Runs as a window (Tkinter); falls back to a console wizard
if no display is available.

    python -m thr_architect.app
"""
from __future__ import annotations

import sys
from pathlib import Path

from .builder import build_preset, preset_summary, write_thrl6p, ToneSpecError
from .device import detect_device_id
from .recipes import describe_to_spec

APP_TITLE = "THR Tone Architect"


def default_output_dir() -> Path:
    docs = Path.home() / "Documents"
    base = docs if docs.is_dir() else Path.home()
    return base / "THR Presets"


def generate(description: str, name: str, device_id: int, out_dir: str) -> tuple[Path, dict]:
    """Core action shared by GUI and console: research -> spec -> file."""
    if not description.strip():
        raise ToneSpecError("Please describe the tone you want.")
    spec = describe_to_spec(description, name=name.strip() or None)
    spec["device"] = int(device_id)
    preset = build_preset(spec)
    path = write_thrl6p(spec, out_dir=out_dir)
    return path, preset_summary(preset)


def _format_summary(path: Path, s: dict) -> str:
    eq = s["eq"]
    fx = ", ".join(s["active_fx"]) or "none"
    return (
        f"Saved:  {path}\n\n"
        f"Amp:     {s['amp']}  [{s['amp_asset']}]\n"
        f"Cabinet: {s['cab']}\n"
        f"Gain:    {s['gain']}   Master: {s['master']}\n"
        f"EQ:      Bass {eq['bass']}  Mid {eq['mid']}  Treble {eq['treble']}\n"
        f"Effects: {fx}\n"
        f"Device:  {s['device']}\n\n"
        f"Next: open THR Remote and import this file, then save it to a memory slot."
    )


# --------------------------------------------------------------------------- #
# GUI
# --------------------------------------------------------------------------- #
def run_gui() -> int:
    import tkinter as tk
    from tkinter import filedialog, ttk

    device_id, source = detect_device_id()

    root = tk.Tk()
    root.title(APP_TITLE)
    root.minsize(620, 560)
    pad = {"padx": 12, "pady": 6}

    main = ttk.Frame(root, padding=16)
    main.pack(fill="both", expand=True)
    main.columnconfigure(0, weight=1)

    ttk.Label(main, text="THR Tone Architect", font=("Helvetica", 18, "bold")).grid(
        row=0, column=0, sticky="w")
    ttk.Label(main, text="Describe the tone you want — genre, artist, vibe — and click Generate.",
              foreground="#555").grid(row=1, column=0, sticky="w", pady=(0, 10))

    ttk.Label(main, text="Tone description").grid(row=2, column=0, sticky="w")
    desc = tk.Text(main, height=4, wrap="word")
    desc.grid(row=3, column=0, sticky="ew")
    desc.insert("1.0", "warm boutique blues lead with light spring reverb")

    form = ttk.Frame(main)
    form.grid(row=4, column=0, sticky="ew", pady=(10, 0))
    form.columnconfigure(1, weight=1)

    ttk.Label(form, text="Preset name").grid(row=0, column=0, sticky="w", **pad)
    name_var = tk.StringVar(value="My Tone")
    ttk.Entry(form, textvariable=name_var).grid(row=0, column=1, columnspan=2, sticky="ew", **pad)

    ttk.Label(form, text="Device ID").grid(row=1, column=0, sticky="w", **pad)
    dev_var = tk.StringVar(value=str(device_id))
    ttk.Entry(form, textvariable=dev_var, width=14).grid(row=1, column=1, sticky="w", **pad)
    dev_hint = "auto-detected" if source else "default — set yours if amp/cab don't apply"
    ttk.Label(form, text=dev_hint, foreground="#888").grid(row=1, column=2, sticky="w")

    ttk.Label(form, text="Save to").grid(row=2, column=0, sticky="w", **pad)
    out_var = tk.StringVar(value=str(default_output_dir()))
    ttk.Entry(form, textvariable=out_var).grid(row=2, column=1, sticky="ew", **pad)

    def browse():
        chosen = filedialog.askdirectory(initialdir=out_var.get() or str(Path.home()))
        if chosen:
            out_var.set(chosen)
    ttk.Button(form, text="Browse…", command=browse).grid(row=2, column=2, **pad)

    result = tk.Text(main, height=12, wrap="word", state="disabled",
                     background="#f5f5f5", relief="flat")
    result.grid(row=6, column=0, sticky="nsew", pady=(12, 0))
    main.rowconfigure(6, weight=1)

    def show(text: str, error: bool = False):
        result.configure(state="normal")
        result.delete("1.0", "end")
        result.insert("1.0", ("⚠ " + text) if error else text)
        result.configure(state="disabled")

    def on_generate():
        try:
            path, summary = generate(desc.get("1.0", "end"), name_var.get(),
                                     int(dev_var.get()), out_var.get())
            show(_format_summary(path, summary))
        except (ToneSpecError, ValueError) as exc:
            show(str(exc), error=True)
        except Exception as exc:  # noqa: BLE001 - surface anything to the user
            show(f"Unexpected error: {exc}", error=True)

    ttk.Button(main, text="Generate Preset", command=on_generate).grid(
        row=5, column=0, sticky="ew", pady=(12, 0))

    root.mainloop()
    return 0


# --------------------------------------------------------------------------- #
# console fallback
# --------------------------------------------------------------------------- #
def run_console() -> int:
    device_id, source = detect_device_id()
    print(f"== {APP_TITLE} ==")
    print(f"Device ID: {device_id}" + (f"  (detected from {source})" if source else "  (default)"))
    desc = input("Describe the tone you want: ").strip()
    name = input("Preset name [My Tone]: ").strip() or "My Tone"
    out = input(f"Save folder [{default_output_dir()}]: ").strip() or str(default_output_dir())
    try:
        path, summary = generate(desc, name, device_id, out)
    except ToneSpecError as exc:
        print(f"Error: {exc}")
        return 2
    print("\n" + _format_summary(path, summary))
    return 0


def main() -> int:
    # Allow forcing console with --console; otherwise try GUI then fall back.
    if "--console" in sys.argv:
        return run_console()
    try:
        return run_gui()
    except Exception:  # noqa: BLE001 - no display, missing tk, etc.
        return run_console()


if __name__ == "__main__":
    raise SystemExit(main())
