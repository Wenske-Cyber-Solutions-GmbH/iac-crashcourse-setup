# Slides

- `iac_crash_course_en.pptx`, `iac_crash_course_de.pptx`: the finished decks (57 slides, speaker notes
  as PowerPoint notes). Each slide is a vector picture, sharp at any size, with a 4K picture as fallback
  for older PowerPoint versions. The text cannot be edited in PowerPoint; change the source instead.
- `en/`, `de/`: the source, reveal.js in HTML. How to view, edit and test: `en/README.md`.
- `pptx/`: turns a deck into a PPTX.

## Change a slide

Edit `en/sections/*.html` (or `de/`), then build and check:

```bash
cd slides/en
python3 build.py
python3 -m unittest discover -s tests
```

`dist/deck.html` opens in any browser; `s` shows the speaker notes.

## Make the PPTX again

Needs Google Chrome (another path: set `CHROME_BIN`) and the Python packages in
`pptx/requirements.txt`:

```bash
python3 -m venv /tmp/pptx-venv
/tmp/pptx-venv/bin/pip install -r slides/pptx/requirements.txt
cd slides
python3 en/build.py
/tmp/pptx-venv/bin/python pptx/print_pdf.py en /tmp/en.pdf
/tmp/pptx-venv/bin/python pptx/render_png.py en /tmp/en-png
/tmp/pptx-venv/bin/python pptx/make_pptx.py en /tmp/en.pdf /tmp/en-png iac_crash_course_en.pptx en-US "Infrastructure as code: crash course"
```

For German use `de`, `de-DE` and the title "Infrastructure as Code: Crashkurs".

`print_pdf.py` prints each slide as a vector PDF page, `render_png.py` takes a 3840x2160 screenshot of
each slide, and `make_pptx.py` puts both into one PPTX with the headline as alt text. PyMuPDF is licensed
under the AGPL; using it here to build the decks is fine, but do not ship it inside a product.
