import http.client
import json
import os

import pytest

from rehearsal import keys, server
from rehearsal.work.common import Stage


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("REHEARSAL_CONFIG", str(tmp_path / "config"))
    monkeypatch.setenv("REHEARSAL_LIBRARY", str(tmp_path / "library"))
    monkeypatch.setenv("REHEARSAL_KEY_FILE", "1")
    for name in list(os.environ):
        if name.endswith("_API_KEY"):
            monkeypatch.delenv(name)
    running, web, _ = server.start()
    running.port = web.server_port
    yield running
    web.shutdown()


def ask(app, method="POST", path="/api/state", body=b"{}", **changes):
    headers = {"Host": f"127.0.0.1:{app.port}", "Cookie": f"rehearsal={app.secret}", "X-Rehearsal": "1", **changes}
    connection = http.client.HTTPConnection("127.0.0.1", app.port)
    connection.request(method, path, body, {k: v for k, v in headers.items() if v is not None})
    answer = connection.getresponse()
    return answer.status, answer.read()


def test_the_window_gets_in(app):
    status, body = ask(app)
    assert status == 200 and json.loads(body)["ready"] is False


@pytest.mark.parametrize(
    "changes",
    [
        {"Cookie": None},
        {"Cookie": "rehearsal=wrong"},
        {"X-Rehearsal": None},
        {"Host": "evil.example"},
    ],
)
def test_everybody_else_is_refused(app, changes):
    assert ask(app, **changes)[0] == 403


def test_pages_need_the_secret_and_stay_in_their_folder(app):
    assert ask(app, "GET", "/", None, Cookie=None)[0] == 403
    assert ask(app, "GET", "/", None)[0] == 200
    assert ask(app, "GET", "/..%2f..%2fLICENSE", None)[0] == 404


@pytest.mark.parametrize(
    "route, body",
    [
        ("job", {"id": "../config"}),
        ("open", {"id": "example-review", "file": "../../x"}),
        ("review", {"upload": "../x"}),
        ("connect", {"provider": "gemini", "key": "short"}),
        ("connect", {"provider": "nobody", "key": "k" * 30}),
        ("connect", {"provider": "openai", "key": "k" * 30, "url": "http://example.com/v1"}),
        ("model", {"provider": "gemini", "model": "x; rm"}),
        ("resume", {"id": "../x"}),
    ],
)
def test_bad_requests_get_a_message(app, route, body):
    status, answer = ask(app, path="/api/" + route, body=json.dumps(body).encode())
    assert status == 400 and json.loads(answer)["error"]


def test_upload_names_are_made_safe(app):
    status, answer = ask(app, path="/api/upload?name=..%2F..%2Fa%3Ab.pdf", body=b"x")
    saved = json.loads(answer)
    assert status == 200 and "/" not in saved["name"]
    assert app.upload(saved["upload"]).parent.parent == app.uploads


def test_ticks_and_the_example_are_kept(app):
    job_id = json.loads(ask(app, path="/api/example")[1])["id"]
    ask(app, path="/api/tick", body=json.dumps({"id": job_id, "ticked": ["one"]}).encode())
    detail = json.loads(ask(app, path="/api/job", body=json.dumps({"id": job_id}).encode())[1])
    assert detail["ticked"] == ["one"] and detail["status"] == "done"


def test_saved_key_is_private_and_can_be_removed(app):
    keys.put("gemini", "k" * 30)
    assert keys.get("gemini") == "k" * 30
    assert keys._file().stat().st_mode & 0o077 == 0
    keys.forget("gemini")
    assert keys.get("gemini") == ""


def test_the_log_never_shows_a_key(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "very-secret-key")
    stage = Stage(tmp_path)
    stage.write("failed with very-secret-key\n")
    assert (tmp_path / "log.txt").read_text() == "failed with [key]\n"
