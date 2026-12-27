"""Where the app keeps things, in development and when packaged."""

import json
import os
import sys
from pathlib import Path

from . import APP_NAME

FROZEN = getattr(sys, "frozen", False)
RESOURCES = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parent.parent
WORKER = Path(sys.executable).with_name("rehearsal-worker" + (".exe" if sys.platform == "win32" else ""))
UI = RESOURCES / "rehearsal" / "ui"
VENDOR = RESOURCES / "vendor" / "paper_orchestra"
BIN = RESOURCES / "bin"


def config_dir():
    if override := os.environ.get("REHEARSAL_CONFIG"):
        folder = Path(override)
    elif sys.platform == "win32":
        folder = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
    elif sys.platform == "darwin":
        folder = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
        folder = Path(base) / "paperorchestra-rehearsal"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def library_dir():
    """Finished work goes where people can find it: their Documents folder."""
    if override := os.environ.get("REHEARSAL_LIBRARY"):
        folder = Path(override)
    else:
        documents = Path.home() / "Documents"
        folder = (documents if documents.is_dir() else Path.home()) / APP_NAME
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path, data):
    """Write through a temporary file, so a reader never sees half a file."""
    path = Path(path)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def settings():
    return read_json(config_dir() / "settings.json", {}) or {}


def save_settings(**changes):
    merged = {**settings(), **changes}
    write_json(config_dir() / "settings.json", merged)
    return merged
