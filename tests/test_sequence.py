"""save_sequence (AutoMonkey-N65): what act ran -> a CyberMonkey sequence file.

No screen is used: probing is faked, and the converter works on session log entries."""
import datetime
import json
import os
import re

import pytest

pytest.importorskip("pyautogui")

from PIL import Image

import automonkey.ai as ai
from automonkey.ai import probe, screen, script, sequence


def _noisy(w, h):
    img = Image.new("RGB", (w, h))
    img.putdata([((x * 37) % 256, (y * 53) % 256, (x * y) % 256) for y in range(h) for x in range(w)])
    return img


@pytest.fixture
def crops(tmp_path, monkeypatch):
    """Crops go to tmp_path; grab_box returns a picture with detail."""
    monkeypatch.setattr(ai, "SESSION_DIR", str(tmp_path / "sessions"))
    monkeypatch.setattr(probe, "ENABLED", True)
    monkeypatch.setattr(probe, "_screen_bounds", lambda x, y: (0, 0, 1920, 1080))
    grabs = []

    def grab_box(left, top, w, h):
        grabs.append((left, top, w, h))
        return _noisy(w, h)
    monkeypatch.setattr(probe, "grab_box", grab_box)
    return grabs


# ---------------------------------------------------------------- probe

def test_crop_takes_a_small_control_whole(crops):
    img = probe.crop(110, 205, control_rect=(100, 200, 80, 24), scale=None, name="Save")
    assert crops[-1] == (100, 200, 80, 24)
    assert img["size"] == [80, 24] and not img["plain"]
    # centre (140, 212); the point is 30 left and 7 above it (v_offset positive = up)
    assert img["offset"] == [-30, 7]
    assert os.path.isfile(img["path"]) and img["path"].endswith("_Save.png")


def test_crop_around_the_point_for_a_big_control_and_scales(crops):
    img = probe.crop(500, 400, control_rect=(0, 0, 1200, 900), scale=1.5)
    assert crops[-1] == (500 - 45, 400 - 22, 90, 45)
    assert img["offset"] == [0, 0]


def test_crop_is_kept_on_the_monitor(crops):
    img = probe.crop(5, 3)
    assert crops[-1][:2] == (0, 0)
    assert img["offset"] == [5 - 30, 15 - 3]


def test_crop_plain_area(crops, monkeypatch):
    monkeypatch.setattr(probe, "grab_box", lambda *a: Image.new("RGB", (60, 30), (240, 240, 240)))
    assert probe.crop(300, 300)["plain"] is True


def test_point_collects_window_control_crop(crops, monkeypatch):
    monkeypatch.setattr(probe, "window_at", lambda x, y: {"title": "Untitled - Notepad", "rect": [10, 20, 810, 620]})
    monkeypatch.setattr(probe, "scale_at", lambda x, y: 1.25)
    monkeypatch.setattr(probe, "control_at", lambda x, y, t: {"control_type": "Button", "title": "Save",
                                                             "auto_id": "1", "rect": [100, 200, 80, 24]})
    hit = probe.point(120, 210)
    assert hit["point"] == [120, 210] and hit["scale"] == 1.25
    assert hit["window"]["title"] == "Untitled - Notepad"
    assert hit["control"]["title"] == "Save" and hit["image"]["size"] == [80, 24]


def test_point_popup_gets_the_active_window(crops, monkeypatch):
    monkeypatch.setattr(probe, "window_at", lambda x, y: {"title": "", "rect": [0, 0, 100, 100]})
    monkeypatch.setattr(probe, "_active_title", lambda: "Editor")
    monkeypatch.setattr(probe, "scale_at", lambda x, y: None)
    monkeypatch.setattr(probe, "control_at", lambda x, y, t: None)
    monkeypatch.setattr(probe, "_same_process_as_active", lambda x, y: True)
    hit = probe.point(50, 50)
    assert hit["window"] == {"title": "Editor", "rect": [0, 0, 100, 100], "popup": True}
    # an untitled window of another app (the taskbar) keeps its empty title
    monkeypatch.setattr(probe, "_same_process_as_active", lambda x, y: False)
    assert probe.point(50, 50)["window"] == {"title": "", "rect": [0, 0, 100, 100]}


def test_point_disabled_records_only_the_point(monkeypatch):
    monkeypatch.setattr(probe, "ENABLED", False)
    assert probe.point(1, 2) == {"point": [1, 2]}


# ---------------------------------------------------------------- recording in run() and the session log

