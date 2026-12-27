"""Opens the app in its own window, or in the browser when that is not possible."""

import faulthandler
import os
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
from pathlib import Path

from . import APP_NAME, VERSION, paths, server

QUIET = 600  # seconds without a sign of life from the browser before the app quits
PAGE = {"/", "/app.js", "/app.css", "/icons.svg", "/fonts/google-sans-latin-wght-normal.woff2", "/api/state"}


def _open(address, on_shown=None):
    import webview

    window = webview.create_window(APP_NAME, address, width=1180, height=800, min_size=(760, 560), text_select=True)
    if on_shown:
        window.events.shown += on_shown
    webview.start(
        # Without WebView2, Windows would fall back to Internet Explorer.
        gui="edgechromium" if sys.platform == "win32" else None,
        # Windows and Mac use the app's own icon. Windows cannot load a PNG here: it ended the app.
        icon=str(paths.UI / "icon.png") if sys.platform == "linux" else None,
    )


def _keep_log():
    """A packaged app has no console, so errors would vanish."""
    if sys.stderr is None:
        sys.stdout = sys.stderr = open(paths.config_dir() / "app.log", "w", encoding="utf-8", buffering=1)
        faulthandler.enable(sys.stderr)


def run():
    _keep_log()
    app, _, address = server.start()
    # A fault inside the system's web view ends the whole app at once, and nothing
    # here can catch it. The note it leaves behind sends the next start to the browser.
    note = paths.config_dir() / "window-failed.txt"
    failed = note.is_file() and note.read_text() == VERSION
    if "--browser" not in sys.argv and not failed:
        note.write_text(VERSION)
        try:
            _open(address, on_shown=lambda: note.unlink(missing_ok=True))
            app.jobs.stop_all()
            return 0
        except Exception:
            traceback.print_exc()
            print("The app window is not available. Opening your browser.")
    return _browser(app, address)


def _browser(app, address):
    print(f"{APP_NAME} is open at {address}\nPress Ctrl+C to quit.")
    if "--no-open" not in sys.argv:
        webbrowser.open(address)
    try:
        # The page reports in once a minute. When it is gone, so is the reason to run.
        while app.jobs.running or time.time() - app.last_seen < QUIET:
            time.sleep(1)
    except KeyboardInterrupt:
        app.jobs.stop_all()
    return 0


def test(report):
    """Open the real window, wait until the page is drawn, and close it. For the builds."""
    report = Path(report)
    report.write_text("The app ended before its window opened.\n")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        os.environ.update(REHEARSAL_CONFIG=folder, REHEARSAL_LIBRARY=folder, REHEARSAL_KEY_FILE="1")
        _keep_log()
        app, _, address = server.start()
        shown = threading.Event()

        def watch():
            end = time.time() + 90
            while time.time() < end and not (shown.is_set() and PAGE <= app.seen):
                time.sleep(0.2)
            missing = sorted(PAGE - app.seen)
            if missing or not shown.is_set():
                report.write_text(f"FAILED\nWindow shown: {shown.is_set()}\nNever loaded: {missing}\n")
                os._exit(1)
            import webview

            webview.windows[0].destroy()

        threading.Thread(target=watch, daemon=True).start()
        try:
            _open(address, on_shown=shown.set)
        except Exception:
            report.write_text("FAILED\n" + traceback.format_exc())
            return 1
    report.write_text("ok      the window opened, drew the page and closed\n")
    return 0
