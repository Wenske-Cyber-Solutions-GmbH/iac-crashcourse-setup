"""Static checks for the course deck: no external requests, local fonts,
WCS visual identity rules, vendor checksums, section loader.

Stdlib only. Run from the repo root:
    python3 -m unittest discover -s tests -v
"""
import base64
import hashlib
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "index.html"
THEME = ROOT / "theme" / "wcs.css"

# Hex colours of the WCS kit (tokens/colors.css, Stand Oktober 2026): neutrals,
# the Sphere blue scale and the two gradients, plus #D6E4F5 (second headline
# sentence on gradient surfaces, kit readme).
# Deliberately NOT included: the status colours (red #D93025, orange #E8710A,
# yellow #E5A800, green #1E8E3E), their soft tints and their Dark variants.
# The deck rule is "blue is the only accent": status is shown as a dot plus a
# word in text, accent or accent-muted colour, never in traffic-light colours.
# Allowing them here would let an orange or red accent pass the test.
KIT_COLOURS = {
    "#000000", "#1B1B1B", "#FFFFFF", "#FDFDFD", "#808080", "#A6A6A6",
    "#BDBDBD", "#3E3E3E", "#010102", "#0A1E37", "#184F8D", "#2B6DB7",
    "#1170DC", "#3D7BC2", "#65A1E6", "#80B4EB", "#A2C9F5", "#F2F8FF",
    "#0E509C", "#030A16", "#06162E", "#0A2549", "#0E3566", "#13467F",
    "#1A5596", "#2463AA", "#0A0A0A", "#D6E4F5",
}
FORBIDDEN_STATUS_COLOURS = {
    "#D93025", "#E8710A", "#E5A800", "#1E8E3E",
    "#FCE8E6", "#FEEFE3", "#FFF6D5", "#E6F4EA",
    "#F28B82", "#F5A25D", "#F2C94C", "#6CC17A",
    "#3A1512", "#3A2412", "#3A3012", "#12321A",
}

# Files that are the deck itself (not vendored code).
def deck_files():
    files = [INDEX]
    files += sorted((ROOT / "theme").glob("*.css"))
    files += sorted((ROOT / "sections").glob("*.html"))
    return files


def read(path):
    return path.read_text(encoding="utf-8")


def theme_css():
    return re.sub(r"/\*.*?\*/", "", read(THEME), flags=re.S)


class ExternalReferences(unittest.TestCase):
    def test_no_external_references(self):
        pattern = re.compile(
            r"""(?:\bsrc|\bhref)\s*=\s*["']?\s*(?:https?:)?//"""
            r"""|url\(\s*["']?\s*(?:https?:)?//"""
            r"""|@import\s+(?:url\()?\s*["']?\s*(?:https?:)?//""",
            re.I,
        )
        offenders = []
        for f in deck_files():
            if pattern.search(read(f)):
                offenders.append(f.relative_to(ROOT).as_posix())
        self.assertEqual(offenders, [])

    def test_deck_files_exist(self):
        self.assertTrue(INDEX.is_file())
        self.assertTrue(THEME.is_file())
        self.assertTrue((ROOT / "sections" / "00-start.html").is_file())


class FontsAndType(unittest.TestCase):
    def test_fonts_are_local(self):
        css = theme_css()
        blocks = re.findall(r"@font-face\s*\{(.*?)\}", css, flags=re.S)
        self.assertTrue(blocks, "no @font-face in theme/wcs.css")
        fonts_dir = (ROOT / "fonts").resolve()
        for block in blocks:
            urls = re.findall(r"url\(\s*[\"']?([^)\"']+)", block)
            self.assertTrue(urls, "@font-face without url()")
            for u in urls:
                self.assertNotRegex(u, r"^(?:https?:)?//")
                target = (THEME.parent / u).resolve()
                self.assertTrue(
                    str(target).startswith(str(fonts_dir)),
                    f"font outside fonts/: {u}",
                )
                self.assertTrue(target.is_file(), f"missing font file: {u}")

    def test_inter_regular_only(self):
        for f in deck_files():
            text = read(f)
            if f.suffix == ".css":
                text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
            for value in re.findall(r"font-weight\s*:\s*([^;}\"']+)", text, re.I):
                self.assertIn(
                    value.strip().lower(), {"400", "normal"},
                    f"{f.name}: font-weight {value}",
                )
            self.assertNotRegex(text, r"(?i)font-style\s*:\s*(italic|oblique)", f.name)
            self.assertNotRegex(text, r"(?i)text-transform\s*:\s*(uppercase|capitalize)", f.name)
            self.assertNotRegex(text, r"(?i)font-variant(-caps)?\s*:\s*(small-caps|all-small-caps)", f.name)
            self.assertNotRegex(text, r"(?i)\bbold\b|\bbolder\b", f.name)

    def test_no_bold_italic_markup_in_sections(self):
        for f in sorted((ROOT / "sections").glob("*.html")):
            self.assertNotRegex(read(f), r"(?i)<(b|strong|i|em)[\s>]", f.name)


