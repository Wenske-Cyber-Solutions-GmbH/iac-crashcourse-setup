"""Checks on the slide content: the section list, the slide count per
section, the exercise slides (folder, steps), the core terms before each
exercise, the wording, the screenshots and the rules on sensitive content.
test_deck.py covers the build, the theme, the loader and the figures.

Stdlib only. Run from the repo root:
    python3 -m unittest discover -s tests -v
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
import build  # noqa: E402

INDEX = ROOT / "index.html"
SECTIONS = ROOT / "sections"

# Section file -> number of slides. Change together with the sections.
SLIDE_COUNTS = {
    "sections/00-start.html": 6,
    "sections/01-concepts.html": 4,
    "sections/01-workflow.html": 5,
    "sections/02-azure.html": 8,
    "sections/03-for-each.html": 5,
    "sections/04-plans.html": 7,
    "sections/05-state-demo.html": 3,
    "sections/06-modules.html": 5,
    "sections/07-merge-request.html": 8,
    "sections/08-close.html": 6,
}

# Exercise number -> folder in the course-labs repo named on its slides.
EXERCISE_FOLDERS = {
    1: "basics/01-workflow",
    2: "basics/02-first-resources",
    3: "basics/03-for-each",
    4: "basics/04-reading-plans",
    5: "basics/05-module",
}

# The deck language is the lang attribute of <html> in index.html (as for
# build.py). Every wording check below has its expectations per language; a
# language without an entry fails the tests instead of passing unchecked.
LANGUAGES = {
    "en": {
        # Exercise number -> terms that need a visible definition (a row with
        # a title and a text) on a slide before the overview slide.
        "terms_before": {
            1: ["Resource", "State", "Plan", "Output"],
            2: ["Provider", "Data source", "Module", "Variable"],
            3: ["Map", "<code>for_each</code>"],
            5: ["Root module", "Child module"],
        },
        # The merge request is a trainer demo since 2026-12-03 (it was
        # Exercise 6). Headline of its first demo slide -> terms defined on a
        # slide before it.
        "terms_before_demo": {
            "The demo adds the tag purpose.": ["Stack", "Merge request", "Pipeline", "Job", "Runner"],
        },
        # Head of the result column in a step table.
        "result_head": "Result",
        # The old exercise number of the merge request.
        "exercise_6": ["Exercise 6"],
        # Words that address the audience; not allowed in visible slide text.
        "address": r"(?i)\b(you|your|yours)\b",
    },
    "de": {
        "terms_before": {
            1: ["Ressource", "State", "Plan", "Output"],
            2: ["Provider", "Data Source", "Modul", "Variable"],
            3: ["Map", "<code>for_each</code>"],
            5: ["Root-Modul", "Child-Modul"],
        },
        "terms_before_demo": {
            "Die Demo ergänzt den Tag purpose.": ["Stack", "Merge Request", "Pipeline", "Job", "Runner"],
        },
        "result_head": "Ergebnis",
        "exercise_6": ["Übung 6", "Exercise 6"],
        # Sie-form (capitalised, any position: on a slide even a
        # sentence-initial "Sie" meaning "they" is rephrased), du-form in any
        # case, and English "you" left over from the translation.
        "address": (r"\b(Sie|Ihr|Ihre|Ihrem|Ihren|Ihrer|Ihres|Ihnen)\b"
                    r"|(?i:\b(du|dich|dir|dein|deine|deinem|deinen|deiner|deines|"
                    r"euch|euer|eure|eurem|euren|eurer|eures|you|your|yours)\b)"),
    },
}

# Exercise number -> commands that need a row in the command table
# (command | what it does | last line) before the overview slide.
COMMANDS_BEFORE = {
    1: ["tofu init", "tofu fmt", "tofu validate", "tofu plan", "tofu apply", "tofu destroy"],
}


def read(path):
    return path.read_text(encoding="utf-8")


def deck_language():
    return build.read_index_lang(read(INDEX)).split("-")[0].lower()


def rules():
    """Wording expectations of the deck language (fail closed)."""
    lang = deck_language()
    if lang not in LANGUAGES:
        raise AssertionError(f"no wording rules for deck language {lang!r}")
    return LANGUAGES[lang]


def section_names():
    names, _, _ = build.read_index_settings(read(INDEX))
    return names


def slides():
    """[(section file, slide markup)] in deck order."""
    out = []
    for name in section_names():
        for block in re.findall(r"<section\b.*?</section>", read(ROOT / name), flags=re.S):
            out.append((name, block))
    return out


def headline(slide):
    m = re.search(r"<h1>(.*?)</h1>", slide, flags=re.S)
    return re.sub(r"<[^>]+>", "", m.group(1)) if m else ""


def visible(slide):
    """Slide markup without speaker notes and comments."""
    text = re.sub(r"<aside class=\"notes\">.*?</aside>", "", slide, flags=re.S)
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


def overview_index(number):
    """Position of the overview slide of exercise N: <section data-exercise="N">."""
    found = [i for i, (_, slide) in enumerate(slides())
             if re.match(r'<section\b[^>]*\bdata-exercise="%d"' % number, slide)]
    if len(found) != 1:
        raise AssertionError(f"expected one overview slide for Exercise {number}, found {len(found)}")
    return found[0]


def visible_text(slide):
    """What the audience reads: no notes, comments, code blocks or tag attributes."""
    text = re.sub(r"<pre\b.*?</pre>", " ", visible(slide), flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", text).split())


def deck_files():
    files = [INDEX, ROOT / "theme" / "wcs.css", ROOT / "build.py"]
    files += sorted(SECTIONS.glob("*.html"))
    return files


class Structure(unittest.TestCase):
    def test_sections_and_slide_counts(self):
        self.assertEqual(section_names(), list(SLIDE_COUNTS))
        for name, expected in SLIDE_COUNTS.items():
            with self.subTest(section=name):
                count = len(re.findall(r"<section\b", read(ROOT / name)))
                self.assertEqual(count, expected)

    def test_build_assembles_every_slide(self):
        page = build.build_html(ROOT)
        self.assertEqual(page.count("<aside class=\"notes\">"), sum(SLIDE_COUNTS.values()))

    def test_every_slide_has_a_headline_and_notes(self):
        for name, slide in slides():
            with self.subTest(section=name, slide=headline(slide)[:40]):
                self.assertTrue(headline(slide), "headline missing")
                self.assertRegex(slide, r"<aside class=\"notes\">\s*\S")


class Exercises(unittest.TestCase):
    def test_overview_names_the_folder(self):
        for number, folder in EXERCISE_FOLDERS.items():
            with self.subTest(exercise=number):
                _, slide = slides()[overview_index(number)]
                self.assertIn(folder, visible(slide))

    def test_exercises_come_in_order(self):
        positions = [overview_index(n) for n in sorted(EXERCISE_FOLDERS)]
        self.assertEqual(positions, sorted(positions))

    def test_step_tables_name_where_the_steps_run(self):
        tables = 0
        for name, slide in slides():
            pattern = (r'<div class="head">In (.*?)</div><div class="head">'
                       + re.escape(rules()["result_head"]) + r'</div>')
            for head in re.findall(pattern, slide):
                tables += 1
                with self.subTest(section=name, head=head):
                    self.assertIn("basics/0", head)
                    # The commands of an exercise run in its subfolder start.
                    self.assertIn("/start</code>", head)
        # Exercise 1: 2, Exercise 2: 3, Exercises 3 and 5: 2 each.
        self.assertEqual(tables, 9)

    def test_step_numbers_are_readme_numbers(self):
        # A step number is a README step or a range of them, such as 2–4.
        # The numbers rise from row to row within an exercise.
        for name, slide in slides():
            if 'class="head">In ' not in slide:
                continue
            numbers = re.findall(r'<div class="n">(.*?)</div>', slide)
            with self.subTest(section=name, slide=headline(slide)[:40]):
                self.assertTrue(numbers)
                last = 0
                for number in numbers:
                    self.assertRegex(number, r"^\d+(–\d+)?$")
                    first, _, end = number.partition("–")
                    self.assertGreater(int(first), last)
                    if end:
                        self.assertGreater(int(end), int(first))
                    last = int(end or first)

    def test_merge_request_is_a_demo_not_an_exercise(self):
        for name, slide in slides():
            with self.subTest(section=name, slide=headline(slide)[:40]):
                for label in rules()["exercise_6"]:
                    self.assertNotIn(label, visible(slide))
                self.assertNotIn("06-merge-request", visible(slide))

    def test_commands_are_defined_before_their_exercise(self):
        deck = slides()
        for number, commands in COMMANDS_BEFORE.items():
            before = "".join(visible(s) for _, s in deck[:overview_index(number)])
            for command in commands:
                with self.subTest(exercise=number, command=command):
                    pattern = (r'<div class="do"><code>' + re.escape(command)
                               + r'</code></div>\s*<div>\S[^<]*</div>\s*<div class="see"><code>\S')
                    self.assertRegex(before, pattern)

    def assert_terms_defined(self, before, terms, label):
        for term in terms:
            with self.subTest(before=label, term=term):
                pattern = (r'<div class="title">(?:<span class="mark">\d</span>)?'
                           + re.escape(term) + r'</div>\s*<div class="text">\S')
                self.assertRegex(before, pattern)

    def test_core_terms_are_defined_before_their_exercise(self):
        deck = slides()
        for number, terms in rules()["terms_before"].items():
            before = "".join(visible(s) for _, s in deck[:overview_index(number)])
            self.assert_terms_defined(before, terms, f"Exercise {number}")

    def test_core_terms_are_defined_before_the_gitlab_demo(self):
        deck = slides()
        for title, terms in rules()["terms_before_demo"].items():
            found = [i for i, (_, s) in enumerate(deck) if headline(s) == title]
            self.assertEqual(len(found), 1, title)
            before = "".join(visible(s) for _, s in deck[:found[0]])
            self.assert_terms_defined(before, terms, title)

    def test_backend_is_defined_with_the_state_in_gitlab(self):
        close = read(SECTIONS / "08-close.html")
        self.assertRegex(visible(close), r'<div class="title">Backend</div>\s*<div class="text">\S')


class Wording(unittest.TestCase):
    """Feedback of 2026-12-03: plain one-sentence headlines, no addressing
    the audience, no timetable."""

    def test_deck_language_has_wording_rules(self):
        self.assertIn(deck_language(), LANGUAGES)

    def test_address_patterns(self):
        # Guard the patterns: they must catch an address and let plain
        # statements pass.
        caught = {
            "en": ["You create an NSG.", "Check your plan."],
            "de": ["Sie legen eine NSG an.", "Prüfen Sie Ihren Plan.", "Ihnen fehlt nichts.",
                   "Du legst eine NSG an.", "Prüf deinen Plan.", "You create an NSG."],
        }
        passed = {
            "en": ["The plan is saved.", "Only apply and destroy change resources."],
            "de": ["Der Plan wird gespeichert.", "Die Ressource bleibt bestehen.",
                   "Die Demo zeigt Geheimnisse im State."],
        }
        for lang, rule in LANGUAGES.items():
            for sample in caught[lang]:
                self.assertRegex(sample, rule["address"], f"{lang}: {sample}")
            for sample in passed[lang]:
                self.assertNotRegex(sample, rule["address"], f"{lang}: {sample}")

    def test_headlines_have_no_kicker(self):
        for name, slide in slides():
            with self.subTest(section=name, slide=headline(slide)[:40]):
                h = re.search(r"<h1>(.*?)</h1>", slide, flags=re.S).group(1)
                self.assertNotIn('class="muted"', h)

    def test_slides_do_not_address_the_audience(self):
        for name, slide in slides():
            with self.subTest(section=name, slide=headline(slide)[:40]):
                self.assertNotRegex(visible_text(slide), rules()["address"])

    def test_no_timetable(self):
        for name, slide in slides():
            with self.subTest(section=name, slide=headline(slide)[:40]):
                self.assertNotRegex(visible_text(slide), r"\b(09|1[0-6]):[0-5]\d\b")


class Images(unittest.TestCase):
    def test_images_exist_and_are_png(self):
        referenced = set()
        for name, slide in slides():
            for src in re.findall(r'<img src="([^"]+)"', slide):
                if src.startswith("figures/"):
                    continue
                with self.subTest(section=name, src=src):
                    self.assertTrue(src.startswith("img/"), src)
                    self.assertTrue(src.endswith(".png"), src)
                    self.assertTrue((ROOT / src).is_file(), src)
                    self.assertTrue((ROOT / src).read_bytes().startswith(b"\x89PNG"))
                referenced.add(src)
        on_disk = {"img/" + p.name for p in (ROOT / "img").iterdir() if not p.name.startswith(".")}
        self.assertEqual(on_disk, referenced, "unused or missing files in img")

    def test_every_image_has_alt_text(self):
        for name, slide in slides():
            for tag in re.findall(r"<img\b[^>]*>", slide):
                with self.subTest(section=name, tag=tag[:60]):
                    self.assertRegex(tag, r'alt="[^"]{20,}"')


class SensitiveContent(unittest.TestCase):
    """The deck is shown to customers: no IDs, tokens, names or host names."""

    def test_no_guids(self):
        guid = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
        for path in deck_files():
            with self.subTest(file=path.name):
                self.assertIsNone(guid.search(read(path)))

    def test_no_urls_tokens_or_test_accounts(self):
        forbidden = re.compile(r"https?://|correlation_id|token=|eyJ|Testteilnehmer", re.I)
        for path in deck_files():
            with self.subTest(file=path.name):
                self.assertIsNone(forbidden.search(read(path)))

    def test_slides_say_exercise_not_lab(self):
        for name, slide in slides():
            with self.subTest(section=name, slide=headline(slide)[:40]):
                self.assertNotRegex(visible(slide), r"\bLab \d")



if __name__ == "__main__":
    unittest.main()
