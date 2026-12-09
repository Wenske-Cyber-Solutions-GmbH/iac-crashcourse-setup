"""Print every slide of DECK_ROOT/dist/deck.html as one vector PDF page, using the
same screen layout as the PNG screenshots (Chrome DevTools Protocol, screen media,
1920x1080 viewport). Usage: print_pdf.py DECK_ROOT OUT.pdf"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pymupdf
import websocket

CHROME = os.environ.get("CHROME_BIN", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
root, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
url = (root / "dist" / "deck.html").as_uri()
profile = Path(tempfile.mkdtemp(prefix="chrome-cdp-"))
proc = subprocess.Popen([CHROME, "--headless=new", "--no-first-run", "--hide-scrollbars",
                         f"--user-data-dir={profile}", "--remote-debugging-port=0",
                         "--window-size=1920,1080", "about:blank"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    port_file = profile / "DevToolsActivePort"
    for _ in range(100):
        if port_file.is_file() and port_file.read_text().strip():
            break
        time.sleep(0.1)
    port = port_file.read_text().split()[0]
    targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list"))
    ws_url = next(t["webSocketDebuggerUrl"] for t in targets if t["type"] == "page")
    ws = websocket.create_connection(ws_url, timeout=120, suppress_origin=True)
    counter = [0]

    def call(method, **params):
        counter[0] += 1
        ws.send(json.dumps({"id": counter[0], "method": method, "params": params}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == counter[0]:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg["result"]

    def evaluate(expr):
        r = call("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError(f"JS error: {r['exceptionDetails']}")
        return r["result"].get("value")

    call("Emulation.setDeviceMetricsOverride", width=1920, height=1080, deviceScaleFactor=1, mobile=False)
    call("Emulation.setEmulatedMedia", media="screen")
    call("Page.enable")
    call("Page.navigate", url=url)
    ready = "new Promise(r => { const ok = () => document.fonts.ready.then(() => r(true));" \
            " (window.Reveal && Reveal.isReady()) ? ok() : setTimeout(() => r(false), 200); })"
    for _ in range(100):
        if evaluate(ready):
            break
        time.sleep(0.2)
    else:
        sys.exit("Reveal did not become ready")
    count = evaluate("Reveal.getTotalSlides()")
    print("slides:", count, flush=True)
    merged = pymupdf.open()
    for i in range(count):
        evaluate(f"(() => {{ const s = Reveal.getSlides()[{i}]; const x = Reveal.getIndices(s);"
                 f" Reveal.slide(x.h, x.v); return true; }})()")
        evaluate("new Promise(r => setTimeout(() => r(true), 1200))")
        if evaluate("Reveal.getSlides().indexOf(Reveal.getCurrentSlide())") != i:
            sys.exit(f"slide {i + 1}: navigation failed")
        pdf = call("Page.printToPDF", paperWidth=20, paperHeight=11.25, marginTop=0, marginBottom=0,
                   marginLeft=0, marginRight=0, printBackground=True, preferCSSPageSize=False,
                   pageRanges="1", scale=1)
        page_doc = pymupdf.open("pdf", base64.b64decode(pdf["data"]))
        merged.insert_pdf(page_doc)
    merged.save(out)
    print("wrote", out, len(merged), "pages", flush=True)
finally:
    proc.terminate()
    proc.wait(timeout=30)
