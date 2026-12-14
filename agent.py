"""Waits for the GA6 chart question to open, solves it, publishes, checks and saves."""
import base64, json, os, re, sys, time, urllib.error, urllib.request
from playwright.sync_api import sync_playwright

URL = os.getenv("EXAM_URL", "https://exam.sanand.workers.dev/tds-2026-09-ga6")
TITLE = "The chart without a CSV"
CLOSED = "No chart currently available"
REPO = os.environ["GITHUB_REPOSITORY"]            # e.g. HARINI-DS08/ga6-agent
BRANCH = os.getenv("GITHUB_REF_NAME", "main")
GH_API = os.getenv("GH_API", "https://api.github.com")
LLM_URL = os.getenv("LLM_URL") or "https://aipipe.org/openrouter/v1/chat/completions"
MODEL = os.getenv("MODEL") or "openai/gpt-4.1"
EMAIL = os.environ["EXAM_EMAIL"].strip()
STATE = json.loads(os.environ["EXAM_STATE"])
RUN_SECONDS = float(os.getenv("RUN_SECONDS", 5.4 * 3600))
POLL = float(os.getenv("POLL", 10))


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def http(method, url, token, body=None):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json", "User-Agent": "ga6"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read() or "{}")


def publish(path, content):
    api, token = f"{GH_API}/repos/{REPO}/contents/{path}", os.environ["GITHUB_TOKEN"]
    body = {"message": f"add {path}", "branch": BRANCH, "content": base64.b64encode(content.encode()).decode()}
    try:
        body["sha"] = http("GET", f"{api}?ref={BRANCH}", token)["sha"]
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    http("PUT", api, token, body)


def rebuild_pages():
    try:
        http("POST", f"{GH_API}/repos/{REPO}/pages/builds", os.environ["GITHUB_TOKEN"], {})
    except Exception as e:
        log("Pages rebuild not requested:", e)


def ask_llm(messages):
    r = http("POST", LLM_URL, os.environ["AIPIPE_TOKEN"],
             {"model": MODEL, "messages": messages, "temperature": 0, "response_format": {"type": "json_object"}})
    text = r["choices"][0]["message"]["content"]
    return json.loads(text[text.index("{"): text.rindex("}") + 1])


def get_card(page):
    card = page.locator("div").filter(has_text=TITLE).filter(
        has=page.get_by_role("button", name="Check", exact=True, include_hidden=True)).last
    card.wait_for(state="attached", timeout=60000)
    if not card.get_by_role("button", name="Check", exact=True).is_visible():
        card.get_by_text(TITLE).first.click()          # expand a collapsed card
    return card


def open_exam(page):
    page.goto(URL, wait_until="domcontentloaded")
    try:
        card = get_card(page)
    except Exception:
        log("PAGE SHOWS:", re.sub(r"\S+@\S+", "[email]", page.inner_text("body"))[:1500])
        raise
    page.wait_for_timeout(3000)
    if EMAIL.lower() not in page.content().lower():
        raise SystemExit("NOT LOGGED IN: run login.py again and update the EXAM_STATE secret.")
    return card


def filled_fields(page):
    return page.evaluate("""() => [...document.querySelectorAll('textarea, input:not([type=checkbox]):not([type=radio]):not([type=file]):not([type=hidden])')]
        .filter(e => e.value.trim()).length""")


def best_score(card):
    m = re.search(r"Best score:\s*([\d.]+)", card.inner_text())
    return float(m.group(1)) if m else 0.0


PROMPT = f"""You are solving a timed assignment question shown in the screenshot, text and HTML below.
Follow its instructions exactly. Read the chart carefully, value by value.
You can publish files to the public GitHub repo {REPO} (branch {BRANCH}).
In your reply these placeholders are replaced for you:
 {{RAW}} = raw file base URL, {{PAGES}} = GitHub Pages base URL, {{BLOB}} = github.com file view base URL.
Each points at the folder holding your files. Reply with JSON only:
{{"files": {{"name.ext": "full file content"}}, "answer": "exact text to type in the answer box"}}"""


