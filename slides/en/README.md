# Course slides: Infrastructure as Code, crash course

Slides based on reveal.js 5.2.1 in the course design (Inter Regular, Bright and
Dark, blue as the only accent). Everything runs locally: no CDN calls, no
Google Fonts, can be presented without internet.

Slide text and speaker notes are in English (`<html lang="en">` in
`index.html`). `build.py` takes the language from `index.html`; the checks
follow it.

## Viewing

Three ways, all without internet:

1. Static page (for the course day and for export): run `python3 build.py` in
   the repo root. This writes `dist/deck.html` (slides inline, no `fetch()`,
   also opens by double-click over `file://`). Rebuild after every change in
   `sections/`. `dist/` is in `.gitignore`.
2. Development view, loads the sections on demand and needs a local web
   server:

   ```
   python3 -m http.server 8000 --bind 127.0.0.1
   ```

   Then open `http://127.0.0.1:8000/`.
3. A single file to hand over: `python3 build.py --standalone` writes
   `dist/deck-standalone.html` with reveal.js, theme, fonts, figures and
   screenshots inline. Use `--output` for any other location.

`s` opens the speaker view with the speaker notes, `f` full screen, `o` the
overview.

## PDF export

Chrome or Chromium at the default paths, otherwise set `CHROME_BIN`:

```
python3 build.py
python3 export_pdf.py --output /path/to/course.pdf
```

`export_pdf.py` drives headless Chrome through the DevTools pipe and prints
only when reveal.js has built all print pages and the fonts are loaded. A
plain `chrome --headless --print-to-pdf` call prints too early and sometimes
produces empty pages. Page size (1920x1080 pixels, no margin) and
`print-color-adjust: exact` are set in `theme/wcs.css`.

## Structure

| Path | Content |
| --- | --- |
| `index.html` | Frame, loader (list `SECTIONS`), `Reveal.initialize()` |
| `build.py` | builds `dist/deck.html` from `index.html`, `sections/`, `figures/` and `img/`; with `--standalone` a file without further dependencies |
| `export_pdf.py` | PDF export through headless Chrome |
| `theme/wcs.css` | Course theme: Bright and Dark tokens, grid, typography, rows, status, plus the patterns for exercise and demo slides |
| `sections/NN-<slug>.html` | Slide sections, each a series of `<section>` with speaker notes in `<aside class="notes">` |
| `figures/` | Figures as SVG, drawn by `figures/draw.py`; `figures/icons/` holds the embedded symbols |
| `img/` | Screenshots from the test GitLab, cropped, without names and IDs |
| `vendor/reveal.js/`, `fonts/inter/` | Third-party code and font, checksums in `VENDOR.md` |
| `tests/` | Checks, see below |

Add new sections to `SECTIONS` in `index.html` (in order of number). The
loader and `build.py` add the header (wordmark) and the footer with the slide
number automatically.

### Course day flow

| Section | Content |
| --- | --- |
| `00-start` | Title, what Terraform and OpenTofu are, structure of a resource block |
| `01-concepts`, `01-workflow` | Code, state and plan, then exercise 1 (without Azure) |
| `02-azure` | Provider, data source, module, variable, then exercise 2 |
| `03-for-each` | Map and for_each, then exercise 3 |
| `04-plans` | Exercise 4: read five real plans |
| `05-state-demo` | Demo: secrets in the state, change in the portal |
| `06-modules` | Root and child module, then exercise 5 |
| `07-merge-request` | GitLab workflow, demo of a change through a merge request |
| `08-close` | Import, runner, plan and apply job, state in GitLab, a real project |

The exercises are in the repository `course-labs` under `basics/01-workflow`
to `basics/05-module`. The step numbers on the slides are the numbers in the
README of the respective folder.

### Writing rules

- Short, simple sentences, as you would say them aloud; one thought per
  sentence.
- Titles are complete statements in one sentence, not topic labels. No "you"
  in the visible slide text, no times of day.
- The same word for the same thing throughout. A term is visible on a slide
  before the first exercise that needs it, not only in the notes.