@pytest.fixture
def fake_run(monkeypatch):
    monkeypatch.setattr(script.screen, "view",
                        lambda: screen.View((1000, 1000), max_side=1000, origin=(0, 0), input_size=(1000, 1000)))
    monkeypatch.setattr(script.screen, "wait_stable", lambda *a, **k: (True, 0.0))
    monkeypatch.setattr(script.screen, "grab", lambda: Image.new("RGB", (10, 10)))
    monkeypatch.setattr(script.time, "sleep", lambda *a, **k: None)
    for name in ("click", "release_all"):
        monkeypatch.setattr(script.inject, name, lambda *a, **k: None)
    monkeypatch.setattr(script, "write", lambda *a, **k: None)
    monkeypatch.setattr(script.probe, "point", lambda x, y, name="click": {"point": [x, y], "probe": name})


def test_run_records_each_step_and_its_hit(fake_run):
    log, ok = script.run("click 10 20; type hi; wait 0.1", settle=False)
    assert ok
    recs = script.step_records
    assert [r["line"] for r in recs] == ["click 10 20", "type hi", "wait 0.1"]
    assert recs[0]["hit"] == {"point": [10, 20], "probe": "click"}
    assert "hit" not in recs[1] and recs[1]["ok"] and recs[1]["result"] == "ok"


def test_run_records_the_failed_step_and_finally(fake_run):
    log, ok = script.run("click 1 1; bogus; type never\nfinally:\ntype done", settle=False)
    assert not ok
    recs = script.step_records
    assert [r["line"] for r in recs] == ["click 1 1", "bogus", "type done"]
    assert recs[1]["ok"] is False and recs[1]["result"].startswith("FAILED")
    assert recs[2]["finally"] is True


def test_session_line_has_view_and_steps(tmp_path, monkeypatch):
    monkeypatch.setattr(ai, "SESSION_DIR", str(tmp_path))
    v = screen.View((2560, 1440), max_side=1280, origin=(1920, 0), input_size=(2560, 1440))
    ai._record("click 1 2", True, ["1. click 1 2 -> ok (0.1s)"], v, [{"n": 1, "line": "click 1 2", "ok": True}])
    (line,) = open(ai._session_file(), encoding="utf-8").read().splitlines()
    e = json.loads(line)
    assert e["view"] == {"origin": [1920, 0], "image": [1280, 720], "input": [2560, 1440]}
    assert e["steps"][0]["line"] == "click 1 2"


# ---------------------------------------------------------------- the conversion

def _entry(script_text, steps, ok=True, log=None, time="10:00:00", date="2026-12-10", view=None):
    e = {"time": time, "ok": ok, "script": script_text, "log": log or [], "steps": steps, "_date": date}
    if view:
        e["view"] = view
    return e


def _rec(n, line, hit=None, ok=True, result="ok", **kw):
    r = {"n": n, "line": line, "ok": ok, "result": result, "secs": 0.1, **kw}
    if hit:
        r["hit"] = hit
    return r


@pytest.fixture
def crop_file(tmp_path):
    def make(name="crop.png", plain=False):
        path = tmp_path / "crops" / name
        path.parent.mkdir(exist_ok=True)
        (Image.new("RGB", (60, 30), (9, 9, 9)) if plain else _noisy(60, 30)).save(path)
        return str(path)
    return make


def test_click_on_a_named_control_is_a_selector_with_the_crop(crop_file):
    hit = {"point": [130, 215], "scale": 1.25,
           "window": {"title": "Untitled - Notepad", "rect": [10, 20, 810, 620]},
           "control": {"control_type": "Button", "title": "Save", "auto_id": "1", "rect": [100, 200, 80, 24]},
           "image": {"path": crop_file(), "offset": [-10, -3], "size": [80, 24], "plain": False}}
    r = sequence.convert([_entry("click 65 107", [_rec(1, "click 65 107", hit)], log=["settled in 0.8s"])])
    (step,) = r.steps
    assert step["action"] == "click"
    assert step["selector"] == {"window": re.escape("Untitled - Notepad"),
                                "control": {"control_type": "Button", "title": "Save", "auto_id": "1"},
                                "at": [30, 15], "scale": 1.25}
    assert step["target"] == {"kind": "image", "path": "images/step1_Save.png", "scale": 1.25}
    assert step["h_offset"] == -10 and step["v_offset"] == -3
    assert step["wait"] == 0.8
    assert "review" not in step and step["agent_line"] == "click 65 107"
    assert "Button 'Save'" in step["note"]
    assert r.doc["format"] == "cybermonkey" and r.doc["version"] == 1
    assert r.doc["source"]["tool"] == "automonkey-mcp"
    assert r.images[0][1] == "images/step1_Save.png"


def test_control_in_an_untitled_window_is_not_put_in_the_last_window(crop_file):
    hit = {"point": [27, 1176], "window": {"title": "", "rect": [0, 1152, 1920, 1200]},
           "control": {"control_type": "Button", "title": "Start", "auto_id": "StartButton",
                       "rect": [0, 1152, 55, 48]},
           "image": {"path": crop_file("start.png"), "offset": [0, 0], "plain": False}}
    steps = [_rec(1, "launch notepad", {"window": {"title": "Untitled - Notepad"}}), _rec(2, "click 1 1", hit)]
    s = sequence.convert([_entry("…", steps)]).steps[1]
    assert s["selector"]["window"] == sequence.NO_WINDOW and s["review"] is True
    assert s["target"]["kind"] == "image"


