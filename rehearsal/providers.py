"""One way to talk to every AI provider.

PaperOrchestra only ever calls `client.models.generate_content(...)` from
Google's library. `Client` answers that same call, so its agents run unchanged
on Gemini, OpenAI, Claude, OpenRouter or a model on this computer.

It also remembers every answer in the job's folder. When a stopped job starts
again, finished steps are read back instead of being paid for twice.
"""

import base64
import hashlib
import io
import json
import re
import threading
import time
from collections import Counter
from types import SimpleNamespace
from urllib.parse import urlparse

import requests

from .paths import read_json, write_json

PROVIDERS = {
    "gemini": {
        "label": "Google Gemini",
        "keys": "https://aistudio.google.com/apikey",
        "prefer": ["gemini-3.1-pro-preview", "gemini-3.8-flash"],
    },
    "openai": {
        "label": "OpenAI",
        "keys": "https://platform.openai.com/api-keys",
        "url": "https://api.openai.com/v1",
        "prefer": [],
    },
    "anthropic": {
        "label": "Anthropic Claude",
        "keys": "https://platform.claude.com/settings/keys",
        "url": "https://api.anthropic.com/v1",
        "prefer": ["claude-opus-5-6", "claude-sonnet-5-6"],
    },
    "openrouter": {
        "label": "OpenRouter",
        "keys": "https://openrouter.ai/keys",
        "url": "https://openrouter.ai/api/v1",
        "prefer": [],
    },
    "local": {
        "label": "On this computer",
        "keys": "https://ollama.com/download",
        "url": "http://127.0.0.1:11434/v1",
        "prefer": [],
    },
}

# US dollars per million tokens (input, output), read from the providers' own
# pages on 2026-12-27. Models that are not listed show tokens without a cost.
PRICES = {
    "gemini-3.1-pro-preview": (2, 12),
    "gemini-3.8-flash": (1.5, 7.5),
    "claude-fable-5-2": (8, 40),
    "claude-opus-5-6": (4, 20),
    "claude-sonnet-5-6": (2, 10),
}
NOT_FOR_TEXT = re.compile(
    r"image|tts|audio|live|embed|robotics|computer-use|veo|imagen|customtools|research|whisper|dall|moderation|"
    r"realtime|transcribe|sora|search|codex|instruct|davinci|babbage"
)
PAGES_AS_IMAGES = 12


class ProviderError(Exception):
    """An error from a provider, with its HTTP status in the text."""


def is_local(url):
    return urlparse(url).hostname in ("127.0.0.1", "localhost", "::1")


def check_url(url):
    """Keys and papers may only leave this computer over HTTPS."""
    parts = urlparse(url)
    if parts.scheme == "https" and parts.hostname or parts.scheme == "http" and is_local(url):
        return url.rstrip("/")
    raise ValueError("Use an https address, or http://127.0.0.1 for a model on this computer.")


def explain(error):
    """Turn a provider's error into what happened and what to do about it."""
    text = str(error)
    low = text.lower()
    if "api key not valid" in low or "api_key_invalid" in low or "401" in text or "invalid x-api-key" in low:
        return "This key was not accepted. Copy it again from your provider's website."
    if (
        "429" in text
        or "402" in text
        or "resource_exhausted" in low
        or "credit balance" in low
        or "insufficient_quota" in low
    ):
        return (
            "Your key has reached its limit for this model. You may need to turn on billing or add credit. "
            "Choose a smaller model in Settings, or wait and try again."
        )
    if "404" in text or "not_found" in low:
        return "This model is not available to your key. Choose another one in Settings."
    if "location is not supported" in low:
        return "Google does not offer the Gemini API in your country. Choose another provider in Settings."
    if "403" in text or "permission_denied" in low:
        return "Your key is not allowed to do this. Create a new one on your provider's website."
    if "cut off" in low:
        return text
    if "token" in low and ("exceed" in low or "maximum" in low or "too long" in low) or "context length" in low:
        return (
            "This paper is too long for the model. Choose a model with a larger context, or try one chapter at a time."
        )
    if any(x in low for x in ("503", "500", "502", "529", "overloaded", "unavailable")):
        return "The provider is overloaded right now. Try again in a few minutes."
    if "127.0.0.1" in low or "localhost" in low:
        return "No model answered on this computer. Start Ollama or LM Studio, then try again."
    if any(x in low for x in ("connect", "getaddrinfo", "timed out", "timeout", "name resolution")):
        return "The provider could not be reached. Check your internet connection."
    if "parsed response is none" in low:
        return "The model answered in a form the app could not read. Try again, or choose a stronger model."
    return text.strip().splitlines()[0][:300] if text.strip() else "Something went wrong."


# --- Reading Google's request format -----------------------------------------