class Identity(unittest.TestCase):
    def test_only_kit_colours(self):
        found = set()
        for raw in re.findall(r"#[0-9a-fA-F]{3,8}\b", theme_css()):
            h = raw.upper()
            if len(h) == 4:
                h = "#" + "".join(c * 2 for c in h[1:])
            found.add(h)
        self.assertEqual(sorted(found - KIT_COLOURS), [])

    def test_status_colours_are_not_allowed(self):
        self.assertEqual(KIT_COLOURS & FORBIDDEN_STATUS_COLOURS, set())

    def test_print_page_is_one_slide(self):
        css = theme_css()
        self.assertRegex(css, r"@page\s*\{[^}]*size:\s*1920px 1080px[^}]*margin:\s*0")

    def test_print_colour_adjust_exact(self):
        css = theme_css()
        self.assertIn("-webkit-print-color-adjust: exact", css)
        self.assertIn("print-color-adjust: exact", css)

    def test_no_colour_functions_in_theme(self):
        # rgb()/hsl() would bypass the hex token check.
        self.assertNotRegex(theme_css(), r"(?i)\b(rgba?|hsla?)\s*\(")

    def test_no_radius_or_shadow(self):
        for f in deck_files():
            text = read(f)
            if f.suffix == ".css":
                text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
            for value in re.findall(r"border-radius\s*:\s*([^;}\"']+)", text, re.I):
                self.assertIn(value.strip(), {"50%", "0"}, f"{f.name}: border-radius {value}")
            for value in re.findall(r"box-shadow\s*:\s*([^;}\"']+)", text, re.I):
                self.assertEqual(value.strip().lower(), "none", f"{f.name}: box-shadow {value}")
            for value in re.findall(r"text-shadow\s*:\s*([^;}\"']+)", text, re.I):
                self.assertEqual(value.strip().lower(), "none", f"{f.name}: text-shadow {value}")


class Vendor(unittest.TestCase):
    def listed(self):
        rows = {}
        for line in read(ROOT / "VENDOR.md").splitlines():
            m = re.match(r"^\|\s*`([^`]+)`\s*\|\s*([0-9a-f]{64})\s*\|\s*$", line)
            if m:
                rows[m.group(1)] = m.group(2)
        return rows

    def test_vendor_checksum_matches_vendor_md(self):
        rows = self.listed()
        self.assertTrue(rows, "VENDOR.md lists no files")
        for rel, expected in rows.items():
            path = ROOT / rel
            self.assertTrue(path.is_file(), f"missing: {rel}")
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(actual, expected, f"checksum mismatch: {rel}")

    def test_every_vendored_file_is_listed(self):
        rows = self.listed()
        on_disk = {
            p.relative_to(ROOT).as_posix()
            for d in ("vendor", "fonts")
            for p in (ROOT / d).rglob("*")
            if p.is_file()
        }
        self.assertTrue(on_disk, "nothing vendored")
        self.assertEqual(sorted(on_disk - set(rows)), [])


class Loader(unittest.TestCase):
    def test_build_output_is_gitignored(self):
        lines = {l.strip() for l in read(ROOT / ".gitignore").splitlines()}
        self.assertIn("dist/", lines)

    def manifest(self):
        text = read(INDEX)
        m = re.search(r"const\s+SECTIONS\s*=\s*\[(.*?)\]\s*;", text, flags=re.S)
        self.assertIsNotNone(m, "SECTIONS array not found in index.html")
        return re.findall(r"[\"'](sections/[^\"']+)[\"']", m.group(1))

    def test_sections_load_in_order(self):
        listed = self.manifest()
        self.assertTrue(listed)
        names = [Path(p).name for p in listed]
        for n in names:
            self.assertRegex(n, r"^\d{2}-[a-z0-9-]+\.html$")
        self.assertEqual(names, sorted(names), "SECTIONS not in NN order")
        for p in listed:
            self.assertTrue((ROOT / p).is_file(), f"missing section file: {p}")
        # Every committed section file must be registered.
        on_disk = {p.name for p in (ROOT / "sections").glob("*.html")}
        self.assertEqual(sorted(on_disk - set(names)), [])

    def test_loader_inlines_figures_before_reveal_starts(self):
        # Figure text needs the page's Inter, which an <img> cannot use.
        text = read(INDEX)
        self.assertRegex(text, r"/\^figures\\/\[a-z0-9-\]\+\\\.svg\$/")
        call = text.find("await inlineFigures(container)")
        self.assertGreater(call, 0, "inlineFigures is not awaited")
        self.assertLess(call, text.find("Reveal.initialize({"))

    def test_index_loads_vendored_scripts_and_theme(self):
        text = read(INDEX)
        for ref in (
            "vendor/reveal.js/dist/reveal.js",
            "vendor/reveal.js/plugin/notes/notes.js",
            "vendor/reveal.js/plugin/markdown/markdown.js",
            "theme/wcs.css",
        ):
            self.assertIn(ref, text)


# ---- Static build (dist/deck.html) -----------------------------------------
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(ROOT))


def load_build():
    import importlib
    return importlib.import_module("build")


def count_slides(html):
    """Leaf <section> elements (those without a nested <section>)."""
    text = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    count = 0
    stack = []
    for m in re.finditer(r"<(/?)section\b[^>]*>", text):
        if m.group(1):
            leaf = stack.pop()
            count += 1 if leaf else 0
        else:
            if stack:
                stack[-1] = False
            stack.append(True)
    return count


class StaticBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = load_build()
        cls.out_dir = tempfile.mkdtemp(prefix="deck-build-")
        cls.out = Path(cls.out_dir) / "deck.html"
        cls.build.write_deck(ROOT, cls.out)
        cls.html = cls.out.read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out_dir, ignore_errors=True)

    def test_default_output_path_is_dist(self):
        self.assertEqual(self.build.DEFAULT_OUTPUT, Path("dist") / "deck.html")

    def test_output_has_no_fetch_and_inits_synchronously(self):
        self.assertNotIn("fetch(", self.html)
        self.assertNotIn("async ", self.html)
        self.assertIn("Reveal.initialize", self.html)

    def test_output_has_no_external_references(self):
        pattern = re.compile(
            r"""(?:\bsrc|\bhref)\s*=\s*["']?\s*(?:https?:)?//"""
            r"""|url\(\s*["']?\s*(?:https?:)?//""",
            re.I,
        )
        self.assertIsNone(pattern.search(self.html))

    def test_output_paths_resolve_from_dist(self):
        for ref in (
            "../vendor/reveal.js/dist/reveal.js",
            "../vendor/reveal.js/plugin/notes/notes.js",
            "../vendor/reveal.js/plugin/markdown/markdown.js",
            "../theme/wcs.css",
        ):
            self.assertIn(ref, self.html)
            self.assertTrue((ROOT / "dist" / ref).resolve().is_file(), ref)

    def test_every_section_is_inlined_in_order(self):
        text = read(INDEX)
        names = re.findall(r"[\"'](sections/[^\"']+)[\"']",
                           re.search(r"const\s+SECTIONS\s*=\s*\[(.*?)\]\s*;", text, flags=re.S).group(1))
        positions = []
        expected = 0
        for name in names:
            section_html = read(ROOT / name)
            expected += count_slides(section_html)
            first = re.search(r"<h1>(.*?)</h1>", section_html, flags=re.S)
            probe = re.sub(r"<[^>]+>", "", first.group(1)).split(".")[0]
            positions.append(self.html.index(probe))
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(count_slides(self.html), expected)

    def test_output_language_matches_index(self):
        lang = HTML_LANG.search(read(INDEX))
        self.assertIsNotNone(lang, "index.html: <html lang> missing")
        out = HTML_LANG.search(self.html)
        self.assertIsNotNone(out, "dist page: <html lang> missing")
        self.assertEqual(out.group(1), lang.group(1))

    def test_section_count_and_chrome(self):
        n = count_slides(self.html)
        self.assertEqual(self.html.count('class="wcs-head"'), n)
        self.assertEqual(self.html.count('class="wcs-foot"'), n)
        self.assertIn("<span>01</span>", self.html)

    def test_section_text_is_not_confused_by_comments(self):
        html = self.build.assemble(
            "Footer", ["<!-- <section> in a comment --><section><h1>A</h1></section>"])
        self.assertEqual(count_slides(html), 1)
        self.assertEqual(html.count('class="wcs-head"'), 1)

    def test_slide_image_paths_are_rebased_to_dist(self):
        # Sections reference pictures relative to the repo root (index.html);
        # dist/deck.html sits one level below, so the build adds "../".
        html = self.build.assemble(
            "Footer",
            ['<section><h1>A</h1><img src="img/pipeline-flow.png" alt="x">'
             "<img src='img/runner-list.png' alt='y'></section>"])
        self.assertIn('src="../img/pipeline-flow.png"', html)
        self.assertIn("src='../img/runner-list.png'", html)
        self.assertNotIn('src="img/', html)
        # The page's own script and style paths are not touched twice.
        self.assertNotIn("../../", html)

    def test_output_images_resolve_from_dist(self):
        # Figures are inlined (next test); any other picture (img/) is
        # rebased to dist/ and must exist.
        for src in IMG_SRC.findall(" ".join(IMG_TAG.findall(self.html))):
            self.assertTrue(src.startswith("../"), f"image path not rebased: {src}")
            self.assertTrue((ROOT / "dist" / src).resolve().is_file(), f"missing: {src}")

    def test_figures_are_inlined_with_their_alt_text(self):
        self.assertNotRegex(self.html, r"""<img\b[^>]*\bsrc\s*=\s*["'](?:\.\./)?figures/""")
        figures = [(Path(s).stem, alt) for _, s, alt in section_images()
                   if s.startswith("figures/")]
        self.assertEqual(len(figures), len(EXPECTED_FIGURES))
        labels = re.findall(r'<svg role="img" aria-label="([^"]*)"', self.html)
        self.assertEqual(labels, [html_lib.escape(html_lib.unescape(alt), quote=True)
                                  for _, alt in figures])
        for stem, _ in figures:
            body = read(FIGURES_DIR / f"{stem}.svg").strip()[len("<svg"):]
            self.assertIn(body, self.html, f"figures/{stem}.svg not inlined unchanged")

    def test_inline_figures_uses_the_loader(self):
        svg = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><path d="M0 0"/></svg>\n')
        html = self.build.assemble(
            "Footer",
            ['<section><h1>A</h1><img src="figures/a-b.svg" alt="x &amp; &quot;y&quot;"></section>'],
            load_figure=lambda src: svg if src == "figures/a-b.svg" else "")
        self.assertIn('<svg role="img" aria-label="x &amp; &quot;y&quot;" '
                      'xmlns="http://www.w3.org/2000/svg"', html)
        self.assertNotIn("<img", html)
        self.assertNotIn("<?xml", html)
        with self.assertRaises(SystemExit):
            self.build.assemble("Footer", ['<section><img src="figures/a.svg" alt="x"></section>'],
                                load_figure=lambda src: "no picture here")

    def test_only_img_src_is_rebased(self):
        # Text in code blocks and speaker notes that merely looks like an
        # attribute stays as written; only <img src> is a path to rebase.
        html = self.build.assemble(
            "Footer",
            ['<section><h1>A</h1><pre><code>src="img/x.png"</code></pre>'
             '<img alt="z" src="img/z.png">'
             '<aside class="notes">src="img/y.png" and src=\'img/w.png\'</aside></section>'])
        self.assertIn('<code>src="img/x.png"</code>', html)
        self.assertIn('src="img/y.png" and src=\'img/w.png\'', html)
        self.assertIn('<img alt="z" src="../img/z.png">', html)

    def test_stack_parent_gets_no_chrome(self):
        html = self.build.assemble(
            "Footer", ["<section><section><h1>A</h1></section><section><h1>B</h1></section></section>"])
        self.assertEqual(html.count('class="wcs-head"'), 2)


