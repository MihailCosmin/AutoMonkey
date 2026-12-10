"""OCR chain actions (click_text, wait_text, find_text, ...) with a fake OCR: no real
screen, mouse or tesseract is used."""
import pytest
from PIL import Image

pytest.importorskip("pyautogui")

from automonkey import text_funcs
from automonkey.ai import ocr, screen
from automonkey.exceptions import AutoMonkeyTextNotFound
import automonkey.automonkey as am


@pytest.fixture
def fake(monkeypatch):
    state = dict(hits=[], clicks=[], calls=[])

    def fake_find(query, lang="eng", region=None, min_conf=30):
        state["calls"].append(dict(query=query, lang=lang, region=region, min_conf=min_conf))
        return list(state["hits"])

    monkeypatch.setattr(ocr, "find_text", fake_find)
    # image pixels = input pixels / 2 (a 2000x1000 screen shown as 1000x500), origin 100,50
    monkeypatch.setattr(screen, "view", lambda: screen.View((2000, 1000), max_side=1000, origin=(100, 50),
                                                            input_size=(2000, 1000)))
    for name in ("leftClick", "doubleClick", "rightClick"):
        monkeypatch.setattr(text_funcs_pyautogui(), name, lambda x, y, n=name: state["clicks"].append((n, x, y)))
    monkeypatch.setattr(text_funcs.time, "sleep", lambda *a: None)
    state["hit"] = dict(text="Save", x=10, y=20, w=40, h=10, cx=30, cy=25, exact=True)
    return state


def text_funcs_pyautogui():
    import pyautogui
    return pyautogui


def test_click_text_converts_to_input_pixels(fake):
    fake["hits"] = [fake["hit"]]
    hit = text_funcs.click_text("Save")
    # image (30,25) -> input 100 + 30*2, 50 + 25*2
    assert fake["clicks"] == [("leftClick", 160, 100)]
    assert hit["cx"] == 160 and hit["w"] == 80


def test_region_is_given_in_input_pixels_and_passed_as_image_pixels(fake):
    fake["hits"] = [fake["hit"]]
    text_funcs.find_text("Save", region=(100, 50, 400, 200))
    assert fake["calls"][-1]["region"] == (0, 0, 200, 100)


def test_confidence_maps_to_tesseract_scale(fake):
    text_funcs.find_text("x", confidence=0.8)
    assert fake["calls"][-1]["min_conf"] == pytest.approx(80)
    text_funcs.find_text("x")
    assert fake["calls"][-1]["min_conf"] == 30


def test_offsets(fake):
    hit = dict(cx=100, cy=100, w=40, h=10)
    assert text_funcs.target_point(hit, offset="right") == (140, 100)
    assert text_funcs.target_point(hit, offset="above", v_offset=2) == (100, 88)
    assert text_funcs.target_point(hit, h_offset=-5) == (95, 100)
    with pytest.raises(ValueError):
        text_funcs.target_point(hit, offset="sideways")


def test_not_found_raises_after_timeout(fake):
    with pytest.raises(AutoMonkeyTextNotFound):
        text_funcs.wait_text("Nope", timeout=0)
    assert fake["clicks"] == []


def test_waitwhile_text(fake, monkeypatch):
    fake["hits"] = [fake["hit"]]
    seq = iter([[fake["hit"]], []])
    monkeypatch.setattr(text_funcs, "_once", lambda *a: next(seq))
    text_funcs.waitwhile_text("Save", timeout=5)
    monkeypatch.setattr(text_funcs, "_once", lambda *a: [fake["hit"]])
    with pytest.raises(AutoMonkeyTextNotFound):
        text_funcs.waitwhile_text("Save", timeout=0)


def test_chain_actions(fake):
    fake["hits"] = [fake["hit"]]
    res = am.chain({"doubleclick_text": "Save", "h_offset": 4, "timeout": 1},
                   {"rightclick_text": "Save"}, {"find_text": "Save"}, {"wait_text": "Save"})
    assert fake["clicks"] == [("doubleClick", 164, 100), ("rightClick", 160, 100)]
    assert res[2][0]["text"] == "Save" and res[3]["text"] == "Save"


def test_chain_options_reach_ocr(fake):
    fake["hits"] = [fake["hit"]]
    am.chain({"click_text": "Save", "region": (100, 50, 200, 100), "lang": "deu", "confidence": 0.5})
    c = fake["calls"][-1]
    assert (c["lang"], c["region"], c["min_conf"]) == ("deu", (0, 0, 100, 50), 50)


def test_chain_skip_and_missing(fake):
    assert am.chain({"click_text": "Nope", "skip": True, "timeout": 0}) == [None]
    with pytest.raises(AutoMonkeyTextNotFound):
        am.chain({"wait_text": "Nope", "timeout": 0})
    with pytest.raises(AutoMonkeyTextNotFound):
        am.chain({"find_text": "Nope"})


def test_tesseract_missing_message(monkeypatch):
    monkeypatch.setattr(ocr, "tesseract_cmd", lambda: None)
    monkeypatch.delenv("TESSERACT_CMD", raising=False)
    with pytest.raises(RuntimeError, match="OCR needs tesseract"):
        text_funcs.find_text("x")


def test_find_text_tries_the_other_polarity_when_nothing_matches(monkeypatch):
    """A light window on a dark desktop: the average brightness says "invert", the window's dark text needs it not."""
    tried = []

    def words(img, lang, min_conf=30, invert=None):
        tried.append(invert)
        if invert:
            return []
        return [dict(text="Save", x=4, y=6, w=20, h=8, line=(1, 1, 1))]

    monkeypatch.setattr(ocr, "_words", words)
    monkeypatch.setattr(ocr, "_require", lambda: None)
    monkeypatch.setattr(ocr, "grab", lambda: Image.new("RGB", (100, 50), (10, 10, 10)))  # a dark screen: auto = invert
    monkeypatch.setattr(screen, "view", lambda: screen.View((100, 50), max_side=100, origin=(0, 0), input_size=(100, 50)))
    monkeypatch.setattr(ocr, "view", screen.view)
    hits = ocr.find_text("Save")
    assert tried == [True, False] and hits[0]["x"] == 4
    tried.clear()
    monkeypatch.setattr(ocr, "grab", lambda: Image.new("RGB", (100, 50), (240, 240, 240)))
    ocr.find_text("Save")
    assert tried == [False]  # found at once: no second pass
