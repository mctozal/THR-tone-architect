"""Entry point for the desktop app / PyInstaller build.

Run directly:  python gui.py
Build a Windows .exe with PyInstaller (see .github/workflows/build-windows.yml).
"""
import sys

from thr_architect.app import main

if __name__ == "__main__":
    sys.exit(main())