def _parts(contents):
    """Flatten Google-style contents into ("text", str) and (mime, bytes)."""
    out = []
    for item in contents if isinstance(contents, list | tuple) else [contents]:
        if isinstance(item, str):
            out.append(("text", item))
        elif getattr(item, "inline_data", None):
            out.append((item.inline_data.mime_type, item.inline_data.data))
        elif getattr(item, "text", None) is not None:
            out.append(("text", item.text))
    return out


def _system(config):
    value = getattr(config, "system_instruction", None) if config else None
    return "\n".join(t for _, t in _parts(value)) if value else ""


def _pdf_as_images(data):
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(data)
    try:
        for i in range(min(len(document), PAGES_AS_IMAGES)):
            out = io.BytesIO()
            document[i].render(scale=1.4).to_pil().convert("RGB").save(out, "JPEG", quality=80)
            yield "image/jpeg", out.getvalue()
    finally:
        document.close()


# --- Providers ---------------------------------------------------------------


class Gemini:
    vision = True
    searches = True

    def __init__(self, key, url=None):
        from google import genai
        from google.genai import types

        # Version 3 of Google's library calls v1 by default, which has no preview models.
        options = types.HttpOptions(api_version="v1beta", timeout=1_200_000)
        self.api = genai.Client(api_key=key, http_options=options)

    def ask(self, model, contents, config):
        answer = self.api.models.generate_content(model=model, contents=contents, config=config)
        used = answer.usage_metadata
        return answer.text, {
            "input": (used and used.prompt_token_count) or 0,
            "output": ((used and used.candidates_token_count) or 0) + ((used and used.thoughts_token_count) or 0),
        }

    def models(self):
        for model in self.api.models.list():
            name = (model.name or "").removeprefix("models/")
            if name.startswith("gemini") and "generateContent" in (model.supported_actions or ["generateContent"]):
                yield name


class _Http:
    vision = True
    searches = False

    def __init__(self, key, url):
        self.url = check_url(url)
        self.session = requests.Session()
        self.session.trust_env = not is_local(self.url)  # never send local calls to a proxy
        self.session.headers.update(self.headers(key))

    def _json(self, method, path, **options):
        answer = self.session.request(method, f"{self.url}/{path}", timeout=(15, 1200), **options)
        self._raise(answer)
        return answer.json()

    @staticmethod
    def _raise(answer):
        if answer.status_code >= 400:
            try:
                error = answer.json().get("error", {})
                message = error.get("message") if isinstance(error, dict) else str(error)
            except ValueError:
                message = answer.text[:300]
            raise ProviderError(f"{answer.status_code} {message}")


class OpenAICompatible(_Http):
    """OpenAI, OpenRouter, Ollama, LM Studio and others share this format."""

    def __init__(self, key, url):
        super().__init__(key, url)
        self.vision = not is_local(self.url)

    def headers(self, key):
        return {"Authorization": f"Bearer {key}"} if key else {}

    def models(self):
        listed = self._json("GET", "models").get("data", [])
        for model in sorted(listed, key=lambda m: -(m.get("created") or 0)):
            yield model["id"]

    def ask(self, model, contents, config):
        content = []
        for kind, value in _parts(contents):
            if kind == "text":
                content.append({"type": "text", "text": value})
            elif self.vision:
                images = _pdf_as_images(value) if kind == "application/pdf" else [(kind, value)]
                for mime, data in images:
                    link = f"data:{mime};base64,{base64.b64encode(data).decode()}"
                    content.append({"type": "image_url", "image_url": {"url": link}})
        if all(c["type"] == "text" for c in content):  # the simplest form works everywhere
            content = "\n\n".join(c["text"] for c in content)
        messages = [{"role": "user", "content": content}]
        if system := _system(config):
            messages.insert(0, {"role": "system", "content": system})
        # No temperature: OpenAI's reasoning models refuse it.
        body = {"model": model, "messages": messages}
        if "openrouter.ai" in self.url:
            body["usage"] = {"include": True}
        try:
            data = self._json("POST", "chat/completions", json=body)
        except ProviderError as error:
            if (
                self.vision
                and not isinstance(content, str)
                and re.match(r"4(00|04|15|22)\b.*image", str(error), re.I | re.S)
            ):
                self.vision = False
                return self.ask(model, contents, config)
            raise
        choice = data["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ProviderError("The model's answer was cut off. Choose a model that can write longer answers.")
        used = data.get("usage") or {}
        usage = {"input": used.get("prompt_tokens") or 0, "output": used.get("completion_tokens") or 0}
        if used.get("cost") is not None:
            usage["cost"] = used["cost"]
        text = choice["message"].get("content") or ""
        return re.sub(r"(?s)^\s*<think>.*?</think>", "", text), usage  # local reasoning models


class Anthropic(_Http):
    def headers(self, key):
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}

    def models(self):
        for model in self._json("GET", "models?limit=100").get("data", []):
            yield model["id"]

    def ask(self, model, contents, config):
        content = []
        for kind, value in _parts(contents):
            if kind == "text":
                content.append({"type": "text", "text": value})
            else:
                block = "document" if kind == "application/pdf" else "image"
                source = {"type": "base64", "media_type": kind, "data": base64.b64encode(value).decode()}
                content.append({"type": block, "source": source})
        body = {
            "model": model,
            "max_tokens": 64_000,
            "stream": True,
            "messages": [{"role": "user", "content": content}],
        }
        if system := _system(config):
            body["system"] = system
        text, usage, reason = [], {"input": 0, "output": 0}, None
        with self.session.post(f"{self.url}/messages", json=body, stream=True, timeout=(15, 600)) as answer:
            self._raise(answer)
            answer.encoding = "utf-8"
            for line in answer.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data:"):
                    continue
                event = json.loads(line[5:])
                if event["type"] == "error":
                    raise ProviderError(str(event["error"].get("message")))
                if event["type"] == "message_start":
                    usage["input"] = event["message"].get("usage", {}).get("input_tokens", 0)
                elif event["type"] == "content_block_delta":
                    text.append(event["delta"].get("text", ""))
                elif event["type"] == "message_delta":
                    usage["output"] = event.get("usage", {}).get("output_tokens", 0)
                    reason = event["delta"].get("stop_reason")
        if reason in ("max_tokens", "model_context_window_exceeded"):
            raise ProviderError("The model's answer was cut off. Choose a model that can write longer answers.")
        if reason == "refusal":
            raise ProviderError("The model declined to answer this request.")
        return "".join(text), usage


