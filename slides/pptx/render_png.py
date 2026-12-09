"""Render every slide of a built deck (dist/deck.html) to a 3840x2160 PNG (1920x1080 at scale 2)
with headless Chrome. Usage: render_png.py DECK_ROOT OUT_DIR"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

CHROME = os.environ.get("CHROME_BIN", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

root = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=True)
deck = root / "dist" / "deck.html"
count = deck.read_text(encoding="utf-8").count('<div class="wcs-foot">')
profile = tempfile.mkdtemp(prefix="chrome-render-")
print("slides:", count)
for i in range(count):
    png = out / f"slide-{i + 1:02d}.png"
    cmd = [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
           f"--user-data-dir={profile}", "--no-first-run",
           "--window-size=1920,1080", "--force-device-scale-factor=2",
           "--virtual-time-budget=4000", f"--screenshot={png}",
           deck.as_uri() + f"#/{i}"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if r.returncode != 0 or not png.is_file():
        sys.exit(f"slide {i + 1}: chrome failed: {r.stderr[-500:]}")
print("done", out)