def slides_block(page):
    """The markup inside <div class="slides"> of a built page."""
    start = page.index('<div class="slides">') + len('<div class="slides">')
    scripts = page.index("\n  <script", start)
    return page[start:page.rindex("\n    </div>\n  </div>", start, scripts)]


def without_scripts(page):
    return re.sub(r"<script\b[^>]*>.*?</script>", "", page, flags=re.S | re.I)


class StandaloneBuild(unittest.TestCase):
    """build.py --standalone: one HTML file without references to other files."""

    @classmethod
    def setUpClass(cls):
        cls.build = load_build()
        cls.out_dir = tempfile.mkdtemp(prefix="deck-standalone-")
        cls.out = Path(cls.out_dir) / "deck.html"
        cls.build.write_deck(ROOT, cls.out, standalone=True)
        cls.html = cls.out.read_text(encoding="utf-8")
        cls.styles = "\n".join(re.findall(r"<style>(.*?)</style>", cls.html, flags=re.S))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out_dir, ignore_errors=True)

    def test_default_output_path_is_dist(self):
        self.assertEqual(self.build.STANDALONE_OUTPUT, Path("dist") / "deck-standalone.html")

    def test_no_reference_to_another_file(self):
        markup = without_scripts(self.html)
        self.assertNotRegex(markup, r"<link\b")
        self.assertNotRegex(self.html, r"<script\b[^>]*\bsrc\s*=")
        self.assertNotRegex(markup, r"""\b(?:src|href)\s*=\s*["'](?!data:|#)""")
        for ref in re.findall(r"url\(\s*([^)]*)\)", self.styles):
            self.assertTrue(ref.strip("\"' ").startswith(("data:", "#")), f"url({ref[:60]})")

    def test_no_external_references(self):
        pattern = re.compile(
            r"""(?:\bsrc|\bhref)\s*=\s*["']?\s*(?:https?:)?//"""
            r"""|url\(\s*["']?\s*(?:https?:)?//"""
            r"""|@import""",
            re.I,
        )
        self.assertIsNone(pattern.search(without_scripts(self.html)))

    def test_theme_and_fonts_are_inlined(self):
        self.assertIn(read(THEME).split("@font-face", 1)[0], self.styles)
        fonts = re.findall(r"""url\(\s*["']?\.\./(fonts/[^"')]+)""", read(THEME))
        self.assertTrue(fonts, "theme/wcs.css loads no font")
        for rel in fonts:
            data = base64.b64encode((ROOT / rel).read_bytes()).decode("ascii")
            self.assertIn("data:font/woff2;base64," + data, self.styles, rel)

    def test_reveal_and_plugins_are_inlined(self):
        for rel in ("vendor/reveal.js/dist/reveal.js",
                    "vendor/reveal.js/plugin/notes/notes.js",
                    "vendor/reveal.js/plugin/markdown/markdown.js"):
            self.assertIn(read(ROOT / rel).replace("</script", "<\\/script"), self.html, rel)
        for rel in ("vendor/reveal.js/dist/reset.css", "vendor/reveal.js/dist/reveal.css"):
            self.assertIn(read(ROOT / rel), self.styles, rel)
        self.assertIn("Reveal.initialize", self.html)

    def test_same_slides_as_the_linked_build(self):
        # Screenshots become data URIs in the standalone page; the rest is equal.
        def same(page):
            return IMG_SRC.sub('src=""', slides_block(page))
        linked = self.build.build_html(ROOT)
        self.assertEqual(same(self.html), same(linked))
        self.assertEqual(count_slides(slides_block(self.html)), count_slides(linked))

    def test_missing_or_outside_file_fails_closed(self):
        for page in ('<link rel="stylesheet" href="../theme/missing.css">',
                     '<script src="../../outside.js"></script>',
                     '<img src="../img/missing.png" alt="x">'):
            with self.assertRaises(SystemExit, msg=page):
                self.build.make_standalone(page, ROOT)


# ---- Slide content (sections) -----------------------------------------------
import html as html_lib

# Figures: vectors drawn by figures/draw.py (icons from figures/icons/ as
# data URIs), committed as figures/NAME.svg and inlined into the slides.
FIGURES_DIR = ROOT / "figures"
ICONS_DIR = FIGURES_DIR / "icons"
EXPECTED_FIGURES = {
    "opentofu-flow",  # start of the day
    "iac-loop",       # block 1
    "pipeline-flow",  # block 6
    "runner-vm",      # close
}

# The language of the slide text and notes is the lang attribute of <html>
# in index.html. Each language has its own text rules; a language without
# rules fails the test instead of passing unchecked.
HTML_LANG = re.compile(
    r"<html\b[^>]*\blang\s*=\s*[\"']([A-Za-z]{2,3}(?:-[A-Za-z0-9]+)*)[\"']", re.I)
DECK_LANGUAGES = {"de", "en"}

# German left over in an English deck: umlauts and sharp s, and frequent
# German function words. Lower-case words are matched as written (German
# writes them in lower case inside a sentence); the capitalised forms cover
# sentence starts and the Sie-form address.
GERMAN_LETTERS = re.compile(r"[äöüÄÖÜß]")
GERMAN_WORDS = re.compile(
    r"\b(und|nicht|der|die|das|ist|mit|auf|wird|werden|sind|eine|einen|"
    r"Der|Die|Das|Sie|Ihr|Ihre|Ihren)\b")


def german_leftovers(text):
    return GERMAN_LETTERS.findall(text) + GERMAN_WORDS.findall(text)
