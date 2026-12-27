"""Runs one job in its own process, so the app can always stop it.

The process reads job.json, writes progress to events.jsonl, everything
PaperOrchestra prints to log.txt, and the outcome to result.json.
"""

import os
import sys
import traceback
from pathlib import Path

from . import bridge, providers
from .papers import PaperError
from .paths import read_json, write_json
from .work.common import Stage

NEEDS_NO_MODEL = {"check"}


def main(folder):
    folder = Path(folder)
    stage = Stage(folder)
    sys.stdout = sys.stderr = stage
    job = read_json(folder / "job.json")
    # The same paper must give the same PDF, or a resumed job would ask again.
    os.environ["SOURCE_DATE_EPOCH"] = str(int(job["created"]))
    try:
        if job["kind"] not in NEEDS_NO_MODEL:
            backend = providers.connect(job["provider"], os.environ.get("REHEARSAL_KEY", ""), job.get("url"))
            bridge.load(providers.Client(backend, job["provider"], job["model"], folder))
        os.chdir(folder)
        from .work import check, respond, review, revise, write

        run = {"review": review, "check": check, "revise": revise, "respond": respond, "write": write}[job["kind"]].run
        outcome = {"ok": True, **run(folder, job, stage)}
    except PaperError as error:
        outcome = {"ok": False, "error": str(error)}
    except Exception as error:
        traceback.print_exc()
        outcome = {"ok": False, "error": providers.explain(error)}
    write_json(folder / "result.json", outcome)
    stage.flush()
    return 0 if outcome["ok"] else 1
