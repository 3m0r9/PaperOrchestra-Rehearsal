"""Start the window, run a job, or test the packaged app."""

import multiprocessing
import sys


def window():
    from . import APP_NAME, paths, server

    app, _, address = server.start()
    if "--browser" not in sys.argv:
        try:
            import webview

            webview.create_window(APP_NAME, address, width=1180, height=800, min_size=(760, 560), text_select=True)
            # Without WebView2, Windows would fall back to Internet Explorer.
            webview.start(gui="edgechromium" if sys.platform == "win32" else None, icon=str(paths.UI / "icon.png"))
            app.jobs.stop_all()
            return 0
        except Exception as error:
            # No web view on this computer, so use the browser instead.
            print(f"The app window is not available ({error}). Opening your browser.")
    import threading
    import webbrowser

    print(f"{APP_NAME} is open at {address}\nPress Ctrl+C to quit.")
    if "--no-open" not in sys.argv:
        webbrowser.open(address)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        app.jobs.stop_all()
    return 0


def main():
    if "--job" in sys.argv:
        from . import engine

        return engine.main(sys.argv[sys.argv.index("--job") + 1])
    if "--self-test" in sys.argv:
        from . import selftest

        return selftest.main(sys.argv[sys.argv.index("--self-test") + 1])
    return window()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