IMG_TAG = re.compile(r"<img\b[^>]*>", re.I)
IMG_SRC = re.compile(r"""\bsrc\s*=\s*["']([^"']*)["']""", re.I)
IMG_ALT = re.compile(r"""\balt\s*=\s*["']([^"']*)["']""", re.I)

# Du-form pronouns. Lower-case "ihr" only: the capitalised "Ihr", "Ihre" is
# the Sie-form possessive. Sentence-initial "Ihr" (du-form plural) cannot be
# told apart by a pattern and is left to review.
DU_FORM_ANY_CASE = re.compile(
    r"\b(du|dich|dir|dein|deine|deinem|deinen|deiner|deines|"
    r"euch|euer|eure|eurem|euren|eurer|eures)\b",
    re.I,
)
DU_FORM_LOWER = re.compile(r"\bihr\b")

# The customer's name must not appear in any committed file of this repo, so
# the test stores only SHA-256 hashes of the lower-case name tokens (the name
# itself would otherwise sit in the repo, in this file).
DENY_TOKEN_SHA256 = {
    "4ddb6fb26b0402e3e68bb58270c9c82610ae6219e5c53afbb118e1dbc7315eb5",
    "405b7346add0db8bf54b442288f60379f87ed3ede2048aa747b8067f43aa8bd9",
}
# Internal host names and DNS labels. Every "wcs-" token must be one of the
# theme's own names; anything else (for example a VM or host name) fails.
WCS_TOKENS_ALLOWED = {
    "wcs-head", "wcs-foot", "wcs-dark", "wcs-cover",
    "wcs-gradient-dark", "wcs-gradient-sphere", "wcs-visual-identity",
}
INTERNAL_HOST = re.compile(r"swedencentral\.cloudapp|\.cloudapp\.azure\.com", re.I)
GUID = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
ALL_ZERO_GUID = "00000000-0000-0000-0000-000000000000"

# Gendern with special characters (WCS rule: none). Colon, asterisk,
# underscore and slash forms (Teilnehmer:in, Teilnehmer*innen, Teilnehmer_in,
# Teilnehmer/-in) and the binnen-I (TeilnehmerIn, TeilnehmerInnen).
GENDER_SPECIAL = re.compile(r"\w(?:[:*_]|/-?)(?:in|innen)\b", re.I)
GENDER_BINNEN_I = re.compile(r"[a-zäöüß](?:In|Innen)\b")
# Trainer notes live in the sibling repo course-internal (repos/ side by side).
TRAINER_DIR = ROOT.parent / "docs" / "trainer"


def gender_forms(text):
    return GENDER_SPECIAL.findall(text) + GENDER_BINNEN_I.findall(text)


def committed_sections():
    """The section files of the deck."""
    return sorted((ROOT / "sections").glob("*.html"))


def committed_text_files():
    """Deck files written by us that go into Git (no vendor, fonts, dist)."""
    files = [ROOT / n for n in (
        "index.html", "build.py", "export_pdf.py", "README.md", "VENDOR.md",
        ".gitignore", "figures/draw.py")]
    files += sorted((ROOT / "theme").glob("*.css"))
    files += sorted((ROOT / "tests").glob("*.py"))
    files += committed_sections()
    return [f for f in files if f.is_file()]


def leaf_sections(html):
    """Inner HTML of every leaf <section> (one per slide), comments removed."""
    text = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    leaves = []
    stack = []  # [start of inner html, is_leaf]
    for m in re.finditer(r"<(/?)section\b[^>]*>", text):
        if m.group(1):
            start, leaf = stack.pop()
            if leaf:
                leaves.append(text[start:m.start()])
        else:
            if stack:
                stack[-1][1] = False
            stack.append([m.end(), True])
    return leaves


def leaf_sections_with_tags(html):
    """(opening tag, inner HTML) of every leaf <section>, comments removed."""
    text = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    leaves = []
    stack = []  # [opening tag, start of inner html, is_leaf]
    for m in re.finditer(r"<(/?)section\b[^>]*>", text):
        if m.group(1):
            tag, start, leaf = stack.pop()
            if leaf:
                leaves.append((tag, text[start:m.start()]))
        else:
            if stack:
                stack[-1][2] = False
            stack.append([m.group(0), m.end(), True])
    return leaves


def visible_text(html):
    """Text of slides and notes: comments and tags removed, entities decoded."""
    text = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return html_lib.unescape(text)