def connect(provider, key, url=None):
    if provider == "gemini":
        return Gemini(key)
    kind = Anthropic if provider == "anthropic" else OpenAICompatible
    return kind(key, url or PROVIDERS[provider]["url"])


def available(provider, key, url=None):
    """Models for text that this key can see, best guesses first."""
    names = [n for n in connect(provider, key, url).models() if provider == "local" or not NOT_FOR_TEXT.search(n)]
    prefer = PROVIDERS[provider]["prefer"]
    return sorted(dict.fromkeys(names), key=lambda n: prefer.index(n) if n in prefer else len(prefer))


def first_working(provider, key, names, url=None):
    """Being listed is not enough: some models refuse keys without billing."""
    backend, problem = connect(provider, key, url), None
    prefer = [n for n in PROVIDERS[provider]["prefer"] if n in names]
    for name in prefer or names[:4]:
        try:
            backend.ask(name, "Reply with the word ready.", None)
            return name, None
        except Exception as error:
            problem = error
    return None, problem


# --- What PaperOrchestra sees ------------------------------------------------


class Client:
    """Stands in for google.genai.Client inside one job."""

    def __init__(self, backend, provider, model, folder):
        self.backend, self.provider, self.model = backend, provider, model
        self.folder = folder / "calls"
        self.folder.mkdir(exist_ok=True)
        self.usage = folder / "usage.jsonl"
        self.seen, self.lock = Counter(), threading.Lock()
        self.models = self

    def generate_content(self, model=None, contents=None, config=None):
        digest = hashlib.sha256(f"{self.provider}\0{self.model}\0{_system(config)}".encode())
        digest.update(b"search" if getattr(config, "tools", None) else b"")
        for kind, value in _parts(contents):
            digest.update(kind.encode() + b"\0" + (value.encode() if isinstance(value, str) else value))
        with self.lock:
            # The same question can be asked several times on purpose.
            self.seen[digest.hexdigest()] += 1
            path = self.folder / f"{digest.hexdigest()[:40]}-{self.seen[digest.hexdigest()]}.json"
        if saved := read_json(path):
            return SimpleNamespace(text=saved["text"])
        started = time.time()
        text, usage = self.backend.ask(self.model, contents, config)
        with self.lock, open(self.usage, "a", encoding="utf-8") as out:
            out.write(json.dumps({"model": self.model, "seconds": round(time.time() - started, 1), **usage}) + "\n")
        if text:
            write_json(path, {"text": text})
        return SimpleNamespace(text=text or None)


def spent(folder):
    """Add up what a job has used so far."""
    total = {"calls": 0, "input": 0, "output": 0, "cost": 0.0}
    try:
        lines = (folder / "usage.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        call = json.loads(line)
        total["calls"] += 1
        total["input"] += call["input"]
        total["output"] += call["output"]
        if total["cost"] is None:
            continue
        if "cost" in call:
            total["cost"] += call["cost"]
        elif price := PRICES.get(call["model"]):
            total["cost"] += (call["input"] * price[0] + call["output"] * price[1]) / 1e6
        else:
            total["cost"] = None
    return total
