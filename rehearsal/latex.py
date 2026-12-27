"""Turn LaTeX into a PDF without asking the user to install LaTeX.

Tectonic ships with the app and fetches the packages a paper needs. If it
cannot build a paper and the computer has its own LaTeX, that is tried next.
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .paths import BIN

QUIET = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # no console window


class LatexError(Exception):
    pass


def tectonic():
    name = "tectonic.exe" if sys.platform == "win32" else "tectonic"
    bundled = BIN / name
    return str(bundled) if bundled.is_file() else shutil.which("tectonic")


def _run(command, cwd, timeout):
    # The user's own paper is trusted less than the app: no key in its environment.
    env = {k: v for k, v in os.environ.items() if not k.endswith("_KEY")}
    done = subprocess.run(
        command,
        cwd=cwd,
        timeout=timeout,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        **QUIET,
    )
    return done.stdout.decode("utf-8", "replace")


def _with_tectonic(cwd, stem, timeout):
    program = tectonic()
    if not program:
        return "Tectonic is not available."
    return _run(
        [
            program,
            "-X",
            "compile",
            "--untrusted",
            "--keep-logs",
            "-Z",
            "continue-on-errors",
            "-Z",
            "deterministic-mode",
            f"{stem}.tex",
        ],
        cwd,
        timeout,
    )


def _with_system(cwd, stem, source, timeout):
    engine = "xelatex" if re.search(r"fontspec|polyglossia", source) else "pdflatex"
    bib = "biber" if r"\addbibresource" in source else "bibtex"
    if not shutil.which(engine):
        return ""
    tex = [engine, "-no-shell-escape", "-interaction=nonstopmode", f"{stem}.tex"]
    output = ""
    for command in (tex, [bib, stem], tex, tex):
        if shutil.which(command[0]):
            output = _run(command, cwd, timeout)
    return output


def explain(cwd, stem, output, source):
    """The first useful errors, in the order LaTeX met them."""
    if r"\addbibresource" in source and "biber" in output.lower():
        return (
            "This paper uses biblatex with biber, which the app does not include. "
            r"Add the option backend=bibtex to \usepackage{biblatex}, or install LaTeX."
        )
    if re.search(r"(?i)failed to (download|fetch|connect)|dns error|error sending request", output):
        return "The LaTeX packages could not be downloaded. Check your internet connection."
    log = Path(cwd) / f"{stem}.log"
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines() if log.is_file() else []
    found = []
    for i, line in enumerate(lines):
        if line.startswith("!"):
            where = next((x for x in lines[i : i + 12] if x.startswith("l.")), "")
            found.append(f"{line[1:].strip()} {where}".strip())
    found = found or [x for x in output.splitlines() if x.startswith("error")]
    return "\n".join(found[:4]) or "LaTeX produced no PDF."


def build(cwd, stem, timeout=900):
    """Compile cwd/stem.tex and return the PDF's path, or raise LatexError."""
    cwd = Path(cwd)
    source = (cwd / f"{stem}.tex").read_text(encoding="utf-8", errors="replace")
    pdf = cwd / f"{stem}.pdf"
    pdf.unlink(missing_ok=True)
    try:
        output = _with_tectonic(cwd, stem, timeout)
        if not pdf.is_file():
            reason = explain(cwd, stem, output, source)
            _with_system(cwd, stem, source, timeout)
            if not pdf.is_file():
                raise LatexError(reason)
    except subprocess.TimeoutExpired:
        raise LatexError(f"LaTeX took longer than {timeout // 60} minutes.") from None
    return pdf