class SlideContent(unittest.TestCase):
    def test_every_slide_has_notes(self):
        sections = committed_sections()
        self.assertTrue(sections)
        for f in sections:
            for i, slide in enumerate(leaf_sections(read(f)), start=1):
                notes = re.findall(
                    r"<aside\s+class=\"notes\"\s*>(.*?)</aside>", slide, flags=re.S)
                self.assertEqual(len(notes), 1, f"{f.name}, slide {i}: one notes block expected")
                self.assertTrue(visible_text(notes[0]).strip(),
                                f"{f.name}, slide {i}: notes are empty")

    def deck_language(self):
        m = HTML_LANG.search(read(INDEX))
        self.assertIsNotNone(m, "index.html: <html lang> missing")
        return m.group(1).split("-")[0].lower()

    def test_deck_language_has_rules(self):
        self.assertIn(self.deck_language(), DECK_LANGUAGES)

    def test_language_rules(self):
        # German decks address the audience in the Sie-form; English decks
        # must not contain German left over from the translation.
        lang = self.deck_language()
        sections = committed_sections()
        self.assertTrue(sections)
        for f in sections:
            text = visible_text(read(f))
            if lang == "de":
                found = DU_FORM_ANY_CASE.findall(text) + DU_FORM_LOWER.findall(text)
                self.assertEqual(found, [], f"{f.name}: du-form words")
            elif lang == "en":
                found = german_leftovers(text)
                self.assertEqual(found, [], f"{f.name}: German left in the English deck")
            else:
                self.fail(f"no text rules for deck language {lang!r}")

    def test_german_leftover_patterns(self):
        # Guard the patterns: they must catch German and let English and the
        # code in the slides pass.
        for sample in ("Der Plan wird gespeichert.", "Sie sind Maintainer.",
                       "Prüfung", "Größe", "plan mit Sperre", "Ihre Gruppe"):
            self.assertTrue(german_leftovers(sample), sample)
        for sample in ("The plan is saved.", "You are Maintainer.",
                       'azurerm_subnet.this["data"]', "for_each = var.subnets",
                       "Plan: 9 to add, 0 to change, 0 to destroy.",
                       "tofu init -migrate-state"):
            self.assertFalse(german_leftovers(sample), sample)

    def test_sie_form_patterns(self):
        # Guard the patterns themselves: they must catch du-form and let the
        # Sie-form possessive pass.
        self.assertTrue(DU_FORM_ANY_CASE.search("Hast du den Plan gelesen?"))
        self.assertTrue(DU_FORM_ANY_CASE.search("Deine Gruppe"))
        self.assertTrue(DU_FORM_LOWER.search("Habt ihr Fragen?"))
        self.assertFalse(DU_FORM_ANY_CASE.search("Ihre Gruppe, Ihr Token"))
        self.assertFalse(DU_FORM_LOWER.search("Ihre Gruppe, Ihr Token"))

    def test_no_gendering_in_sections(self):
        for f in committed_sections():
            found = gender_forms(visible_text(read(f)))
            self.assertEqual(found, [], f"{f.name}: gendering with special characters")

    def test_no_gendering_in_trainer_notes(self):
        if not TRAINER_DIR.is_dir():
            self.skipTest(f"trainer notes not found at {TRAINER_DIR} "
                          "(course-internal is not checked out next to course-slides)")
        notes = sorted(TRAINER_DIR.glob("*.md"))
        self.assertTrue(notes, f"no trainer notes in {TRAINER_DIR}")
        for f in notes:
            found = gender_forms(read(f))
            self.assertEqual(found, [], f"trainer/{f.name}: gendering with special characters")

    def test_gender_patterns(self):
        for sample in ("Teilnehmer:innen", "Teilnehmer*innen", "Teilnehmer_in",
                       "Teilnehmer/-in", "Teilnehmer/innen", "TeilnehmerIn",
                       "TeilnehmerInnen"):
            self.assertTrue(gender_forms(sample), sample)
        for sample in ("Teilnehmende", "Innenraum", "Ihre Gruppe", "for_each",
                       "OK: done", "for key, subnet in azurerm_subnet.this :"):
            self.assertFalse(gender_forms(sample), sample)

    def test_no_customer_or_internal_names(self):
        files = committed_text_files()
        self.assertTrue(files)
        for f in files:
            text = read(f)
            rel = f.relative_to(ROOT).as_posix()
            tokens = set(re.findall(r"[a-zäöüß0-9]+", text.lower()))
            hits = {t for t in tokens
                    if hashlib.sha256(t.encode("utf-8")).hexdigest() in DENY_TOKEN_SHA256}
            self.assertEqual(hits, set(), f"{rel}: customer name")
            wcs = set(re.findall(r"\bwcs-[a-z0-9-]+", text)) - WCS_TOKENS_ALLOWED
            self.assertEqual(wcs, set(), f"{rel}: internal wcs- name")
            self.assertIsNone(INTERNAL_HOST.search(text), f"{rel}: internal host name")
            guids = {g for g in GUID.findall(text) if g != ALL_ZERO_GUID}
            self.assertEqual(guids, set(), f"{rel}: GUID")

    def test_deny_list_patterns(self):
        # Samples are assembled at run time so that this file passes its own
        # scan above.
        guid = "-".join(["12345678", "abcd", "ef01", "2345", "6789abcdef01"])
        host = ".".join(["x", "swedencentral", "cloudapp", "azure", "com"])
        vm = "-".join(["wcs", "gitlab"])
        self.assertTrue(GUID.search("id " + guid))
        self.assertTrue(INTERNAL_HOST.search(host))
        self.assertIn(vm, set(re.findall(r"\bwcs-[a-z0-9-]+", "host " + vm))
                      - WCS_TOKENS_ALLOWED)


def section_images():
    """(section name, src, alt) of every <img> in the committed sections."""
    found = []
    for f in committed_sections():
        text = re.sub(r"<!--.*?-->", "", read(f), flags=re.S)
        for tag in IMG_TAG.findall(text):
            src = IMG_SRC.search(tag)
            alt = IMG_ALT.search(tag)
            found.append((f.name, src.group(1) if src else "",
                          alt.group(1) if alt else None))
    return found


# Colours a figure may use: the kit colours plus #F2F2F2, the light grey fill
# that the kit readme names for structure. Status colours stay out (they are
# not in KIT_COLOURS); the test also checks FORBIDDEN_STATUS_COLOURS directly.
FIGURE_COLOURS = KIT_COLOURS | {"#F2F2F2"}
SVG_HREF = re.compile(r"""\s(?:xlink:)?href\s*=\s*["']([^"']*)["']""", re.I)
SVG_COLOUR_ATTR = re.compile(
    r"""\b(?:fill|stroke|stop-color|flood-color|lighting-color|color)\s*=\s*["']([^"']*)["']""", re.I)
ICON_URI = re.compile(r"data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)")


def load_draw():
    """figures/draw.py as a module (figures/ is not a package)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("figures_draw", FIGURES_DIR / "draw.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def figure_markup(svg):
    """The figure's own markup, embedded data URIs cut to "data:"."""
    return re.sub(r"""data:[^"']*""", "data:", svg)


