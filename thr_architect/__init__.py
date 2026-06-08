"""thr_architect — generate Yamaha THR-II .thrl6p presets from high-level tone specs.

Public API:
    build_preset(spec)        -> dict   (the full .thrl6p document)
    write_thrl6p(spec, path)  -> Path    (writes the file, returns its path)
    resolve_amp(category, model) -> str  (amp @asset)
    load_reference()          -> dict    (the model/asset reference data)
"""
from .builder import (
    build_preset,
    write_thrl6p,
    resolve_amp,
    resolve_cab,
    load_reference,
    ToneSpecError,
)

__all__ = [
    "build_preset",
    "write_thrl6p",
    "resolve_amp",
    "resolve_cab",
    "load_reference",
    "ToneSpecError",
]
