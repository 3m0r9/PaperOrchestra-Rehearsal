"""The app's own web server: this computer only, this window only.

It listens on 127.0.0.1, wants a secret that only the app's window is given,
and refuses other host names, so no website can reach it through the browser.
"""

import hmac
import json
import mimetypes
import re
import secrets
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import HOMEPAGE, VERSION, keys, latex, papers, providers
from .jobs import Jobs
from .paths import UI, config_dir, library_dir, save_settings, settings
from .work.write import templates

MAX_UPLOAD = 200_000_000
FIGURES = {".pdf", ".png", ".jpg"}


class App:
    def __init__(self):
        self.secret = secrets.token_urlsafe(32)
        self.last_seen, self.seen = time.time(), set()  # signs of life from the page
        self.jobs = Jobs()
        self.uploads = config_dir() / "uploads"
        shutil.rmtree(self.uploads, ignore_errors=True)
        self.uploads.mkdir(parents=True)

    # --- Uploads ---

    def save_upload(self, name, stream, length):
        name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", Path(name).name).strip(". ") or "file"
        folder = self.uploads / secrets.token_hex(8)
        folder.mkdir()
        with open(folder / name, "wb") as out:
            while length > 0:
                chunk = stream.read(min(length, 1 << 20))
                if not chunk:
                    raise papers.PaperError("The file did not arrive completely. Try again.")
                out.write(chunk)
                length -= len(chunk)
        return {"upload": folder.name, "name": name}

    def upload(self, token):
        if not re.fullmatch(r"[0-9a-f]{16}", str(token or "")):
            raise papers.PaperError("Choose a file first.")
        found = list((self.uploads / token).glob("*"))
        if not found:
            raise papers.PaperError("That file is no longer available. Choose it again.")
        return found[0]

    # --- Requests from the window ---

    def provider(self):
        """The provider in use, its model and its address."""
        saved = settings()
        name = saved.get("provider", "gemini")
        return name, saved.get("connected", {}).get(name, {})

    def state(self, _):
        saved, (current, using) = settings(), self.provider()
        connected = saved.get("connected", {})
        return {
            "version": VERSION,
            "homepage": HOMEPAGE,
            "library": str(library_dir()),
            "jobs": self.jobs.list(),
            "provider": current,
            "model": using.get("model"),
            "ready": bool(using.get("model")) and self._has_key(current),
            "providers": [
                {
                    "id": name,
                    "label": about["label"],
                    "keys": about["keys"],
                    "has_key": self._has_key(name) and name in connected,
                    "model": connected.get(name, {}).get("model"),
                    "models": connected.get(name, {}).get("models", []),
                    "url": connected.get(name, {}).get("url") or about.get("url"),
                }
                for name, about in providers.PROVIDERS.items()
            ],
            "has_scholar_key": bool(keys.get("scholar")),
            "templates": sorted(templates()),
            "latex": bool(latex.tectonic() or shutil.which("pdflatex")),
        }

    @staticmethod
    def _has_key(name):
        return name == "local" or bool(keys.get(name))

    def connect(self, body):
        name = body.get("provider")
        if name not in providers.PROVIDERS:
            raise papers.PaperError("Choose a provider.")
        key = str(body.get("key", "")).strip() or keys.get(name)
        if name != "local" and not re.fullmatch(r"[\x21-\x7e]{20,400}", key):
            raise papers.PaperError("That does not look like a key. Copy the whole key and paste it again.")
        url = (
            providers.check_url(str(body.get("url") or providers.PROVIDERS[name]["url"]).strip())
            if name != "gemini"
            else None
        )
        try:
            names = providers.available(name, key, url)
            working, problem = providers.first_working(name, key, names, url)
        except Exception as error:
            raise papers.PaperError(providers.explain(error)) from None
        if not names:
            raise papers.PaperError("No model was found. Download one in Ollama or LM Studio first.")
        if not working:
            raise papers.PaperError(providers.explain(problem or "404"))
        if key and name != "local":
            keys.put(name, key)
        connected = settings().get("connected", {}) | {name: {"model": working, "models": names[:300], "url": url}}
        save_settings(provider=name, connected=connected)
        return {"model": working}

    def forget(self, body):
        name = body.get("provider")
        if name not in providers.PROVIDERS:
            raise papers.PaperError("Choose a provider.")
        if name != "local":
            keys.forget(name)
        connected = settings().get("connected", {})
        connected.pop(name, None)
        save_settings(connected=connected, provider=next(iter(connected), "gemini"))
        return {}

    def set_scholar_key(self, body):
        key = str(body.get("key", "")).strip()
        keys.put("scholar", key) if key else keys.forget("scholar")
        return {}

    def set_model(self, body):
        name, model = body.get("provider"), str(body.get("model", ""))
        connected = settings().get("connected", {})
        if name not in connected or not re.fullmatch(r"[\w./:@+-]{1,200}", model):
            raise papers.PaperError("Choose a model from the list.")
        connected[name]["model"] = model
        save_settings(provider=name, connected=connected)
        return {}

    def _ai(self):
        """What a job needs to know to reach the model, without the key."""
        name, using = self.provider()
        if not using.get("model") or not self._has_key(name):
            raise papers.PaperError("Connect an AI provider in Settings first.")
        return {
            "provider": name,
            "model": using["model"],
            "url": using.get("url"),
            "scholar_key": bool(keys.get("scholar")),
        }

    def _pdf(self, body):
        if body.get("from_job"):  # rehearse a draft this app made
            name = body.get("file")
            if name not in ("draft.pdf", "suggested.pdf", "my_version.pdf"):
                raise papers.PaperError("That file cannot be used here.")
            source = self.jobs.folder(body["from_job"]) / name
        else:
            source = self.upload(body.get("upload"))
        if source.suffix.lower() != ".pdf":
            raise papers.PaperError("This needs a PDF. In Word, choose File, Save As, PDF.")

        def prepare(folder):
            shutil.copy(source, folder / source.name)
            return {"file": source.name}

        return str(body.get("title") or source.stem)[:120], prepare

    def _latex(self, source):
        def prepare(folder):
            project = folder / "project"
            project.mkdir()
            if source.suffix.lower() == ".zip":
                papers.unzip(source, project)
            else:
                shutil.copy(source, project / source.name)
            return {"main": papers.find_main(project).relative_to(project).as_posix()}

        return prepare

    def start_review(self, body):
        ai, (title, prepare) = self._ai(), self._pdf(body)
        return {
            "id": self.jobs.create(
                "review",
                title,
                prepare,
                **ai,
                venue=str(body.get("venue", ""))[:200],
                reviewers=min(max(int(body.get("reviewers", 3)), 1), 5),
                closest_work=bool(body.get("closest_work", True)),
                panel="google" if body.get("panel") == "google" else "specialists",
            )
        }

    def start_check(self, body):
        options = {"blind": bool(body.get("blind")), "page_limit": min(max(int(body.get("page_limit") or 0), 0), 500)}
        if body.get("from_job"):
            title, prepare = self._pdf(body)
        else:
            source = self.upload(body.get("upload"))
            kind, title = source.suffix.lower(), source.stem
            if kind in (".zip", ".tex"):
                prepare = self._latex(source)
            elif kind in (".pdf", ".bib"):

                def prepare(folder):
                    shutil.copy(source, folder / source.name)
                    return {"file": source.name}
            else:
                raise papers.PaperError("Use a PDF, a .bib file, or your LaTeX as a ZIP or .tex file.")
        return {"id": self.jobs.create("check", title, prepare, **options)}

    def start_revise(self, body):
        ai, source = self._ai(), self.upload(body.get("upload"))
        if source.suffix.lower() not in (".zip", ".tex"):
            raise papers.PaperError("Revising needs your LaTeX: a ZIP from Overleaf, or a single .tex file.")
        return {
            "id": self.jobs.create(
                "revise",
                source.stem,
                self._latex(source),
                **ai,
                results=str(body.get("results", "")),
                guidelines=str(body.get("guidelines", "")),
                rounds=min(max(int(body.get("rounds", 2)), 1), 3),
            )
        }

    def start_respond(self, body):
        ai, (title, prepare) = self._ai(), self._pdf(body)
        reviews = str(body.get("reviews", "")).strip()
        if len(reviews) < 80:
            raise papers.PaperError("Paste the reviews you received, word for word.")
        return {"id": self.jobs.create("respond", title, prepare, **ai, reviews=reviews[:200_000])}

    def start_write(self, body):
        ai = self._ai()
        title, idea, results = (str(body.get(k, "")).strip() for k in ("title", "idea", "results"))
        template = body.get("template")
        if len(idea) < 100 or len(results) < 100:
            raise papers.PaperError("Describe the idea and the results in at least a few sentences each.")
        own = self.upload(body.get("own_template")) if template == "own" else None
        if not own and template not in templates():
            raise papers.PaperError("Choose a template.")
        figures = [(self.upload(f.get("upload")), str(f.get("caption", ""))) for f in body.get("figures", [])]
        for path, _ in figures:
            if path.suffix.lower() not in FIGURES:
                raise papers.PaperError(f"{path.name} cannot be used. Figures must be PDF, PNG or JPG.")

        def prepare(folder):
            if own:
                self._own_template(own, folder / "template")
            listed = []
            for path, caption in figures:
                (folder / "figures").mkdir(exist_ok=True)
                name = re.sub(r"[^\w.-]+", "_", path.stem) + path.suffix.lower()
                shutil.copy(path, folder / "figures" / name)
                listed.append({"name": name, "caption": caption or "No caption provided."})
            return {"figures": listed}

        return {
            "id": self.jobs.create(
                "write",
                title or "Untitled draft",
                prepare,
                **ai,
                idea=idea,
                results=results,
                template=template,
            )
        }

    @staticmethod
    def _own_template(archive, folder):
        """Turn a venue's template ZIP into the layout PaperOrchestra expects."""
        if archive.suffix.lower() != ".zip":
            raise papers.PaperError("Your template must be a ZIP with its .tex file and style files.")
        unpacked = folder.parent / "unpacked"
        unpacked.mkdir()
        papers.unzip(archive, unpacked)
        main = papers.find_main(unpacked)
        shutil.copytree(main.parent, folder)
        shutil.rmtree(unpacked)
        if main.name != "template.tex":
            (folder / main.name).replace(folder / "template.tex")
        if not (folder / "guidelines.md").is_file():
            papers.write_text(folder / "guidelines.md", "Keep the document class, packages and layout of the template.")
        if not (folder / "references.bib").is_file():
            papers.write_text(folder / "references.bib", "")

    def routes(self):
        jobs = self.jobs
        done = lambda f: lambda b: f(b) or {}  # noqa: E731
        return {
            "state": self.state,
            "ping": lambda b: {},
            "connect": self.connect,
            "forget": self.forget,
            "scholar-key": self.set_scholar_key,
            "model": self.set_model,
            "review": self.start_review,
            "check": self.start_check,
            "revise": self.start_revise,
            "respond": self.start_respond,
            "write": self.start_write,
            "resume": done(lambda b: jobs.resume(b.get("id"))),
            "reply": done(lambda b: jobs.reply(b.get("id"), b.get("replies", {}))),
            "job": lambda b: jobs.detail(b.get("id")),
            "stop": done(lambda b: jobs.stop(b.get("id"))),
            "remove": done(lambda b: jobs.remove(b.get("id"))),
            "tick": done(lambda b: jobs.tick(b.get("id"), b.get("ticked", []))),
            "decide": done(lambda b: jobs.decide(b.get("id"), b.get("decisions", {}))),
            "assemble": done(lambda b: jobs.assemble(b.get("id"))),
            "open": done(lambda b: jobs.open(b.get("id"), b.get("file"))),
            "example": lambda b: {"id": jobs.add_example()},
        }