def solve(page, card, start_score):
    owner, name = REPO.split("/")
    folder = f"answers/{int(time.time())}"
    bases = {"{RAW}": f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/{folder}",
             "{PAGES}": f"https://{owner.lower()}.github.io/{name}/{folder}",
             "{BLOB}": f"https://github.com/{REPO}/blob/{BRANCH}/{folder}"}
    shot = base64.b64encode(card.screenshot()).decode()
    messages = [{"role": "system", "content": PROMPT}, {"role": "user", "content": [
        {"type": "text", "text": f"TEXT:\n{card.inner_text()}\n\nHTML:\n{card.inner_html()[:40000]}"},
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{shot}"}}]}]

    for attempt in range(1, 5):
        log("attempt", attempt)
        try:
            reply = ask_llm(messages)
            answer = reply["answer"]
            for key, value in bases.items():
                answer = answer.replace(key, value)
            for filename, content in reply.get("files", {}).items():
                if ".." in filename or filename.startswith("/"):
                    raise ValueError("bad file name")
                for key, value in bases.items():
                    content = content.replace(key, value)
                publish(f"{folder}/{filename}", content)
            if reply.get("files"):
                rebuild_pages()
                page.wait_for_timeout(int(os.getenv("PUBLISH_WAIT_MS", 45000 if "github.io" in answer else 5000)))
            box = card.locator("textarea, input[type=text], input[type=url], input:not([type])").first
            box.fill(answer, timeout=15000)
            card.get_by_role("button", name="Check", exact=True).click()
            page.wait_for_timeout(int(os.getenv("CHECK_WAIT_MS", 15000)))
            score = best_score(card)
            valid = "is-valid" in (box.get_attribute("class") or "")
            feedback = card.inner_text()
        except Exception as e:
            log("attempt failed:", e)
            continue
        log("answer:", answer, "| best score:", score)
        if valid or score > start_score:
            return answer
        messages += [{"role": "assistant", "content": json.dumps(reply)},
                     {"role": "user", "content": f"Check did not pass. The card now says:\n{feedback}\nFix it."}]
    return None


def save(page, min_filled):
    now = filled_fields(page)
    if now < min_filled:
        raise SystemExit(f"NOT SAVING: only {now} answer boxes are filled, expected {min_filled}. "
                         "Saving could erase your other answers. Open GA6 and save by hand.")
    header = lambda: (re.search(r"Saved:[^\n]*?(?=Checked|\n|$)", page.inner_text("body")) or [""])[0].strip()
    before = header()
    page.get_by_role("button", name="Save", exact=True).last.click()
    for _ in range(60):
        page.wait_for_timeout(2000)
        if header() != before:
            log("SAVED ->", header())
            return True
    log("Save was clicked but 'Saved:' did not change")
    return False


def main():
    if os.path.exists("answers/DONE"):
        return log("Already saved. Nothing to do.")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context(storage_state=STATE, viewport={"width": 1300, "height": 1000},
                                   device_scale_factor=2).new_page()
        page.on("dialog", lambda d: d.accept())
        card = open_exam(page)
        min_filled = filled_fields(page)
        log("Logged in. Filled answer boxes:", min_filled)

        if os.getenv("TEST") == "true":
            log("LLM test:", ask_llm([{"role": "user", "content": 'Reply with JSON {"ok": true}'}]))
            publish("test.txt", f"ok {time.time()}")
            return log("TEST PASSED: login, AI and publishing all work.")

        end, reloaded = time.time() + RUN_SECONDS, time.time()
        while time.time() < end:
            try:
                text = card.inner_text()
                if CLOSED in text:
                    if time.time() - reloaded > 600:
                        card, reloaded = open_exam(page), time.time()
                elif "Best score" in text or "Check" in text:
                    log("CHART IS OPEN")
                    page.wait_for_timeout(3000)
                    start = best_score(card)
                    if solve(page, card, start) and save(page, min_filled):
                        publish("answers/DONE", "saved\n")
                        page.reload()
                        page.wait_for_timeout(8000)
                        log("After reload:", re.findall(r"Best score:\s*[\d.]+", page.inner_text("body")))
                        return
                    card, reloaded = open_exam(page), time.time()
            except SystemExit:
                raise
            except Exception as e:
                log("error, reloading:", e)
                page.wait_for_timeout(5000)
                try:
                    card, reloaded = open_exam(page), time.time()
                except SystemExit:
                    raise
                except Exception as e2:
                    log("reload failed:", e2)
            page.wait_for_timeout(int(POLL * 1000))
        log("Shift over, chart did not open (or was not saved).")


if __name__ == "__main__":
    sys.exit(main())