def figure_text(svg):
    """Visible text of an SVG: the content of its <text> elements."""
    parts = re.findall(r"<text\b[^>]*>(.*?)</text>", svg, flags=re.S)
    return " ".join(html_lib.unescape(re.sub(r"<[^>]+>", "", p)) for p in parts)


def unsafe_svg(svg):
    """Reasons why an SVG must not be inlined into the deck: scripts, event
    handlers, foreign content, entity tricks, references to other files."""
    problems = []
    markup = figure_markup(svg)
    tags = " ".join(re.findall(r"<[^>]+>", markup))
    for pattern, reason in (
        (r"<script\b", "script element"),
        (r"<foreignObject\b", "foreignObject element"),
        (r"<!ENTITY|<!DOCTYPE", "DTD or entity"),
        (r"@import", "CSS import"),
        (r"javascript:", "javascript: URL"),
    ):
        if re.search(pattern, svg, flags=re.I):
            problems.append(reason)
    if re.search(r"\son[a-z]+\s*=", tags, flags=re.I):
        problems.append("event handler attribute")
    for ref in SVG_HREF.findall(svg):
        if not (ref.startswith("#") or ICON_URI.fullmatch(ref)):
            problems.append("reference " + ref[:40])
    for ref in re.findall(r"url\(\s*([^)]*)\)", markup):
        if not ref.strip("\"' ").startswith("#"):
            problems.append("url(" + ref[:40] + ")")
    return problems


