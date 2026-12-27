"""Download what the app is built from: PaperOrchestra and Tectonic.

Both are pinned. PaperOrchestra is checked by commit and Tectonic by SHA-256,
so a build always contains the versions that were tested.
"""

import hashlib
import io
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAPER_ORCHESTRA = "93a0d18f4d099aacf786c329e274f2c50777243f"
TECTONIC = "0.16.9"
BUILDS = {
    ("win32", "x86_64"): "x86_64-pc-windows-msvc.zip",
    ("darwin", "arm64"): "aarch64-apple-darwin.tar.gz",
    ("darwin", "x86_64"): "x86_64-apple-darwin.tar.gz",
    ("linux", "x86_64"): "x86_64-unknown-linux-musl.tar.gz",
}
SHA256 = {
    # To update: python scripts/fetch_vendor.py --print-hashes
    "x86_64-pc-windows-msvc.zip": "131a24604785a9600989a3d91225f597df52ac06f00aeffe86fd529f99ee5cdd",
    "aarch64-apple-darwin.tar.gz": "edb67c61aba768289f6da441c9e6f523cfaff4f8b2a5708523ef29c543f8e88e",
    "x86_64-apple-darwin.tar.gz": "79d8839fa3594bfea9b2bf2ac0a0455bcc4d0de956a5e5c403107e9a72f79e86",
    "x86_64-unknown-linux-musl.tar.gz": "60b13a0826ae7ad9ce34b4a2df06bff2cfcfa6dda8a915477c0cbb84e1a4a902",
}
KEEP = ("LICENSE", "methods", "autoraters", "utils", "templates")


def tectonic_url(build):
    base = "https://github.com/tectonic-typesetting/tectonic/releases/download"
    return f"{base}/tectonic%40{TECTONIC}/tectonic-{TECTONIC}-{build}"


def fetch_tectonic():
    machine = {"amd64": "x86_64", "aarch64": "arm64"}.get(platform.machine().lower(), platform.machine().lower())
    build = BUILDS.get((sys.platform, machine))
    if not build:
        sys.exit(f"There is no Tectonic build for {sys.platform} {machine}.")
    data = urllib.request.urlopen(tectonic_url(build)).read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256[build]:
        sys.exit(f"Tectonic does not match its checksum: {digest}")
    folder = ROOT / "bin"
    folder.mkdir(exist_ok=True)
    name = "tectonic.exe" if sys.platform == "win32" else "tectonic"
    if build.endswith(".zip"):
        content = zipfile.ZipFile(io.BytesIO(data)).read(name)
    else:
        content = tarfile.open(fileobj=io.BytesIO(data)).extractfile(name).read()
    (folder / name).write_bytes(content)
    (folder / name).chmod(0o755)
    print(f"Tectonic {TECTONIC} is ready.")


def fetch_paper_orchestra():
    target = ROOT / "vendor" / "paper_orchestra"
    checkout = ROOT / "vendor" / "checkout"
    shutil.rmtree(checkout, ignore_errors=True)
    shutil.rmtree(target, ignore_errors=True)
    checkout.mkdir(parents=True)

    def git(*args):
        subprocess.run(["git", "-C", str(checkout), *args], check=True)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", "https://github.com/google-research/paper-orchestra.git", PAPER_ORCHESTRA)
    git("checkout", "-q", PAPER_ORCHESTRA)
    target.mkdir()
    for name in KEEP:
        source = checkout / name
        shutil.copytree(source, target / name) if source.is_dir() else shutil.copy(source, target / name)
    shutil.rmtree(checkout, ignore_errors=True)
    print(f"PaperOrchestra {PAPER_ORCHESTRA[:7]} is ready.")


if __name__ == "__main__":
    if "--print-hashes" in sys.argv:
        for build in BUILDS.values():
            print(f'    "{build}": "{hashlib.sha256(urllib.request.urlopen(tectonic_url(build)).read()).hexdigest()}",')
    else:
        fetch_paper_orchestra()
        fetch_tectonic()
