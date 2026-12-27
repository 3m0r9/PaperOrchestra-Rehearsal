"""The same end-to-end check that runs inside the packaged app."""

import subprocess
import sys


def test_the_whole_app(tmp_path):
    report = tmp_path / "report.txt"
    done = subprocess.run([sys.executable, "-X", "utf8", "-m", "rehearsal", "--self-test", str(report)])
    assert done.returncode == 0, report.read_text()