class Figures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.draw = load_draw()
        cls.svgs = {p.stem: read(p) for p in sorted(FIGURES_DIR.glob("*.svg"))}

    def test_images_come_only_from_figures_or_img(self):
        # Pictures are figures/NAME.svg (inlined by the loader and build.py)
        # or screenshots in img/; no data: URIs, no absolute or external paths.
        for name, src, alt in section_images():
            self.assertRegex(src, r"^(figures/[a-z0-9-]+\.svg|img/[a-z0-9-]+\.(png|svg))$",
                             f"{name}: image path {src!r}")
            self.assertTrue(alt and alt.strip(), f"{name}: {src} has no alt text")

    def test_generator_draws_exactly_the_expected_figures(self):
        self.assertEqual(set(self.draw.FIGURES), EXPECTED_FIGURES)
        self.assertEqual(set(self.svgs), EXPECTED_FIGURES, "figures/*.svg")

    def test_committed_figures_match_the_generator(self):
        for name in sorted(EXPECTED_FIGURES):
            self.assertEqual(self.svgs.get(name), self.draw.render(name),
                             f"figures/{name}.svg is out of date: python3 figures/draw.py {name}")

    def test_figures_are_safe_to_inline(self):
        # The SVG goes into the page as markup, so it must not carry anything
        # that runs or loads; the embedded icons are checked the same way.
        for name, svg in sorted(self.svgs.items()):
            self.assertEqual(unsafe_svg(svg), [], f"figures/{name}.svg")
            for data in ICON_URI.findall(svg):
                icon = base64.b64decode(data).decode("utf-8")
                self.assertEqual(unsafe_svg(icon), [], f"figures/{name}.svg: embedded icon")
        icons = sorted(ICONS_DIR.glob("*.svg"))
        self.assertTrue(icons, "no icons in figures/icons")
        for p in icons:
            self.assertEqual(unsafe_svg(read(p)), [], f"figures/icons/{p.name}")

    def test_unsafe_svg_patterns(self):
        # Guard the check itself: each sample must be caught, a plain figure
        # with a marker reference and an embedded icon must pass.
        icon = "data:image/svg+xml;base64," + base64.b64encode(b"<svg/>").decode("ascii")
        for sample in ('<svg><script>x()</script></svg>',
                       '<svg><foreignObject></foreignObject></svg>',
                       '<svg onload="x()"></svg>',
                       '<svg><rect onclick = "x()"/></svg>',
                       '<svg><image href="https://example.org/a.svg"/></svg>',
                       '<svg><image xlink:href="icons/a.svg"/></svg>',
                       '<svg><use href="other.svg#a"/></svg>',
                       '<svg><rect fill="url(other.svg#g)"/></svg>',
                       '<svg><style>@import "x.css";</style></svg>',
                       '<!DOCTYPE svg [<!ENTITY x "y">]><svg/>',
                       '<svg><a href="javascript:x()"/></svg>'):
            self.assertTrue(unsafe_svg(sample), sample)
        ok = ('<svg><defs><marker id="f-arrow"/></defs><path marker-end="url(#f-arrow)"/>'
              '<image href="%s"/><text>one = "on"</text></svg>' % icon)
        self.assertEqual(unsafe_svg(ok), [])

    def test_embedded_icons_come_from_the_icons_folder(self):
        icons = {p.read_bytes() for p in ICONS_DIR.glob("*.svg")}
        for name, svg in sorted(self.svgs.items()):
            for ref in SVG_HREF.findall(svg):
                if ref.startswith("#"):
                    continue
                m = ICON_URI.fullmatch(ref)
                self.assertIsNotNone(m, f"figures/{name}.svg: reference {ref[:40]}")
                self.assertIn(base64.b64decode(m.group(1)), icons,
                              f"figures/{name}.svg: icon not in figures/icons")

    def test_figure_colours_follow_the_kit(self):
        self.assertEqual({c.upper() for c in self.draw.PALETTE} - FIGURE_COLOURS, set(),
                         "draw.py PALETTE")
        for name, svg in sorted(self.svgs.items()):
            markup = figure_markup(svg)
            self.assertNotRegex(markup, r"\b(?:rgba?|hsla?)\(", f"figures/{name}.svg")
            values = SVG_COLOUR_ATTR.findall(markup)
            values += re.findall(r"(?:fill|stroke|color)\s*:\s*([^;\"']+)", markup)
            colours = {v.strip().upper() for v in values} - {"NONE"}
            self.assertEqual(colours - FIGURE_COLOURS, set(), f"figures/{name}.svg: colours")
            self.assertEqual(colours & FORBIDDEN_STATUS_COLOURS, set(), f"figures/{name}.svg")

    def test_figure_type_is_inter_regular(self):
        for name, svg in sorted(self.svgs.items()):
            markup = figure_markup(svg)
            root = re.match(r"<svg\b[^>]*>", markup)
            self.assertIsNotNone(root, f"figures/{name}.svg: no <svg> root")
            self.assertRegex(root.group(0), r'font-family="Inter,', f"figures/{name}.svg")
            self.assertNotRegex(markup, r"font-weight|font-style|text-transform|font-variant",
                                f"figures/{name}.svg")
            families = set(re.findall(r'font-family="([^"]*)"', markup))
            for family in families:
                self.assertIn(family, (self.draw.SANS, self.draw.MONO), f"figures/{name}.svg")

    def test_figure_text_is_at_least_20px(self):
        # The figure is shown at about its own size (1664 px wide on 1920);
        # 20 px is the smallest text the deck uses.
        for name, svg in sorted(self.svgs.items()):
            texts = re.findall(r"<text\b[^>]*>", svg)
            self.assertTrue(texts, f"figures/{name}.svg has no text")
            for tag in texts:
                size = re.search(r'font-size="([\d.]+)"', tag)
                self.assertIsNotNone(size, f"figures/{name}.svg: text without font-size")
                self.assertGreaterEqual(float(size.group(1)), 20, f"figures/{name}.svg: {tag}")

    def test_figure_ids_carry_the_figure_name(self):
        # All figures end up in one document: IDs must not collide.
        for name, svg in sorted(self.svgs.items()):
            markup = figure_markup(svg)
            ids = re.findall(r'\bid="([^"]+)"', markup)
            self.assertEqual(len(ids), len(set(ids)), f"figures/{name}.svg: duplicate id")
            for i in ids:
                self.assertTrue(i.startswith(name + "-"), f"figures/{name}.svg: id {i}")
            for ref in re.findall(r"url\(#([^)]+)\)", markup):
                self.assertIn(ref, ids, f"figures/{name}.svg: url(#{ref})")

    def test_figure_text_language(self):
        lang = HTML_LANG.search(read(INDEX)).group(1).split("-")[0].lower()
        for name, svg in sorted(self.svgs.items()):
            text = figure_text(svg)
            if lang == "en":
                self.assertEqual(german_leftovers(text), [], f"figures/{name}.svg: German text")
            elif lang == "de":
                found = DU_FORM_ANY_CASE.findall(text) + DU_FORM_LOWER.findall(text)
                self.assertEqual(found, [], f"figures/{name}.svg: du-form words")
            else:
                self.fail(f"no text rules for deck language {lang!r}")

    def test_figure_slides_use_figure_slide_layout(self):
        # A figure needs the figure-slide variant (smaller headline, less top
        # space) to get about 700 px of height; theme/wcs.css defines it for
        # the <img> in the sections and the inlined <svg>.
        css = theme_css()
        self.assertRegex(css, r"section\.figure-slide\s*>\s*h1\s*\{[^}]*font-size:\s*44px")
        self.assertRegex(css, r"section\.figure-slide\s+\.figure\s+img\s*,[^{]*"
                              r"section\.figure-slide\s+\.figure\s+svg\s*\{[^}]*max-height:\s*7\d\dpx")
        found = 0
        for f in committed_sections():
            for open_tag, inner in leaf_sections_with_tags(read(f)):
                if re.search(r'<img\b[^>]*\bsrc\s*=\s*["\']figures/', inner):
                    found += 1
                    self.assertRegex(open_tag, r'class="[^"]*\bfigure-slide\b',
                                     f"{f.name}: figure slide without class figure-slide")
        self.assertGreaterEqual(found, len(EXPECTED_FIGURES))

    def test_every_figure_is_embedded_once(self):
        embedded = [Path(s).stem for _, s, _ in section_images() if s.startswith("figures/")]
        self.assertEqual(sorted(embedded), sorted(EXPECTED_FIGURES))


@unittest.skipUnless(os.environ.get("DECK_PDF_CHECK") == "1",
                     "opt-in: DECK_PDF_CHECK=1 runs headless Chrome")
class PdfExport(unittest.TestCase):
    def test_pdf_page_count_equals_slide_count(self):
        import importlib
        export_pdf = importlib.import_module("export_pdf")
        chrome = export_pdf.find_chrome()
        if chrome is None:
            self.skipTest("no Chrome or Chromium found (set CHROME_BIN)")
        build = load_build()
        tmp = Path(tempfile.mkdtemp(prefix="deck-pdf-"))
        try:
            deck = build.write_deck(ROOT)
            pdf = tmp / "deck.pdf"
            export_pdf.export(deck, pdf, chrome, str(tmp / "profile"))
            data = pdf.read_bytes()
            pages = len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", data))
            self.assertEqual(pages, count_slides(read(deck)))
            # One slide per page, 1920x1080 CSS px = 1440x810 pt, no margins.
            boxes = re.findall(rb"/MediaBox\s*\[\s*0\s+0\s+(\d+)\s+(\d+)\s*\]", data)
            self.assertEqual(set(boxes), {(b"1440", b"810")})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
