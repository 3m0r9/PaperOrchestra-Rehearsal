"""API keys live in the system's own password store, never in a plain file.

Windows uses Credential Manager and macOS uses Keychain. Linux uses its secret
service when there is one, and otherwise a file that only the user can read.
"""

import os
import sys

from . import APP_NAME
from .paths import config_dir, read_json, write_json

ENV = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "local": "LOCAL_API_KEY",
    "scholar": "SEMANTIC_SCHOLAR_API_KEY",
}


def _store():
    if os.environ.get("REHEARSAL_KEY_FILE"):
        return None
    try:
        import keyring

        # Named directly: a packaged app cannot discover backends by itself.
        if sys.platform == "win32":
            from keyring.backends import Windows

            keyring.set_keyring(Windows.WinVaultKeyring())
        elif sys.platform == "darwin":
            from keyring.backends import macOS

            keyring.set_keyring(macOS.Keyring())
        elif keyring.get_keyring().priority <= 0:
            return None
        return keyring
    except Exception:
        return None


def _file():
    return config_dir() / "keys.json"


def get(name):
    if value := os.environ.get(ENV[name]):
        return value
    if store := _store():
        try:
            return store.get_password(APP_NAME, name) or ""
        except Exception:
            return ""
    return (read_json(_file(), {}) or {}).get(name, "")


def put(name, value):
    if store := _store():
        store.set_password(APP_NAME, name, value)
        return
    if sys.platform != "linux" and not os.environ.get("REHEARSAL_KEY_FILE"):
        raise RuntimeError("The system password store is not available.")
    saved = {**(read_json(_file(), {}) or {}), name: value}
    _file().touch(mode=0o600, exist_ok=True)
    write_json(_file(), saved)
    os.chmod(_file(), 0o600)


def forget(name):
    if store := _store():
        try:
            store.delete_password(APP_NAME, name)
        except Exception:
            pass
        return
    saved = read_json(_file(), {}) or {}
    saved.pop(name, None)
    write_json(_file(), saved)
    os.chmod(_file(), 0o600)
