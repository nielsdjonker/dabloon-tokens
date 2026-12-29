#!/usr/bin/env python3
"""End-to-end smoke test for Dabloon Tokens in headless Firefox.

Needs Firefox and geckodriver. Set GECKODRIVER=/path/to/geckodriver if it is not
on your PATH, then run:

    python3 tests/smoke_test.py
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDON_ID = "dabloon-tokens@dabloon.local"


FIXTURE_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Token pricing</title>
  <style>
    .tokens-note::after { content: "tokens"; }
  </style>
</head>
<body>
  <div class="tokens-note"></div>
  <h1 id="headline">Tokens, token, TOKEN, Token's, tokens' and TOKENS.</h1>
  <p id="sentence">The token budget counts all tokens. A tokenizer keeps max_tokens and tokenization intact.</p>
  <p id="mixed">tOkEn and token-based and (token).</p>
  <p id="unicode">tokené and token数 but token!</p>
  <div id="editable" contenteditable="true">token stays in editable</div>
  <textarea id="textarea">tokens stay in textarea</textarea>
  <input id="input" value="tokens stay in input">
  <div id="ignored" data-dabloon-ignore>token stays ignored</div>
  <div id="stream"></div>
  <div id="replaceable">token will be overwritten by the page</div>
  <script>window.__fixtureScript = "tokens stay in script";</script>
</body>
</html>
"""

UNIT_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Dabloon site matcher tests</title></head>
<body>
  <pre id="out">pending</pre>
  <script src="/sites.js"></script>
  <script>
    const S = window.DabloonSites;
    window.__siteResults = {
      chatgpt: S.isAiSite("chatgpt.com"),
      openaiSub: S.isAiSite("chat.openai.com"),
      claudeSub: S.isAiSite("chat.claude.ai"),
      geminiSub: S.isAiSite("gemini.google.com"),
      copilot: S.isAiSite("copilot.microsoft.com"),
      localhost: S.isAiSite("localhost"),
      loopback: S.isAiSite("127.0.0.1"),
      ipv6Loopback: S.isAiSite("[::1]"),
      uppercaseTrailingDot: S.isAiSite("CHATGPT.COM."),
      notAiSuffixTrick: S.isAiSite("notchatgpt.com"),
      notAiSubdomainSuffixTrick: S.isAiSite("chatgpt.com.evil.test"),
      unrelated: S.isAiSite("example.com"),
      empty: S.isAiSite(""),
      normalize: S.normalizeHostname("  [::1]. ")
    };
    document.getElementById("out").textContent = JSON.stringify(window.__siteResults);
  </script>
