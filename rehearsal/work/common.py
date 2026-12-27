"""Shared by all jobs: progress, model answers and reports."""

import json
import os
import threading
import time

from .. import papers

MODEL = "chosen-model"  # PaperOrchestra passes a name around; the client ignores it


class Stage:
    """Reports progress to the window and keeps the raw log beside it."""

    def __init__(self, folder):
        self.events = open(folder / "events.jsonl", "a", encoding="utf-8", buffering=1)
        self.log = open(folder / "log.txt", "a", encoding="utf-8", buffering=1)
        self.secrets = [v for k, v in os.environ.items() if k.endswith("_KEY") and len(v) > 7]
        self.lock = threading.Lock()
        self.on_line = None
        self.partial = ""
        self.last_api_error = ""

    def part(self, name, state, note=""):
        with self.lock:
            self.events.write(json.dumps({"at": time.time(), "part": name, "state": state, "note": note}) + "\n")

    def write(self, text):
        for secret in self.secrets:
            text = text.replace(secret, "[key]")
        with self.lock:
            self.log.write(text)
            *lines, self.partial = (self.partial + text).split("\n")
        for line in lines:
            if "Gemini API call failed" in line:
                self.last_api_error = line
            if self.on_line:
                self.on_line(line)
        return len(text)

    def flush(self):
        self.log.flush()

    def isatty(self):
        return False


def as_list(value):
    if isinstance(value, dict):
        value = [f"{k}: {v}" for k, v in value.items()]
    if isinstance(value, str):
        value = [value]
    return [str(v).strip() for v in value or [] if str(v).strip()]


def counted(items, one, many):
    return f"{len(items)} {one if len(items) == 1 else many}"


def paged(pages):
    return "\n".join(f"[Page {n}]\n{text}" for n, text in enumerate(pages, 1))


def ask_json(contents, key, system=None):
    """Ask for JSON with a list under `key`, through PaperOrchestra's own retries."""
    from utils.gemini_utils import call_gemini_with_contents

    config = {"temperature": 0.2}
    if system:
        config["system_instruction"] = system
    answer = call_gemini_with_contents(contents=contents, model_name=MODEL, generation_configs=config, max_retries=3)[
        "parsed_response"
    ]
    if isinstance(answer, list):
        return [a for a in answer if a]
    found = answer.get(key) if isinstance(answer, dict) else None
    return found if isinstance(found, list) else []


def text_of(item, name, limit=3000):
    return str(item.get(name) or "").strip()[:limit]


def quoted(pages, text):
    """A quotation with its page, or an empty one if the words are not there."""
    page = papers.find_quote(pages, text)
    return {"text": " ".join(text.split()), "page": page} if page else None
