import pytest

from rehearsal import VERSION, window


@pytest.fixture
def home(tmp_path, monkeypatch):
    """No window and no browser: only a record of what the app tried to open."""
    monkeypatch.setenv("REHEARSAL_CONFIG", str(tmp_path / "config"))
    monkeypatch.setenv("REHEARSAL_LIBRARY", str(tmp_path / "library"))
    monkeypatch.setattr(window.sys, "argv", ["app"])
    monkeypatch.setattr(window, "QUIET", 0)
    opened = []
    monkeypatch.setattr(window.webbrowser, "open", lambda address: opened.append("browser"))
    monkeypatch.setattr(window, "_open", lambda address, on_shown, on_closed: (opened.append("window"), on_shown()))
    window.opened, window.note = opened, tmp_path / "config" / "window-failed.txt"
    return window


def test_a_working_window_leaves_no_note(home):
    assert home.run() == 0 and home.opened == ["window"] and not home.note.exists()


def test_an_error_opens_the_browser(home, monkeypatch):
    def broken(address, on_shown, on_closed):
        raise RuntimeError("no web view")

    monkeypatch.setattr(window, "_open", broken)
    assert home.run() == 0 and home.opened == ["browser"]


def test_after_a_crash_the_next_start_uses_the_browser(home):
    home.note.parent.mkdir(parents=True)
    home.note.write_text(VERSION)
    home.run()
    assert home.opened == ["browser"]
    home.note.write_text("0.0.1")  # a newer version tries its window again
    home.run()
    assert home.opened == ["browser", "window"]