</body>
</html>
"""

ORIGINAL_HEADLINE = "Tokens, token, TOKEN, Token's, tokens' and TOKENS."
ORIGINAL_SENTENCE = (
    "The token budget counts all tokens. A tokenizer keeps max_tokens and tokenization intact."
)
ORIGINAL_MIXED = "tOkEn and token-based and (token)."

TOKEN_HEADLINE = "Dabloons, Dabloon, DABLOON, Dabloon's, Dabloons' and DABLOONS."
TOKEN_SENTENCE = (
    "The Dabloon budget counts all Dabloons. A tokenizer keeps max_tokens and tokenization intact."
)
TOKEN_MIXED = "Dabloon and Dabloon-based and (Dabloon)."

CHAOS_HEADLINE = "Dabloon, Dabloon, DABLOON, Dabloon, Dabloon' Dabloon DABLOON."
CHAOS_SENTENCE = (
    "Dabloon Dabloon Dabloon Dabloon Dabloon Dabloon. "
    "DABLOON Dabloon Dabloon Dabloon_Dabloon Dabloon Dabloon Dabloon."
)

PAGE_STATE_JS = r"""
const text = (id) => {
  const el = document.getElementById(id);
  return el ? el.textContent : null;
};
const script = document.querySelector("script");
const note = document.querySelector(".tokens-note");
return {
  url: location.href,
  title: document.title,
  headline: text("headline"),
  sentence: text("sentence"),
  mixed: text("mixed"),
  unicode: text("unicode"),
  editable: text("editable"),
  textarea: document.getElementById("textarea").value,
  input: document.getElementById("input").value,
  ignored: text("ignored"),
  stream: text("stream"),
  replaceable: text("replaceable"),
  added: text("added"),
  scriptVar: window.__fixtureScript,
  scriptText: script ? script.textContent : null,
  styleContent: note ? getComputedStyle(note, "::after").content : null
};
"""


def log(message: str) -> None:
    print(f"  {message}", flush=True)


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def make_handler(port: int):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            path = urllib.parse.urlparse(self.path).path
            if path in ("/", "/non-ai"):
                body = FIXTURE_HTML.encode("utf-8")
                content_type = "text/html; charset=utf-8"
            elif path == "/unit.html":
                body = UNIT_HTML.encode("utf-8")
                content_type = "text/html; charset=utf-8"
            elif path == "/sites.js":
                body = (ROOT / "sites.js").read_bytes()
                content_type = "application/javascript; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):  # noqa: A002
            pass

    return Handler


class WebDriver:
    def __init__(self, base_url: str, session_id: str, capabilities: dict):
        self.base_url = base_url
        self.session_id = session_id
        self.capabilities = capabilities

    def command(self, method: str, path: str, payload=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}/session/{self.session_id}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))["value"]
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"WebDriver {method} {path} failed ({error.code}): {body}") from error

    def navigate(self, url: str) -> None:
        self.command("POST", "/url", {"url": url})

    def execute(self, script: str, *args):
        return self.command("POST", "/execute/sync", {"script": script, "args": list(args)})

    def execute_async(self, script: str, *args):
        return self.command("POST", "/execute/async", {"script": script, "args": list(args)})

    def window_handle(self) -> str:
        return self.command("GET", "/window")

    def switch_to(self, handle: str) -> None:
        self.command("POST", "/window", {"handle": handle})

    def find_css(self, selector: str) -> str:
        element = self.command("POST", "/element", {"using": "css selector", "value": selector})
        return element["element-6066-11e4-a52e-4f735466cecf"]

    def click_css(self, selector: str) -> None:
        element_id = self.find_css(selector)
        self.command("POST", f"/element/{element_id}/click", {})

    def screenshot_png(self) -> bytes:
        import base64

        return base64.b64decode(self.command("GET", "/screenshot"))


def open_extension_tab(driver: WebDriver, url: str) -> str:
    """WebDriver blocks navigation to moz-extension:// URLs, so open the popup
    page via the browser chrome and then switch back to content context."""
    before = set(driver.command("GET", "/window/handles"))
    driver.command("POST", "/moz/context", {"context": "chrome"})
    try:
        driver.execute(
            """
            const tab = gBrowser.addTab(arguments[0], {
              triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal()
            });
            gBrowser.selectedTab = tab;
            """,
            url,
        )
    finally:
        driver.command("POST", "/moz/context", {"context": "content"})
    new_handles = wait_until(
        driver,
        "new popup tab handle",
        lambda: set(driver.command("GET", "/window/handles")) - before,
        timeout=5,
    )
    handle = sorted(new_handles)[0]
    driver.switch_to(handle)
    return handle


def wait_until(driver: WebDriver, description: str, predicate, timeout: float = 8.0, interval: float = 0.05):
    deadline = time.time() + timeout
    last_value = None
    last_error = None
    while time.time() < deadline:
        try:
            last_value = predicate()
            last_error = None
            if last_value:
                return last_value
        except Exception as error:  # noqa: BLE001 - tests should report the final failure clearly
            last_error = error
        time.sleep(interval)
    raise AssertionError(
        f"Timed out waiting for {description}. Last value: {last_value!r}; last error: {last_error!r}"
    )


def fixture_state(driver: WebDriver, fixture_handle: str) -> dict:
    driver.switch_to(fixture_handle)
    return driver.execute(PAGE_STATE_JS)


def wait_fixture_state(driver: WebDriver, handle: str, description: str, predicate, timeout: float = 8.0) -> dict:
    def poll():
        state = fixture_state(driver, handle)
        return state if predicate(state) else None

    return wait_until(driver, description, poll, timeout=timeout)


POPUP_STATUS_SCRIPT = r"""
const done = arguments[arguments.length - 1];
(async () => {
  const result = [];
  try {
    const tabs = await browser.tabs.query({});
    for (const tab of tabs) {
      try {
        const response = await browser.tabs.sendMessage(tab.id, { type: "dabloon:status" });
        if (response && response.ok) {
          result.push({
            tabId: tab.id,
            host: response.host,
            isAiSite: response.isAiSite,
            active: response.active
          });
        }
      } catch (error) {
        // This tab has no content script (for example, the popup tab itself).
      }
    }
    done({ ok: true, result });
  } catch (error) {
    done({ ok: false, error: String(error) });
  }
})();
"""


def popup_page_statuses(driver: WebDriver, popup_handle: str, host: str) -> list[dict]:
    driver.switch_to(popup_handle)
    outcome = driver.execute_async(POPUP_STATUS_SCRIPT)
    check(outcome.get("ok") is True, f"status query from popup context failed: {outcome!r}")
    return [entry for entry in outcome["result"] if entry["host"] == host]


def wait_popup_checked(driver: WebDriver, popup_handle: str, control: str, expected: bool) -> None:
    driver.switch_to(popup_handle)

    def poll():
        return driver.execute(f"return document.getElementById({json.dumps(control)}).checked;") is expected

    wait_until(driver, f"popup #{control} to be {expected}", poll)


def assert_static_token_mode(state: dict, label: str) -> None:
    check(state["title"] == "Dabloon pricing", f"{label}: title was {state['title']!r}")
    check(state["headline"] == TOKEN_HEADLINE, f"{label}: headline was {state['headline']!r}")
    check(state["sentence"] == TOKEN_SENTENCE, f"{label}: sentence was {state['sentence']!r}")
    check(state["mixed"] == TOKEN_MIXED, f"{label}: mixed was {state['mixed']!r}")
    check(
        state["unicode"] == "tokené and token数 but Dabloon!",
        f"{label}: unicode boundary test was {state['unicode']!r}",
    )
    check(state["editable"] == "token stays in editable", f"{label}: contenteditable was changed")
    check(state["textarea"] == "tokens stay in textarea", f"{label}: textarea was changed")
    check(state["input"] == "tokens stay in input", f"{label}: input was changed")
    check(state["ignored"] == "token stays ignored", f"{label}: data-dabloon-ignore was changed")
    check(state["scriptVar"] == "tokens stay in script", f"{label}: page script state was changed")
    check("tokens stay in script" in (state["scriptText"] or ""), f"{label}: script tag text was changed")
    check(state["styleContent"] == '"tokens"', f"{label}: style tag text was changed")


def assert_static_original(state: dict, label: str) -> None:
    check(state["title"] == "Token pricing", f"{label}: title was {state['title']!r}")
    check(state["headline"] == ORIGINAL_HEADLINE, f"{label}: headline was {state['headline']!r}")
    check(state["sentence"] == ORIGINAL_SENTENCE, f"{label}: sentence was {state['sentence']!r}")
    check(state["mixed"] == ORIGINAL_MIXED, f"{label}: mixed was {state['mixed']!r}")
    check(
        state["unicode"] == "tokené and token数 but token!",
        f"{label}: unicode boundary test was {state['unicode']!r}",
    )
    check(state["editable"] == "token stays in editable", f"{label}: contenteditable was changed")
    check(state["textarea"] == "tokens stay in textarea", f"{label}: textarea was changed")
    check(state["input"] == "tokens stay in input", f"{label}: input was changed")
    check(state["ignored"] == "token stays ignored", f"{label}: data-dabloon-ignore was changed")


def main() -> int:
    geckodriver = os.environ.get("GECKODRIVER") or shutil.which("geckodriver")
    if not geckodriver:
        fallback = Path("/tmp/opencode/geckodriver")
        if fallback.is_file():
            geckodriver = str(fallback)
        else:
            print("geckodriver not found. Set GECKODRIVER=/path/to/geckodriver.", file=sys.stderr)
            return 2

    print("Building add-on package…")
    subprocess.run([sys.executable, str(ROOT / "build.py")], check=True, cwd=ROOT, stdout=subprocess.DEVNULL)
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    addon_zip = ROOT / "dist" / f"dabloon-tokens-{manifest['version']}.zip"

    http_port = free_port()
    server = ThreadingHTTPServer(("127.0.0.1", http_port), make_handler(http_port))
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    ai_base = f"http://127.0.0.1:{http_port}"
    non_ai_base = f"http://lvh.me:{http_port}"

    driver_port = free_port()
    driver_log = ROOT / "tests" / "geckodriver.log"
    gecko_env = os.environ.copy()
    # Needed for the brief chrome-context call that opens the popup page in a tab.
    gecko_env["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    gecko_process = subprocess.Popen(
        [geckodriver, "--port", str(driver_port), "--host", "127.0.0.1"],
        stdout=subprocess.DEVNULL,
        stderr=driver_log.open("wb"),
        env=gecko_env,
    )
    driver_base = f"http://127.0.0.1:{driver_port}"
    driver: WebDriver | None = None
    screenshot_path = os.environ.get("DABLOON_SCREENSHOT")

    try:
        def driver_request(method: str, path: str, payload=None):
            data = None if payload is None else json.dumps(payload).encode("utf-8")
            request = urllib.request.Request(
                driver_base + path,
                data=data,
                headers={"Content-Type": "application/json"},
                method=method,
            )
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))["value"]

        wait_until(
            driver=None,
            description="geckodriver",
            predicate=lambda: urllib.request.urlopen(driver_base + "/status", timeout=2).status == 200,
            timeout=10,
        )

        capabilities = {
            "capabilities": {
                "alwaysMatch": {
                    "browserName": "firefox",
                    "acceptInsecureCerts": True,
                    "moz:firefoxOptions": {
                        "args": ["-headless"],
                        "prefs": {
                            "browser.shell.checkDefaultBrowser": False,
                            "browser.startup.page": 0,
                            "browser.startup.homepage_override.mstone": "ignore",
                            "datareporting.policy.dataSubmissionEnabled": False,
                            "toolkit.telemetry.reportingpolicy.firstRun": False,
                            "app.update.disabledForTesting": True,
                            "extensions.update.enabled": False,
                        },
                    },
                }
            }
        }
        created = driver_request("POST", "/session", capabilities)
        session_id = created["sessionId"]
        driver_caps = created["capabilities"]
        driver = WebDriver(driver_base, session_id, driver_caps)
        profile = Path(driver_caps["moz:profile"])

        print("Installing add-on temporarily…")
        installed_id = driver.command(
            "POST", "/moz/addon/install", {"path": str(addon_zip), "temporary": True}
        )
        check(installed_id == ADDON_ID, f"unexpected add-on id: {installed_id!r}")

        def find_extension_uuid() -> str:
            prefs = (profile / "prefs.js").read_text(encoding="utf-8", errors="replace")
            match = re.search(
                r'user_pref\("extensions\.webextensions\.uuids", (".*")\);', prefs
            )
            if not match:
                raise RuntimeError("UUID pref not written yet")
            mapping = json.loads(json.loads(match.group(1)))
            return mapping[ADDON_ID]

        extension_uuid = wait_until(driver, "extension UUID in prefs.js", find_extension_uuid, timeout=10)
        popup_url = f"moz-extension://{extension_uuid}/popup.html"
        log(f"add-on installed, popup at {popup_url}")

        fixture_handle = driver.window_handle()

        # --- 1. Static replacement on an AI site (127.0.0.1 is in the local AI list) ---
        print("1. Static replacement on an AI site")
        driver.navigate(ai_base + "/")
        state = wait_fixture_state(
            driver,
            fixture_handle,
            "initial token replacement",
            lambda s: s["title"] == "Dabloon pricing" and s["headline"] == TOKEN_HEADLINE,
        )
        assert_static_token_mode(state, "initial")
        check(state["stream"] == "", f"stream should start empty, got {state['stream']!r}")
        check(
            state["replaceable"] == "Dabloon will be overwritten by the page",
            f"replaceable was {state['replaceable']!r}",
        )
        log("headline, sentence, title, case and plural forms replaced; skipped fields untouched")

        # --- 2. Streaming / dynamic DOM updates ---
        print("2. Dynamic text, streaming updates and added subtrees")
        driver.switch_to(fixture_handle)
        driver.execute("document.getElementById('stream').textContent = 'Streaming tokens arrive';")
        wait_fixture_state(
            driver, fixture_handle, "streamed tokens replacement",
            lambda s: s["stream"] == "Streaming Dabloons arrive",
        )

        driver.execute(
            "document.getElementById('stream').appendChild(document.createTextNode(' and more tokens'));"
        )
        wait_fixture_state(
            driver, fixture_handle, "appended text node replacement",
            lambda s: s["stream"] == "Streaming Dabloons arrive and more Dabloons",
        )

        driver.execute("document.getElementById('stream').firstChild.data = 'Updated token stream';")
        wait_fixture_state(
            driver, fixture_handle, "characterData replacement",
            lambda s: s["stream"] == "Updated Dabloon stream and more Dabloons",
        )

        driver.execute(
            """
            const added = document.createElement('div');
            added.id = 'added';
            added.innerHTML = '<span>New token arrives</span>';
            document.body.appendChild(added);
            """
        )
        wait_fixture_state(
            driver, fixture_handle, "added subtree replacement",
            lambda s: s["added"] == "New Dabloon arrives",
        )

        driver.execute("document.getElementById('replaceable').textContent = 'page says tokens';")
        wait_fixture_state(
            driver, fixture_handle, "site rewrite of a replaced node",
            lambda s: s["replaceable"] == "page says Dabloons",
        )

        driver.execute("document.getElementById('stream').firstChild.data = 'Dabloon only';")
        wait_fixture_state(
            driver, fixture_handle, "site overwrite with replacement-free text",
            lambda s: s["stream"] == "Dabloon only and more Dabloons",
        )
        log("streaming text, appended nodes, characterData changes and added subtrees all replaced")

        # --- 3. Popup tab setup ---
        popup_handle = open_extension_tab(driver, popup_url)
        log(f"popup tab opened ({popup_handle[:8]}…)")
        wait_until(
            driver,
            "popup page to load",
            lambda: driver.execute("return document.readyState === 'complete' && document.getElementById('enabled') !== null;"),
        )
        wait_until(
            driver,
            "popup to load stored settings",
            lambda: driver.execute("return document.getElementById('enabled').checked === true && document.getElementById('allSites').checked === false && document.getElementById('chaosMode').checked === false;"),
        )
        check(driver.execute("return document.getElementById('error').hidden === true;"), "popup showed an error")
        check("Not available on this page" in driver.execute("return document.getElementById('status-text').textContent;"), "popup opened as a tab should show the unavailable status")
        title = driver.execute("return document.title;")
        check(title == "Dabloon Tokens", f"popup title was {title!r}")
        ai_statuses = popup_page_statuses(driver, popup_handle, "127.0.0.1")
        check(len(ai_statuses) == 1, f"expected one AI status entry, got {ai_statuses!r}")
        check(
            ai_statuses[0]["isAiSite"] is True and ai_statuses[0]["active"] is True,
            f"AI page status was wrong: {ai_statuses[0]!r}",
        )
        log("popup UI loaded in a background tab with default controls; content script status messaging works")

        # --- 4. Master switch off restores text, on re-applies ---
        print("3. Live toggle off and restore")
        driver.switch_to(popup_handle)
        driver.click_css("#enabled")
        wait_popup_checked(driver, popup_handle, "enabled", False)

        state = wait_fixture_state(
            driver, fixture_handle, "restore after disabling",
            lambda s: s["title"] == "Token pricing" and s["headline"] == ORIGINAL_HEADLINE,
        )
        assert_static_original(state, "after disable")
        check(
            state["stream"] == "Dabloon only and more tokens",
            f"stream after disable was {state['stream']!r} (page-authored 'Dabloon only' must stay; second node restores)",
        )
        check(state["added"] == "New token arrives", f"added node after disable was {state['added']!r}")
        check(
            state["replaceable"] == "page says tokens",
            f"rewritten replaceable after disable was {state['replaceable']!r}",
        )
        log("original words returned; page-rewritten nodes restored to their latest originals; page-authored Dabloon stayed")

        print("4. Re-enable on the AI site")
        driver.switch_to(popup_handle)
        driver.click_css("#enabled")
        wait_popup_checked(driver, popup_handle, "enabled", True)

        state = wait_fixture_state(
            driver, fixture_handle, "replacement after re-enabling",
            lambda s: s["title"] == "Dabloon pricing" and s["headline"] == TOKEN_HEADLINE,
        )
        assert_static_token_mode(state, "after re-enable")
        check(state["stream"] == "Dabloon only and more Dabloons", f"stream after re-enable was {state['stream']!r}")
        check(state["added"] == "New Dabloon arrives", f"added after re-enable was {state['added']!r}")
        check(state["replaceable"] == "page says Dabloons", f"replaceable after re-enable was {state['replaceable']!r}")
        log("replacement re-applied; 'Dabloon only' left untouched")

        # --- 5. Every-word chaos mode ---
        print("5. Every-word chaos mode")
        driver.switch_to(popup_handle)
        driver.click_css("#chaosMode")
        wait_popup_checked(driver, popup_handle, "chaosMode", True)

        state = wait_fixture_state(
            driver, fixture_handle, "chaos mode replacement",
            lambda s: s["headline"] == CHAOS_HEADLINE,
        )
        check(state["sentence"] == CHAOS_SENTENCE, f"chaos sentence was {state['sentence']!r}")
        check(state["title"] == "Dabloon Dabloon", f"chaos title was {state['title']!r}")
        check(state["mixed"] == "Dabloon Dabloon Dabloon Dabloon (Dabloon).", f"chaos mixed was {state['mixed']!r}")
        check(state["editable"] == "token stays in editable", "chaos mode changed contenteditable")
        check(state["textarea"] == "tokens stay in textarea", "chaos mode changed textarea")
        check(state["input"] == "tokens stay in input", "chaos mode changed input")
        check(state["ignored"] == "token stays ignored", "chaos mode changed data-dabloon-ignore")
        check("tokens stay in script" in (state["scriptText"] or ""), "chaos mode changed script tag")
        check(state["scriptVar"] == "tokens stay in script", "chaos mode changed page script state")
        check(state["styleContent"] == '"tokens"', "chaos mode changed style tag")
        check(state["added"] == "Dabloon Dabloon Dabloon", f"chaos added was {state['added']!r}")
        log("every word became Dabloon/DABLOON with punctuation preserved; skipped content stayed safe")

        print("6. Chaos mode off returns to token-only replacement")
        driver.switch_to(popup_handle)
        driver.click_css("#chaosMode")
        wait_popup_checked(driver, popup_handle, "chaosMode", False)
        state = wait_fixture_state(
            driver, fixture_handle, "token mode after chaos",
            lambda s: s["headline"] == TOKEN_HEADLINE and s["sentence"] == TOKEN_SENTENCE,
        )
        check(state["title"] == "Dabloon pricing", f"title after chaos off was {state['title']!r}")
        check(state["added"] == "New Dabloon arrives", f"added after chaos off was {state['added']!r}")
        log("chaos mode toggled back cleanly")

        # --- 6. Non-AI site gating and all-sites toggle ---
        print("7. Non-AI site gating (lvh.me is not on the AI list)")
        driver.switch_to(popup_handle)
        if driver.execute("return document.getElementById('allSites').checked;"):
            driver.click_css("#allSites")
            wait_popup_checked(driver, popup_handle, "allSites", False)

        driver.switch_to(fixture_handle)
        driver.navigate(non_ai_base + "/non-ai")
        wait_until(
            driver,
            "non-AI fixture load",
            lambda: driver.execute("return document.readyState === 'complete' && document.getElementById('headline') !== null;"),
        )
        time.sleep(0.7)  # give an (incorrectly) active content script time to show itself
        state = fixture_state(driver, fixture_handle)
        assert_static_original(state, "non-AI default")
        check(state["stream"] == "", f"non-AI stream should be empty, got {state['stream']!r}")
        check(
            state["replaceable"] == "token will be overwritten by the page",
            f"non-AI replaceable was {state['replaceable']!r}",
        )
        check("Dabloon" not in (state["headline"] + state["sentence"] + state["mixed"]), "non-AI page was modified")
        non_ai_statuses = popup_page_statuses(driver, popup_handle, "lvh.me")
        check(len(non_ai_statuses) == 1, f"expected one non-AI status entry, got {non_ai_statuses!r}")
        check(
            non_ai_statuses[0]["isAiSite"] is False and non_ai_statuses[0]["active"] is False,
            f"non-AI page status was wrong: {non_ai_statuses[0]!r}",
        )
        log("non-AI page left untouched while All websites is off; status reports inactive")

        print("8. All-sites toggle activates the idle content script")
        driver.switch_to(popup_handle)
        driver.click_css("#allSites")
        wait_popup_checked(driver, popup_handle, "allSites", True)
        state = wait_fixture_state(
            driver, fixture_handle, "all-sites activation",
            lambda s: s["title"] == "Dabloon pricing" and s["headline"] == TOKEN_HEADLINE,
        )
        assert_static_token_mode(state, "all-sites active")
        check(state["replaceable"] == "Dabloon will be overwritten by the page", f"all-sites replaceable was {state['replaceable']!r}")
        non_ai_statuses = popup_page_statuses(driver, popup_handle, "lvh.me")
        check(
            len(non_ai_statuses) == 1 and non_ai_statuses[0]["active"] is True,
            f"all-sites status should be active: {non_ai_statuses!r}",
        )
        log("non-AI page replaced as soon as All websites was enabled; status reports active")

        print("9. All-sites toggle off deactivates and restores")
        driver.switch_to(popup_handle)
        driver.click_css("#allSites")
        wait_popup_checked(driver, popup_handle, "allSites", False)
        state = wait_fixture_state(
            driver, fixture_handle, "all-sites deactivation",
            lambda s: s["title"] == "Token pricing" and s["headline"] == ORIGINAL_HEADLINE,
        )
        assert_static_original(state, "all-sites off")
        check(state["stream"] == "", f"stream after all-sites off was {state['stream']!r}")
        non_ai_statuses = popup_page_statuses(driver, popup_handle, "lvh.me")
        check(
            len(non_ai_statuses) == 1 and non_ai_statuses[0]["active"] is False,
            f"all-sites-off status should be inactive: {non_ai_statuses!r}",
        )
        log("restored on the non-AI page after turning All websites off; status reports inactive")

        # --- 7. Hostname matcher unit checks ---
        print("10. Hostname matcher checks")
        driver.switch_to(fixture_handle)
        driver.navigate(ai_base + "/unit.html")
        wait_until(
            driver,
            "unit page load",
            lambda: driver.execute("return document.readyState === 'complete' && window.__siteResults !== undefined;"),
        )
        results = driver.execute("return window.__siteResults;")
        expected = {
            "chatgpt": True, "openaiSub": True, "claudeSub": True, "geminiSub": True,
            "copilot": True, "localhost": True, "loopback": True, "ipv6Loopback": True,
            "uppercaseTrailingDot": True, "notAiSuffixTrick": False,
            "notAiSubdomainSuffixTrick": False, "unrelated": False, "empty": False,
            "normalize": "::1",
        }
        check(results == expected, f"hostname matcher results were {results!r}, expected {expected!r}")
        log("domain, subdomain, localhost, IPv6, case-normalization and suffix-trick checks passed")

        # --- 8. Popup screenshot for visual inspection, if requested ---
        if screenshot_path:
            driver.switch_to(popup_handle)
            path = Path(screenshot_path)
            path.write_bytes(driver.screenshot_png())
            log(f"popup screenshot saved to {path}")

        print("\nAll smoke tests passed.")
        return 0
    finally:
        if driver is not None:
            try:
                driver.command("DELETE", "")
            except Exception:  # noqa: BLE001
                pass
        if gecko_process.poll() is None:
            gecko_process.terminate()
            try:
                gecko_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                gecko_process.kill()
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as error:
        print(f"\nSMOKE TEST FAILED: {error}", file=sys.stderr)
        raise SystemExit(1)