def test_click_without_control_on_plain_area_is_window_relative_coords(crop_file):
    hit = {"point": [300, 400], "window": {"title": "Paint", "rect": [100, 50, 900, 700]},
           "image": {"path": crop_file(plain=True), "offset": [0, 0], "plain": True}}
    (step,) = sequence.convert([_entry("rclick 1 1", [_rec(1, "rclick 1 1", hit)])]).steps
    assert step["action"] == "rightclick"
    assert step["target"] == {"kind": "coords", "x": 200, "y": 350, "window": "Paint"}
    assert step["review"] is True and "plain area" in step["note"]


def test_click_without_control_but_with_a_picture_is_an_image_to_review(crop_file):
    hit = {"point": [300, 400], "window": {"title": "Game", "rect": [0, 0, 800, 600]},
           "image": {"path": crop_file(), "offset": [0, 0], "plain": False}}
    (step,) = sequence.convert([_entry("dclick 1 1", [_rec(1, "dclick 1 1", hit)])]).steps
    assert step["action"] == "doubleclick" and step["target"]["kind"] == "image"
    assert "selector" not in step and step["review"] is True


def test_old_log_line_without_steps_uses_the_view():
    e = {"time": "09:00:00", "ok": True, "script": "click 640 360", "_date": "2026-12-10",
         "log": ["1. click 640 360 -> ok (0.1s)"],
         "view": {"origin": [1920, 0], "image": [1280, 720], "input": [2560, 1440]}}
    (step,) = sequence.convert([e]).steps
    assert step["target"] == {"kind": "coords", "x": 1920 + 1280, "y": 720}
    assert step["review"] is True


def test_keyboard_waits_url_launch_and_windows():
    steps = [
        _rec(1, "launch notepad", {"window": {"title": "Untitled - Notepad"}}),
        _rec(2, "type Hello ${NAME}"),
        _rec(3, "keydown shift"),
        _rec(4, "key left left"),
        _rec(5, "keyup shift"),
        _rec(6, "hotkey ctrl+s"),
        _rec(7, "wait 1.5"),
        _rec(8, "stable", result="stable after 0.2s"),
        _rec(9, "url example.com"),
        _rec(10, "focus 1234", {"window": {"title": "Save As"}}),
        _rec(11, "drag 1 2 3 4"),
        _rec(12, "expect_text Saved"),
    ]
    r = sequence.convert([_entry("…", steps)])
    acts = [(s["action"], (s["target"] or {}).get("text")) for s in r.steps]
    assert acts == [("open_app", "notepad"), ("write", "Hello ${NAME}"), ("keys", "shift+left"),
                    ("keys", "shift+left"), ("keys", "ctrl+s"), ("keys", "ctrl+l"), ("write", "example.com"),
                    ("keys", "enter"), ("focus", re.escape("Save As"))]
    assert r.steps[0]["wait"] == sequence.LAUNCH_WAIT
    assert r.steps[4]["wait"] == 1.5 + sequence.SETTLE_MIN
    assert r.doc["version"] == 3 and r.doc["variables"] == [{"name": "NAME", "value": "", "param": True}]
    assert any("drag" in s for s in r.skipped) and any("expect_text" in s for s in r.skipped)


def test_click_control_uses_the_found_control_and_window(crop_file):
    hit = {"control": {"control_type": "MenuItem", "title": "File", "auto_id": "", "rect": [5, 30, 40, 20]},
           "window": {"title": "Untitled - Notepad", "rect": [0, 0, 800, 600]}, "point": [25, 40],
           "image": {"path": crop_file("file.png"), "offset": [0, 0], "plain": False}}
    (step,) = sequence.convert([_entry("click_control File", [_rec(1, "click_control File", hit)])]).steps
    assert step["selector"] == {"window": re.escape("Untitled - Notepad"),
                                "control": {"control_type": "MenuItem", "title": "File"}}
    assert step["target"]["path"] == "images/step1_File.png" and "review" not in step


def test_click_control_without_recorded_hit_uses_the_last_window():
    steps = [_rec(1, "focus Calculator", {"window": {"title": "Calculator"}}),
             _rec(2, "click_control Button:Seven")]
    s = sequence.convert([_entry("…", steps)]).steps[1]
    assert s["selector"] == {"window": "Calculator", "control": {"title": "Seven", "control_type": "Button"}}
    assert s["target"] is None and "review" not in s


