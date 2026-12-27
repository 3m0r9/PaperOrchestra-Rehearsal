# Build with: pyinstaller packaging/app.spec
#
# Two programs share one folder. The app has a window. The worker has none and
# runs one job, so stopping a job can never take the window down with it.

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))
from rehearsal import APP_NAME, VERSION

ENGINE = "tectonic.exe" if sys.platform == "win32" else "tectonic"
if not (ROOT / "bin" / ENGINE).is_file() or not (ROOT / "vendor" / "paper_orchestra").is_dir():
    raise SystemExit("Run this first: python scripts/fetch_vendor.py")

data = [
    (str(ROOT / "rehearsal" / "ui"), "rehearsal/ui"),
    (str(ROOT / "rehearsal" / "example.json"), "rehearsal"),
    (str(ROOT / "rehearsal" / "templates"), "rehearsal/templates"),
    (str(ROOT / "vendor" / "paper_orchestra"), "vendor/paper_orchestra"),
    (str(ROOT / "LICENSE"), "."), (str(ROOT / "NOTICE"), "."),
    *copy_metadata("google-genai"),
]
# PaperOrchestra is loaded at run time, so PyInstaller cannot see its imports.
hidden = [
    "rehearsal.engine", "rehearsal.selftest", "rehearsal.standin", "google.genai", "google.genai.types",
    "json_repair", "numpy", "pydantic", "dotenv", "requests", "rich", "thefuzz", "thefuzz.fuzz", "tqdm",
    "keyring.backends.Windows", "keyring.backends.macOS", "keyring.backends.SecretService",
    *collect_submodules("rehearsal"),
]
excluded = ["tkinter", "matplotlib", "cv2", "pymupdf", "fitz", "openai", "streamlit", "pandas", "scipy", "IPython", "pytest"]

analysis = Analysis(
    [str(ROOT / "packaging" / "start.py")], pathex=[str(ROOT)], datas=data, hiddenimports=hidden, excludes=excluded,
    binaries=[(str(ROOT / "bin" / ENGINE), "bin")],
)
archive = PYZ(analysis.pure)
# A fixed hash seed makes a resumed job ask the same questions, so answers can be reused.
options = [("X utf8", None, "OPTION"), ("hash_seed=0", None, "OPTION")]
icon = str(ROOT / "packaging" / ("icon.icns" if sys.platform == "darwin" else "icon.ico"))


def program(name, console):
    return EXE(archive, analysis.scripts, options, exclude_binaries=True, name=name, console=console, icon=icon, upx=False)


folder = COLLECT(
    program(APP_NAME, console=False), program("rehearsal-worker", console=True),
    analysis.binaries, analysis.datas, name=APP_NAME, upx=False,
)
if sys.platform == "darwin":
    BUNDLE(
        folder, name=f"{APP_NAME}.app", icon=icon, version=VERSION, bundle_identifier="io.github.3m0r9.paperorchestra-rehearsal",
        info_plist={"NSHighResolutionCapable": True, "LSMinimumSystemVersion": "12.0", "NSHumanReadableCopyright": "Apache License 2.0"},
    )