def handler(app):
    routes = app.routes()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def send(self, status, body, kind, **headers):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
            for name, value in headers.items():
                self.send_header(name.replace("_", "-"), value)
            self.end_headers()
            self.wfile.write(body)

        def refuse(self, status, message):
            self.close_connection = True
            self.send(status, json.dumps({"error": message}).encode(), "application/json")

        def local(self):
            return self.headers.get("Host", "") == f"127.0.0.1:{self.server.server_port}"

        def allowed(self):
            cookies = dict(c.strip().split("=", 1) for c in self.headers.get("Cookie", "").split(";") if "=" in c)
            if not self.local() or not hmac.compare_digest(cookies.get("rehearsal", "").encode(), app.secret.encode()):
                return False
            app.last_seen = time.time()
            app.seen.add(urlparse(self.path).path)
            return True

        def do_GET(self):
            url = urlparse(self.path)
            given = parse_qs(url.query).get("key", [""])[0]
            if url.path == "/" and given and self.local() and hmac.compare_digest(given.encode(), app.secret.encode()):
                return self.send(
                    303,
                    b"",
                    "text/plain",
                    Location="/",
                    Set_Cookie=f"rehearsal={app.secret}; HttpOnly; SameSite=Strict; Path=/",
                )
            if not self.allowed():
                return self.refuse(403, "Open PaperOrchestra Rehearsal from its own window.")
            path = (UI / (unquote(url.path).lstrip("/") or "index.html")).resolve()
            if not path.is_relative_to(UI.resolve()) or not path.is_file():
                return self.refuse(404, "Not found.")
            kind = "font/woff2" if path.suffix == ".woff2" else mimetypes.guess_type(path.name)[0]
            if path.suffix == ".js":  # some Windows registries say text/plain
                kind = "text/javascript"
            self.send(200, path.read_bytes(), kind or "application/octet-stream")

        def do_POST(self):
            # A custom header cannot be sent by a form on another website.
            if not self.allowed() or self.headers.get("X-Rehearsal") != "1":
                return self.refuse(403, "Open PaperOrchestra Rehearsal from its own window.")
            try:
                length = int(self.headers.get("Content-Length", 0))
            except ValueError:
                return self.refuse(400, "Bad request.")
            if not 0 <= length <= MAX_UPLOAD:
                return self.refuse(413, "Files can be up to 200 MB.")
            url = urlparse(self.path)
            try:
                if url.path == "/api/upload":
                    answer = app.save_upload(parse_qs(url.query).get("name", ["file"])[0], self.rfile, length)
                elif url.path.startswith("/api/") and url.path[5:] in routes:
                    body = json.loads(self.rfile.read(length) or b"{}")
                    answer = routes[url.path[5:]](body if isinstance(body, dict) else {})
                else:
                    self.rfile.read(length)
                    return self.refuse(404, "Not found.")
            except (papers.PaperError, ValueError) as error:
                return self.refuse(400, str(error))
            except Exception as error:
                return self.refuse(500, f"Something went wrong: {error}")
            self.send(200, json.dumps(answer).encode(), "application/json")

    return Handler


def start():
    """Serve in the background. Returns (app, server, address for the window)."""
    app = App()
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler(app))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return app, server, f"http://127.0.0.1:{server.server_port}/?key={app.secret}"