def test_text_steps_and_checks():
    steps = [_rec(1, "click_text screen: Accept all", {"point": [5, 5]}),
             _rec(2, "wait_text Done"),
             _rec(3, "expect_control Edit:Name in Form", {"control": {"control_type": "Edit", "title": "Name"},
                                                         "window": {"title": "Form (1)"}}),
             _rec(4, "expect_window Form", {"window": {"title": "Form (1)"}})]
    r = sequence.convert([_entry("…", steps)])
    a, b, c, d = r.steps
    assert (a["action"], a["target"], a.get("review")) == ("click_text", {"kind": "text", "text": "Accept all"},
                                                           None)
    assert b["action"] == "wait_text" and b["review"] is True
    assert c["target"] == {"kind": "control", "kwargs": {"window": re.escape("Form (1)"),
                                                         "control": {"control_type": "Edit", "title": "Name"}}}
    assert d["target"] == {"kind": "control", "kwargs": {"window": re.escape("Form (1)")}}


def test_failed_calls_and_failed_steps():
    good = _entry("type a", [_rec(1, "type a")], time="10:00:00")
    bad = _entry("type b; bogus", [_rec(1, "type b"), _rec(2, "bogus", ok=False, result="FAILED: unknown")],
                 ok=False, time="10:01:00")
    r = sequence.convert([good, bad])
    assert [s["target"]["text"] for s in r.steps] == ["a"]
    assert any("failed act call" in s for s in r.skipped)
    r = sequence.convert([good, bad], include_failed=True)
    assert [s["target"]["text"] for s in r.steps] == ["a", "b"]
    assert any("the step failed" in s for s in r.skipped)


def test_scroll_at_a_point_needs_review():
    (s,) = sequence.convert([_entry("scroll -3 10 10", [_rec(1, "scroll -3 10 10", {"point": [10, 10]})])]).steps
    assert s["action"] == "scrolldown" and s["target"] == {"kind": "number", "value": 3} and s["review"]


# ---------------------------------------------------------------- reading the log, writing the file

def _write_log(folder, date, entries):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"{date}.jsonl"), "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")


def test_read_entries_since_and_last_n(tmp_path):
    d = str(tmp_path)
    _write_log(d, "2026-12-09", [{"time": "23:00:00", "ok": True, "script": "type a"}])
    _write_log(d, "2026-12-10", [{"time": t, "ok": True, "script": f"type {t}"}
                                 for t in ("08:00:00", "14:05:00", "15:00:00")])
    today = datetime.date(2026, 12, 10)
    get = lambda **k: [e["script"] for e in sequence.read_entries(session_dir=d, today=today, **k)]
    assert get() == ["type 08:00:00", "type 14:05:00", "type 15:00:00"]
    assert get(since="14:05") == ["type 14:05:00", "type 15:00:00"]
    assert get(since="2026-12-09T22:00") == ["type a", "type 08:00:00", "type 14:05:00", "type 15:00:00"]
    assert get(last_n=1) == ["type 15:00:00"]
    with pytest.raises(ValueError):
        get(since="yesterday")


def test_save_writes_the_file_and_images(tmp_path, crop_file):
    hit = {"point": [130, 215], "window": {"title": "App", "rect": [0, 0, 500, 500]},
           "control": {"control_type": "Button", "title": "OK", "rect": [100, 200, 80, 24]},
           "image": {"path": crop_file("ok.png"), "offset": [0, 0], "plain": False}}
    today = datetime.date.today().isoformat()
    _write_log(str(tmp_path / "s"), today, [{"time": "10:00:00", "ok": True, "script": "click 1 1",
                                             "log": [], "steps": [_rec(1, "click 1 1", hit)]}])
    out = tmp_path / "flows" / "flow.json"
    report = sequence.save(str(out), session_dir=str(tmp_path / "s"))
    assert "1 steps" in report and "images" in report
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["steps"][0]["target"]["path"] == "images/step1_OK.png"
    assert (tmp_path / "flows" / "images" / "step1_OK.png").is_file()
    with pytest.raises(FileExistsError):
        sequence.save(str(out), session_dir=str(tmp_path / "s"))
    # another sequence in the same folder whose image has the same name: never replaced
    other = tmp_path / "flows" / "images" / "step1_OK.png"
    Image.new("RGB", (5, 5), (1, 2, 3)).save(other)
    sequence.save(str(tmp_path / "flows" / "flow2.json"), session_dir=str(tmp_path / "s"))
    doc2 = json.loads((tmp_path / "flows" / "flow2.json").read_text(encoding="utf-8"))
    assert doc2["steps"][0]["target"]["path"] == "images/step1_OK_2.png"
    assert Image.open(other).size == (5, 5)


def test_save_with_nothing_recorded(tmp_path):
    with pytest.raises(ValueError):
        sequence.save(str(tmp_path / "x.json"), session_dir=str(tmp_path / "none"))
