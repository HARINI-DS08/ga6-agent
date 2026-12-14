"""Run on your Mac. Opens a separate Chrome window, you sign in, it saves the session."""
import json, subprocess, tempfile
from playwright.sync_api import sync_playwright

URL = "https://exam.sanand.workers.dev/tds-2026-09-ga6"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

profile = tempfile.mkdtemp()
chrome = subprocess.Popen([CHROME, "--remote-debugging-port=9222", f"--user-data-dir={profile}",
                           "--no-first-run", URL])
input("Sign in to GA6, make sure your saved answers are showing, then press Enter here... ")
with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    state = browser.contexts[0].storage_state(indexed_db=True)
chrome.terminate()

# Never upload your Google account cookies
private = ("google", "youtube", "gstatic")
state["cookies"] = [c for c in state["cookies"] if not any(x in c["domain"] for x in private)]
state["origins"] = [o for o in state["origins"] if not any(x in o["origin"] for x in private)]
text = json.dumps(state, separators=(",", ":"))
open("state.json", "w").write(text)
print(f"Saved state.json ({len(text.encode())} bytes; GitHub's secret limit is 48000).")
print("Copy it with:  pbcopy < state.json")
