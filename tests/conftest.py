import pytest


@pytest.fixture(autouse=True)
def _no_hit_probing(monkeypatch):
    """Clicks in tests must not look at the real screen or write crops into the user's
    session folder (automonkey/ai/probe.py); tests that need probing patch it themselves."""
    try:
        from automonkey.ai import probe
    except Exception:  # the AI extra (pyautogui, PIL, ...) is not installed
        return
    monkeypatch.setattr(probe, "ENABLED", False)


@pytest.fixture(autouse=True)
def _no_wayland_portal(monkeypatch):
    """Tests must not control the desktop they run on (automonkey/wayland.py asks the user for it)."""
    try:
        from automonkey import wayland
    except Exception:  # pyautogui is not installed
        return
    monkeypatch.setattr(wayland, "_portal", None)
    monkeypatch.setattr(wayland, "_decided", True)
