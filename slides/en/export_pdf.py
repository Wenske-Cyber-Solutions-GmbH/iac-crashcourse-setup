#!/usr/bin/env python3
"""Export dist/deck.html to PDF with headless Chrome or Chromium.

Why not plain `chrome --headless --print-to-pdf`: reveal.js builds its print
pages (`?print-pdf`) asynchronously, after the load event. The plain command
prints at load time and is racy (sometimes a blank page). This script drives
Chrome over the DevTools pipe (stdlib only), waits until reveal has created
one `.pdf-page` per slide and the fonts are loaded, and then prints.

Usage, from the repo root (run build.py first, or pass --build):
    python3 build.py
    python3 export_pdf.py --output /path/to/deck.pdf

Chrome is looked up at the standard macOS and Linux paths; set CHROME_BIN to
use another binary. The PDF is written where --output says (default
dist/deck.pdf, git-ignored together with dist/).
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
]


def find_chrome():
    env = os.environ.get("CHROME_BIN", "")
    if env:
        return env if Path(env).is_file() else None
    return next((c for c in CANDIDATES if Path(c).is_file()), None)


class Cdp:
    """Minimal DevTools protocol client over --remote-debugging-pipe."""

    def __init__(self, chrome, user_data_dir):
        to_chrome_r, self.to_chrome_w = os.pipe()
        self.from_chrome_r, from_chrome_w = os.pipe()

        def child_setup():
            os.dup2(to_chrome_r, 3)
            os.dup2(from_chrome_w, 4)

        self.proc = subprocess.Popen(
            [chrome, "--headless=new", "--disable-gpu", "--no-first-run",
             "--remote-debugging-pipe", f"--user-data-dir={user_data_dir}",
             "about:blank"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, preexec_fn=child_setup,
            close_fds=True, pass_fds=(3, 4),
        )
        os.close(to_chrome_r)
        os.close(from_chrome_w)
        self.next_id = 0
        self.buffer = b""

    def _read_message(self, deadline):
        while b"\0" not in self.buffer:
            if time.monotonic() > deadline:
                raise TimeoutError("no answer from Chrome")
            chunk = os.read(self.from_chrome_r, 1 << 20)
            if not chunk:
                raise RuntimeError("Chrome closed the DevTools pipe")
            self.buffer += chunk
        raw, self.buffer = self.buffer.split(b"\0", 1)
        return json.loads(raw)

    def call(self, method, params=None, session=None, timeout=60):
        self.next_id += 1
        message = {"id": self.next_id, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        os.write(self.to_chrome_w, json.dumps(message).encode() + b"\0")
        deadline = time.monotonic() + timeout
        while True:
            reply = self._read_message(deadline)
            if reply.get("id") == self.next_id:
                if "error" in reply:
                    raise RuntimeError(f"{method}: {reply['error']}")
                return reply.get("result", {})

    def close(self):
        try:
            self.call("Browser.close", timeout=5)
        except Exception:
            pass
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        for fd in (self.to_chrome_w, self.from_chrome_r):
            try:
                os.close(fd)
            except OSError:
                pass


def count_slides(html):
    # Scripts are skipped: the standalone build inlines reveal.js and its
    # plugins, whose code contains "<section" in strings.
    text = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    text = re.sub(r"<script\b[^>]*>.*?</script>", "", text, flags=re.S | re.I)
    count, stack = 0, []
    for m in re.finditer(r"<(/?)section\b[^>]*>", text):
        if m.group(1):
            count += 1 if stack.pop() else 0
        else:
            if stack:
                stack[-1] = False
            stack.append(True)
    return count


def export(deck, output, chrome, user_data_dir, timeout=60):
    expected = count_slides(Path(deck).read_text(encoding="utf-8"))
    cdp = Cdp(chrome, user_data_dir)
    try:
        url = Path(deck).resolve().as_uri() + "?print-pdf"
        target = cdp.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        session = cdp.call("Target.attachToTarget",
                           {"targetId": target, "flatten": True})["sessionId"]
        cdp.call("Page.enable", session=session)
        cdp.call("Page.navigate", {"url": url}, session=session)
        wait = (
            "new Promise(function (resolve) {"
            " var t0 = Date.now();"
            " (function poll() {"
            "  var n = document.querySelectorAll('.pdf-page').length;"
            "  if (n === %d) { document.fonts.ready.then(function () { resolve(n); }); }"
            "  else if (Date.now() - t0 > %d) { resolve(-n - 1); }"
            "  else { setTimeout(poll, 100); }"
            " })();"
            "})" % (expected, timeout * 1000)
        )
        result = cdp.call("Runtime.evaluate",
                          {"expression": wait, "awaitPromise": True,
                           "returnByValue": True},
                          session=session, timeout=timeout + 10)
        pages = result["result"]["value"]
        if pages != expected:
            raise RuntimeError(
                f"reveal built {abs(pages) - 1 if pages < 0 else pages} print pages, expected {expected}")
        pdf = cdp.call("Page.printToPDF",
                       {"preferCSSPageSize": True, "printBackground": True,
                        "displayHeaderFooter": False},
                       session=session, timeout=timeout)
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_bytes(base64.b64decode(pdf["data"]))
        return expected
    finally:
        cdp.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--deck", default="dist/deck.html")
    parser.add_argument("--output", default="dist/deck.pdf")
    parser.add_argument("--build", action="store_true", help="run build.py first")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parent
    deck = Path(args.deck)
    if not deck.is_absolute():
        deck = root / deck
    if args.build:
        sys.path.insert(0, str(root))
        import build
        build.write_deck(root, deck)
    if not deck.is_file():
        raise SystemExit(f"export_pdf.py: {deck} not found, run build.py first")
    chrome = find_chrome()
    if not chrome:
        raise SystemExit("export_pdf.py: no Chrome or Chromium found (set CHROME_BIN)")
    import tempfile
    with tempfile.TemporaryDirectory(prefix="deck-chrome-") as profile:
        n = export(deck, args.output, chrome, profile)
    print(f"wrote {args.output} ({n} pages)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
