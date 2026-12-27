"""Checks a packaged app from the inside: `--self-test report.txt`.

The GitHub build runs this on Windows and macOS before anything is published.
It drives the real server and real job processes against stand-ins for
the AI providers and paper databases.
"""

import json
import os
import sys
import tempfile
import time
import traceback
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.parse import quote


class Window:
    """What the app's window does, without a window."""

    def __init__(self, address):
        self.base = address.split("/?")[0]
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(CookieJar())
        )
        self.page = self.opener.open(address).read().decode()

    def ask(self, path, body=None, raw=None):
        data = raw if raw is not None else json.dumps(body or {}).encode()
        request = urllib.request.Request(f"{self.base}/api/{path}", data, {"X-Rehearsal": "1"})
        try:
            return json.loads(self.opener.open(request).read())
        except urllib.error.HTTPError as error:
            raise AssertionError(json.loads(error.read())["error"]) from None

    def upload(self, path):
        return self.ask("upload?name=" + quote(path.name), raw=path.read_bytes())["upload"]

    def finish(self, job_id, limit=900):
        end = time.time() + limit
        while time.time() < end:
            detail = self.ask("job", {"id": job_id})
            if detail["status"] != "running":
                return detail
            time.sleep(0.3)
        raise AssertionError("The job did not finish in time.")


def checks(folder, report):
    from . import keys, latex, server, standin

    if "REHEARSAL_KEY_FILE" not in os.environ:
        store = keys._store()
        assert store is not None, "no password store"
        if sys.platform == "win32":  # a Mac without a user at the screen may wait for one here
            entry = ("PaperOrchestra Rehearsal self-test", "test")
            store.set_password(*entry, "secret")
            assert store.get_password(*entry) == "secret"
            store.delete_password(*entry)
        report("password store")
    os.environ["REHEARSAL_KEY_FILE"] = "1"
    for name in keys.ENV.values():
        os.environ.pop(name, None)

    fake = standin.StandIn()
    os.environ["GOOGLE_GEMINI_BASE_URL"] = os.environ["REHEARSAL_STANDIN"] = fake.address

    app, _, address = server.start()
    window = Window(address)
    assert "PaperOrchestra" in window.page
    for name in ("app.js", "app.css", "fonts/google-sans-latin-wght-normal.woff2"):
        assert window.opener.open(f"{window.base}/{name}").status == 200
    report("window contents")
    assert latex.tectonic(), "Tectonic is missing"
    report("LaTeX engine")

    def finish(kind, **body):
        job = window.ask(kind, body)["id"]
        detail = window.finish(job)
        assert detail["status"] == "done", (kind, detail["result"], detail["log"][-1500:])
        return job, detail["result"], detail

    # Works before any provider is connected.
    paper, project = standin.pdf(folder), standin.project(folder)
    _, result, _ = finish("check", upload=window.upload(project), blind=True)
    verdicts = {r["key"]: r["verdict"] for r in result["references"]}
    assert verdicts == {"smith2020": "found"}, verdicts
    bib = folder / "refs.bib"
    bib.write_text(
        standin.BIB + "@article{bad, title={A Result That Was Withdrawn Later}, author={Jones, A.}, year={2015}}\n"
        "@article{ghost, title={A Paper Nobody Ever Wrote}, author={Ghost, G.}, year={2021}}\n"
    )
    _, result, _ = finish("check", upload=window.upload(bib))
    verdicts = {r["key"]: r["verdict"] for r in result["references"]}
    assert verdicts == {"smith2020": "found", "bad": "retracted", "ghost": "missing"}, verdicts
    report("check, without a key")

    key = "self-test-key-0123456789"
    assert window.ask("connect", {"provider": "gemini", "key": key})["model"] == "gemini-3.1-pro-preview"
    _, result, detail = finish("review", upload=window.upload(paper), reviewers=3)
    assert [r["name"] for r in result["reviews"]] == ["Methods", "Novelty", "Evidence"]
    places = list(result["located"].values())
    assert places[0]["quote"]["page"] == 1 and places[1]["quote"] is None, places  # an invented quotation is dropped
    assert [c["verdict"] for c in result["claims"]] == ["partly"], result["claims"]
    assert result["closest"][0]["title"] == "A Study of Counting"
    assert detail["spent"]["calls"] == 7 and detail["spent"]["cost"] > 0, detail["spent"]
    assert "review.docx" in detail["files"]
    report("review")

    job, result, _ = finish("revise", upload=window.upload(project), results=standin.RESULTS, rounds=1)
    assert result["check"]["new_numbers"] == ["47.9"], result["check"]
    assert result["check"]["unknown_citations"] == ["ghost2025"], result["check"]
    safe = [c["id"] for c in result["changes"] if not c["warnings"]]
    assert safe and len(safe) < len(result["changes"])
    window.ask("decide", {"id": job, "decisions": {i: True for i in safe}})
    window.ask("assemble", {"id": job})
    mine = (app.jobs.folder(job) / "my_version.tex").read_text(encoding="utf-8")
    assert "3.5 hours" in mine and "47.9" not in mine
    assert "my_version.pdf" in window.ask("job", {"id": job})["files"]
    report("revise, with accepted changes only")

    asked = len(fake.calls)
    window.ask("resume", {"id": job})
    assert window.finish(job)["status"] == "done"
    assert len(fake.calls) == asked, "resuming asked the model again"
    report("resume without paying twice")

    job, result, _ = finish("respond", upload=window.upload(paper), reviews=standin.REVIEWS)
    assert len(result["points"]) == 3 and "third model" in " ".join(result["missed"]), result
    window.ask("reply", {"id": job, "replies": {"0": "My own answer."}})
    assert "My own answer." in (app.jobs.folder(job) / "response.md").read_text(encoding="utf-8")
    report("respond")

    draft = {
        "title": "Draft",
        "idea": "We count events with two models. " * 5,
        "results": standin.RESULTS * 2,
        "figures": [],
    }
    _, result, detail = finish("write", template="ieee-conference", **draft)
    assert result["references"] == 1 and "draft.pdf" in detail["files"]
    states = {p["name"]: p["state"] for p in detail["parts"]}
    assert set(states.values()) == {"done"} and "literature" in states, states
    report("write")

    # The same work through the other two protocols.
    for provider in ("local", "anthropic"):
        assert (
            window.ask("connect", {"provider": provider, "key": key, "url": fake.address + "/v1"})["model"]
            == "test-model"
        )
        before = len(fake.calls)
        finish("review", upload=window.upload(paper), reviewers=1)
        files = sum(n for _, n in fake.calls[before:])
        assert (files == 0) == (provider == "local"), (provider, files)
        finish("write", template="article", **draft)
        report(f"review and write through {provider}")

    window.ask("connect", {"provider": "gemini", "key": key})
    fake.fail = (429, "You exceeded your current quota", "RESOURCE_EXHAUSTED")
    job = window.ask("review", {"upload": window.upload(paper), "reviewers": 1, "closest_work": False})
    detail = window.finish(job["id"])
    assert detail["status"] == "failed" and "billing" in detail["result"]["error"], detail["result"]
    assert key not in json.dumps(detail)
    report("clear error when the key has no quota")


def main(path):
    lines = []

    def report(name):
        lines.append(f"ok      {name}")
        Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        os.environ["REHEARSAL_CONFIG"] = str(Path(folder) / "config")
        os.environ["REHEARSAL_LIBRARY"] = str(Path(folder) / "library")
        try:
            checks(Path(folder), report)
        except BaseException:
            lines.append("FAILED\n" + traceback.format_exc())
            Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
            return 1
    lines.append("All checks passed.")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0
