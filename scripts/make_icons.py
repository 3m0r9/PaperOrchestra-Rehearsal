"""Turn packaging/icon.png (1024 pixels) into the formats each system wants."""

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
icon = Image.open(ROOT / "packaging" / "icon.png").convert("RGBA")
icon.save(ROOT / "packaging" / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
icon.save(ROOT / "packaging" / "icon.icns")
icon.resize((256, 256), Image.LANCZOS).save(ROOT / "rehearsal" / "ui" / "icon.png")