- What raises questions on the slide instead of helping (origin details, side
  remarks, internal names) belongs in the speaker notes.
- No personal names in slides, notes or figures; name roles, for example
  "trainer".
- Do not invent anything: code and output come from checked runs and are at
  most shortened.

### Slide patterns

- Bright (default): `<section>` with `<h1>`, then `.rows` with `.row`
  (`.title`, `.text`).
- Dark: `<section class="wcs-dark">` for the opening of a block, with the
  course plan `<ol class="journey">`: finished parts `class="done"`, the
  current one `class="now"` with `<span class="status accent">Now</span>`.
- Title: `<section class="wcs-cover">` with `.cover-text` (gradient surface,
  wordmark in white only).
- Status: `<span class="status">word</span>`, variant `.accent`; always dot
  and word, never colour alone.
- Exercise steps: `.steps` with number (`.n`), action (`.do`) and result
  (`.see`).
- Figure: `<section class="figure-slide">` with a one-line heading and
  `<div class="figure"><img src="figures/<name>.svg"
  alt="..."></div>`. The loader and `build.py` replace the `<img>` with the
  SVG itself, so that the text uses the theme's Inter; the alt text becomes
  the `aria-label`.
- Screenshot: `<figure class="shot strip"><img src="img/<name>.png"
  alt="..."></figure>`. For `dist/deck.html`, `build.py` puts a `../` in front
  of the path, only in the `src` of an `<img>`.
- No icons, no bold, no italics, no capitals, no radii except circles, no
  shadows. Symbols exist only inside the figures.

### Figures

| File | Section | Content |
| --- | --- | --- |
| `opentofu-flow` | 00 | Code, the tofu command, the provider, the Azure API |
| `iac-loop` | 01 | Code and state go into the plan, apply changes Azure |
| `pipeline-flow` | 07 | Merge request and main pipeline |
| `runner-vm` | 08 | GitLab, two runners on one VM, the service principals |

`figures/draw.py` (Python standard library only) assembles the figures from
simple shapes: document, folder, server, terminal window, cloud, arrows. To
change one, edit `figures/draw.py`, then

```
python3 figures/draw.py             # all figures
python3 figures/draw.py runner-vm   # only this one
```

The checks compare every `figures/<name>.svg` with the output of the script.
IDs in the SVGs start with the figure name, because all figures end up in one
document.

Colours: the course palette, that is text, grey and blue as the only accent,
with surfaces in #F2F8FF (Azure) and #F2F2F2 (GitLab, code). The figures are
teaching graphics, not customer architecture; the colour semantics of the
diagram style guide (red unencrypted, green encrypted) do not apply here.

Symbols: the Azure symbols come from the azure2 library of draw.io, the
GitLab logo from `images/gitlab-logo.svg` of the same application (both from
the program package of the draw.io desktop application). The OpenTofu symbol
is the file `symbol-only/transparent/SVG/on-light.svg` from the official
repository github.com/opentofu/brand-artifacts.

## Checks

In the repo root:

```
python3 -m unittest discover -s tests -v
```

`tests/test_deck.py` checks build, theme, loader and figures: no external
references, local fonts, only Inter Regular, only kit colours (without status
colours), no radii and shadows, checksums according to `VENDOR.md`, load order
of the sections, structure of `dist/deck.html` and the single file, speaker
notes on every slide, language rules depending on `<html lang>`, no customer
names, internal host names or GUIDs. For the figures: equal to the output of
`figures/draw.py`, nothing executable, no references to other files, only kit
colours plus #F2F2F2, text from 20 px, every figure included exactly once. The
test knows the customer name only as a SHA-256 value, so that the name itself
is not in the repo.

`tests/test_slides.py` checks the content: slide count per section, heading
and notes on every slide, exercises in the right order with folder and step
numbers, terms and commands before the exercise that needs them, word choice
(no "you", no times of day, "Exercise" instead of "Lab"), screenshots present
and used, no URLs, tokens or test accounts.

Optional (`DECK_PDF_CHECK=1`, starts Chrome): page count of the PDF equals the
slide count.
