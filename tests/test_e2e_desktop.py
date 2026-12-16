"""End to end on a real screen: real screenshots, real OCR, real mouse and keyboard.

Only the model is scripted. Needs a display (your desktop, or Xvfb on Linux) and
Chromium/Chrome. Run with:  DESKVOICE_E2E=1 pytest -m e2e -s
Set DESKVOICE_CHROME to the browser binary if it isn't found automatically.
"""

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e
SHOT_DIR = Path(os.environ.get("DESKVOICE_E2E_SHOTS", "."))

PAGE = """<!doctype html><html><head><title>DeskVoice test</title><style>
body{font:28px sans-serif;margin:60px;background:#fff}
input{font:28px sans-serif;padding:10px;width:420px}
button{font:28px sans-serif;padding:10px 24px;margin-left:16px}
#out{margin-top:40px;font-size:36px}
</style></head><body>
<h1>Greeting test</h1>
<input id="name" placeholder="Type your name">
<button onclick="document.getElementById('out').textContent='Hello, '+
  document.getElementById('name').value+'! len='+document.getElementById('name').value.length">Say hello</button>
<div id="out">Waiting</div>
</body></html>"""


def _chrome():
    for c in [os.environ.get("DESKVOICE_CHROME"), shutil.which("chromium"), shutil.which("chromium-browser"),
              shutil.which("google-chrome")]:
        if c and Path(c).exists():
            return c
    return None


@pytest.fixture
def browser_page(tmp_path):
    if not os.environ.get("DESKVOICE_E2E"):
        pytest.skip("set DESKVOICE_E2E=1 to run desktop tests (they take over the mouse)")
    chrome = _chrome()
    if not chrome:
        pytest.skip("no Chromium/Chrome found")
    page = tmp_path / "page.html"
    page.write_text(PAGE)
    err = open(tmp_path / "chrome.log", "w")
    proc = subprocess.Popen(
        [chrome, "--no-sandbox", "--no-first-run", "--disable-gpu", "--start-maximized",
         "--window-position=0,0", "--window-size=1280,800",
         f"--user-data-dir={tmp_path / 'profile'}", f"--app=file://{page}"],
        stdout=err, stderr=err)

    # Wait until the page is really on screen (slow CI machines need much longer than a
    # fast laptop), instead of sleeping a fixed time.
    from deskvoice.desktop import RealDesktop
    from deskvoice.screen import RapidOcr, observe
    desktop, ocr = RealDesktop(), RapidOcr()
    deadline = time.time() + 40
    while True:
        shot = desktop.screenshot()
        if observe(shot, ocr).find_text("Greeting test"):
            break
        if proc.poll() is not None or time.time() > deadline:
            shot.save(SHOT_DIR / "e2e-startup.png")
            err.flush()
            pytest.fail("browser page never appeared on screen; chrome log:\n"
                        + (tmp_path / "chrome.log").read_text()[-3000:])
        time.sleep(1)
    yield
    proc.terminate()
    proc.wait(timeout=10)
    err.close()


def test_agent_fills_a_form_in_a_real_browser(browser_page):
    from deskvoice.agent import Agent, Settings
    from deskvoice.desktop import RealDesktop
    from deskvoice.screen import RapidOcr, observe
    from fakes import ScriptedLLM

    desktop = RealDesktop()
    ocr = RapidOcr()
    before = observe(desktop.screenshot(), ocr)
    print("\nOCR saw:", [e.text for e in before.elements])
    assert before.find_text("Say hello"), "OCR should read the button"

    executor = ScriptedLLM("executor", [
        {"thought": "click the name box and type", "action": "type",
         "target": "Type your name", "text": "Asha"},
        {"thought": "press the button", "action": "click", "target": "Say hello"},
        {"action": "done", "message": "Said hello"},
    ])
    log = []
    agent = Agent(ScriptedLLM("planner", ["1. type name 2. click button"]), executor, None,
                  desktop, ocr, Settings(step_delay=0.5), say=log.append, log=log.append)
    result = agent.run("Type Asha in the name box and press Say hello")
    print("\n".join(map(str, log)))
    assert result.ok

    time.sleep(0.5)
    after = observe(desktop.screenshot(), ocr)
    texts = [e.text for e in after.elements]
    print("OCR after:", texts)
    desktop.screenshot().save(SHOT_DIR / "e2e-form.png")
    assert any("Hello, Asha" in t for t in texts)


def test_agent_types_hindi_through_the_clipboard(browser_page):
    """Non-English text can't be typed key by key; it is pasted. OCR can't read
    Devanagari, so the page shows the length of what arrived (नमस्ते = 6)."""
    from deskvoice.agent import Agent, Settings
    from deskvoice.desktop import RealDesktop
    from deskvoice.screen import RapidOcr, observe
    from fakes import ScriptedLLM

    desktop = RealDesktop()
    ocr = RapidOcr()
    executor = ScriptedLLM("executor", [
        {"action": "type", "target": "Type your name", "text": "नमस्ते"},
        {"action": "click", "target": "Say hello"},
        {"action": "done", "message": "हो गया"},
    ])
    said = []
    agent = Agent(ScriptedLLM("planner", ["1."]), executor, None, desktop, ocr,
                  Settings(step_delay=0.5), say=said.append, log=lambda *_: None)
    assert agent.run("नाम लिखो", language="hi").ok
    time.sleep(0.5)
    shot = desktop.screenshot()
    shot.save(SHOT_DIR / "e2e-hindi.png")
    texts = [e.text for e in observe(shot, ocr).elements]
    print("OCR after:", texts)
    assert any("len=6" in t.replace(" ", "") for t in texts)
    assert said == ["हो गया"]
