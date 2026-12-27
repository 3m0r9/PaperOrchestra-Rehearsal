"""Starts jobs, follows them and keeps the library of finished ones.

Every job is a folder in Documents, so the user's results stay
readable without this app.
"""

import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime

from . import docx, keys, latex, papers, providers
from .paths import FROZEN, RESOURCES, WORKER, library_dir, read_json, write_json
from .work import respond, review, revise

OPENABLE = {
    "review.md",
    "review.docx",
    "check.md",
    "check.docx",
    "response.md",
    "response.docx",
    "suggested.pdf",
    "suggested.tex",
    "my_version.pdf",
    "my_version.tex",
    "draft.pdf",
    "draft.tex",
    "log.txt",
}
KINDS = {"review", "check", "revise", "respond", "write"}
KEEP_ON_RESUME = {"job.json", "input", "calls", "usage.jsonl", "log.txt"}


class Jobs:
    def __init__(self):
        self.running = {}
        self.lock = threading.Lock()

    # --- Library ---

    def folder(self, job_id):
        if not re.fullmatch(r"[\w-]+", job_id or ""):
            raise papers.PaperError("Unknown job.")
        folder = library_dir() / job_id
        if not (folder / "job.json").is_file():
            raise papers.PaperError("This item is no longer in your library folder.")
        return folder

    def list(self):
        items = []
        for path in library_dir().glob("*/job.json"):
            if job := read_json(path):
                items.append(
                    {
                        "id": path.parent.name,
                        "kind": job.get("kind"),
                        "title": job.get("title"),
                        "created": job.get("created", 0),
                        "status": self.status(path.parent),
                        "example": bool(job.get("example")),
                    }
                )
        return sorted(items, key=lambda i: -i["created"])

    def status(self, folder):
        if folder.name in self.running:
            return "running"
        result = read_json(folder / "result.json")
        if result is None:
            return "stopped"
        return "done" if result.get("ok") else "failed"

    def detail(self, job_id):
        folder = self.folder(job_id)
        job = read_json(folder / "job.json", {})
        parts = {}
        events = folder / "events.jsonl"
        for line in events.read_text(encoding="utf-8").splitlines() if events.is_file() else []:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            part = parts.setdefault(event["part"], {"name": event["part"], "started": event["at"]})
            part.update(state=event["state"], note=event["note"], updated=event["at"])
        log = folder / "log.txt"
        return {
            "id": job_id,
            "job": {k: v for k, v in job.items() if k not in ("idea", "results", "reviews", "guidelines")},
            "status": self.status(folder),
            "parts": list(parts.values()),
            "result": read_json(folder / "result.json"),
            "ticked": read_json(folder / "ticked.json", []),
            "decisions": read_json(folder / "decisions.json", {}),
            "replies": read_json(folder / "replies.json", {}),
            "spent": providers.spent(folder),
            "files": sorted(n for n in OPENABLE if (folder / n).is_file()),
            "log": log.read_text(encoding="utf-8", errors="replace")[-6000:] if log.is_file() else "",
            "now": time.time(),
        }

    # --- Running ---

    def create(self, kind, title, prepare, **options):
        """Make the job's folder, let `prepare` fill it, then start it."""
        if kind not in KINDS:
            raise papers.PaperError("Unknown kind of job.")
        with self.lock:
            if self.running:
                raise papers.PaperError("Another job is still running. Wait for it or stop it first.")
            safe = re.sub(r"[^\w-]+", "-", title).strip("-_")[:48] or "paper"
            job_id = f"{safe}-{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
            folder = library_dir() / job_id
            (folder / "input").mkdir(parents=True)
            try:
                job = {"kind": kind, "title": title, "created": time.time(), **options}
                job.update(prepare(folder / "input") or {})
                write_json(folder / "job.json", job)
                self._start(folder)
            except Exception:
                shutil.rmtree(folder, ignore_errors=True)
                raise
        return job_id

    def resume(self, job_id):
        """Run a stopped or failed job again. Answers it already has are free."""
        folder = self.folder(job_id)
        with self.lock:
            if self.running:
                raise papers.PaperError("Another job is still running. Wait for it or stop it first.")
            for path in folder.iterdir():
                if path.name not in KEEP_ON_RESUME:
                    shutil.rmtree(path) if path.is_dir() else path.unlink()
            self._start(folder)

    def _start(self, folder):
        command = [str(WORKER)] if FROZEN else [sys.executable, "-X", "utf8", "-m", "rehearsal"]
        job = read_json(folder / "job.json")
        # The job gets the one key it needs, not every key in the environment.
        env = {k: v for k, v in os.environ.items() if k not in keys.ENV.values()}
        env |= {"PYTHONUTF8": "1", "PYTHONHASHSEED": "0"}
        if provider := job.get("provider"):
            env |= {"REHEARSAL_KEY": keys.get(provider), "SEMANTIC_SCHOLAR_API_KEY": keys.get("scholar")}
        process = subprocess.Popen(
            [*command, "--job", str(folder)],
            cwd=str(RESOURCES),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=sys.platform != "win32",
            **latex.QUIET,
        )
        self.running[folder.name] = process
        threading.Thread(target=self._watch, args=(folder, process), daemon=True).start()

    def _watch(self, folder, process):
        process.wait()
        if not (folder / "result.json").is_file() and not (folder / "stopped").exists():
            write_json(
                folder / "result.json", {"ok": False, "error": "The job ended unexpectedly. The log may say why."}
            )
        self.running.pop(folder.name, None)

    def stop(self, job_id):
        folder = self.folder(job_id)
        process = self.running.get(job_id)
        if not process:
            return
        (folder / "stopped").touch()
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, **latex.QUIET)
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.wait(10)

    def stop_all(self):
        for job_id in list(self.running):
            self.stop(job_id)

    def remove(self, job_id):
        folder = self.folder(job_id)
        if job_id in self.running:
            raise papers.PaperError("Stop this job before you delete it.")
        shutil.rmtree(folder)

    # --- What the user decides afterwards ---

    def tick(self, job_id, ticked):
        write_json(self.folder(job_id) / "ticked.json", [str(t) for t in ticked])

    def decide(self, job_id, decisions):
        write_json(self.folder(job_id) / "decisions.json", {str(k): bool(v) for k, v in decisions.items()})

    def assemble(self, job_id):
        folder = self.folder(job_id)
        decisions = read_json(folder / "decisions.json", {})
        try:
            revise.assemble(folder, [int(k) for k, yes in decisions.items() if yes])
        except latex.LatexError as error:
            raise papers.PaperError(f"my_version.tex was saved, but it did not build.\n{error}") from None

    def reply(self, job_id, replies):
        """Keep the author's edits and rewrite the letter with them."""
        folder = self.folder(job_id)
        replies = {str(k): str(v)[:20_000] for k, v in replies.items()}
        write_json(folder / "replies.json", replies)
        respond.export(folder, read_json(folder / "job.json"), read_json(folder / "result.json"), replies)

    def open(self, job_id, name=None):
        folder = self.folder(job_id)
        target = folder
        if name:
            if name not in OPENABLE or not (folder / name).is_file():
                raise papers.PaperError("That file does not exist.")
            target = folder / name
        if sys.platform == "win32":
            os.startfile(target)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(target)])

    def add_example(self):
        """A finished review of an invented paper, to look around without a key."""
        example = read_json(RESOURCES / "rehearsal" / "example.json")
        folder = library_dir() / "example-review"
        folder.mkdir(exist_ok=True)
        job = {**example["job"], "created": time.time(), "example": True}
        write_json(folder / "job.json", job)
        write_json(folder / "result.json", example["result"])
        blocks = review.report(example["result"], job)
        papers.write_text(folder / "review.md", review.as_markdown(blocks))
        docx.save(folder / "review.docx", blocks)
        return folder.name
