"""Cross-checks of the lab READMEs, slides and trainer notes."""

import hashlib
import html as html_lib
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPOS = Path(__file__).resolve().parents[2]
# Slides and trainer notes live in the course folder, not in the setup folder.
HAS_SLIDES = (REPOS.parent / "slides" / "index.html").is_file()
needs_slides = unittest.skipUnless(HAS_SLIDES, "slides and trainer notes are not in this folder")
LABS = REPOS.parent / "exercises"
SECTIONS = REPOS.parent / "slides" / "sections"
INDEX = REPOS.parent / "slides" / "index.html"
TRAINER = REPOS.parent / "docs" / "trainer"
INFRA_COURSE_README = REPOS / "azure-infra-course" / "README.md"
SETUP_GUIDE = LABS / "setup" / "README.md"
CHECK_SH = LABS / "setup" / "check.sh"
CHECK_PS1 = LABS / "setup" / "check.ps1"

SKIP_DIRS = {".git", ".terraform", "__pycache__"}
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip", ".woff",
                   ".woff2", ".ttf", ".ico"}


def read(path):
    return path.read_text(encoding="utf-8")


def rel(path):
    return path.relative_to(REPOS.parent).as_posix()


def lab_files(suffixes=None):
    """Text files of course-labs, without Git data and provider caches."""
    found = []
    for dirpath, dirnames, filenames in os.walk(LABS):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if path.suffix.lower() in BINARY_SUFFIXES or name == ".DS_Store":
                continue
            if suffixes is not None and path.suffix not in suffixes:
                continue
            found.append(path)
    return found


def committed_sections():
    """Slide sections that go into Git (not the local title or appendix)."""
    return [p for p in sorted(SECTIONS.glob("*.html"))
            if ".local." not in p.name and not p.name.startswith("99-")]


def trainer_notes():
    return sorted(TRAINER.glob("*.md"))


def visible_text(html):
    """Slide text and notes: comments and tags removed, entities decoded."""
    text = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return html_lib.unescape(text)


# ---- Commands -----------------------------------------------------------------

VAR_FILE_EQUALS = re.compile(r"-var-file=")
# PowerShell splits -flag=value at the first dot in the value.
FLAG_VALUE_WITH_DOT = re.compile(r"(?<![\w-])-[a-z][a-z-]*=[^\s`'\"<>]*\.[A-Za-z0-9]")
TOFU_COMMAND = re.compile(r"\btofu (plan|apply|destroy)\b([^`\n]*)")
# Files exempt from the command-form check; add one only with a guard below.
VAR_FILE_EXCLUDED = set()
# The pipeline's own plan command runs on Linux, nobody types it in PowerShell.
PIPELINE_PLAN = "-out=plan.tfplan"


def bare_tofu_commands(text):
    """(line, command) of plan/apply/destroy without -var-file, skipping negated mentions."""
    found = []
    for no, line in enumerate(text.splitlines(), 1):
        for m in TOFU_COMMAND.finditer(line):
            if "-var-file " in m.group(2):
                continue
            if re.search(r"\b(no|not|never)\b", line[max(0, m.start() - 20):m.start()]):
                continue
            found.append((no, m.group(0).strip()))
    return found


class CommandForm(unittest.TestCase):
    def test_no_var_file_with_equals_sign(self):
        files = lab_files({".md"}) + committed_sections() + trainer_notes()
        files = [f for f in files if f not in VAR_FILE_EXCLUDED]
        self.assertTrue(files)
        offenders = []
        for f in files:
            for no, line in enumerate(read(f).splitlines(), 1):
                line = line.replace(PIPELINE_PLAN, "")
                if VAR_FILE_EQUALS.search(line) or FLAG_VALUE_WITH_DOT.search(line):
                    offenders.append(f"{rel(f)}:{no}")
        self.assertEqual(offenders, [])

    def test_flag_pattern(self):
        self.assertTrue(FLAG_VALUE_WITH_DOT.search(
            "tofu plan -generate-config-out=generated.tf"))
        self.assertFalse(FLAG_VALUE_WITH_DOT.search(
            "tofu plan -generate-config-out generated.tf"))
        self.assertFalse(FLAG_VALUE_WITH_DOT.search("plant deshalb mit -lock=false. Die"))
        self.assertFalse(FLAG_VALUE_WITH_DOT.search("tofu init -backend=false"))

    def test_runbook_exclusion_is_still_needed(self):
        for f in VAR_FILE_EXCLUDED:
            self.assertTrue(VAR_FILE_EQUALS.search(read(f)),
                            f"{rel(f)} is clean now: remove it from VAR_FILE_EXCLUDED")

    def test_var_file_pattern(self):
        self.assertTrue(VAR_FILE_EQUALS.search("tofu plan -var-file=lab1.local.tfvars"))
        self.assertFalse(VAR_FILE_EQUALS.search("tofu plan -var-file lab1.local.tfvars"))

    def test_setup_guide_names_the_powershell_reason(self):
        text = read(SETUP_GUIDE)
        for needle in ("PowerShell", "Too many command line arguments",
                       "-var-file lab1.local.tfvars"):
            self.assertTrue(needle in text, f"setup guide lacks {needle!r}")

    def test_lab_commands_carry_their_variable_files(self):
        files = sorted(LABS.glob("extra/0[1-4]-*/README.md"))
        self.assertEqual(len(files), 4)
        offenders = []
        for f in files:
            for no, cmd in bare_tofu_commands(read(f)):
                offenders.append(f"{rel(f)}:{no}: {cmd}")
        self.assertEqual(offenders, [])

    def test_bare_command_pattern(self):
        self.assertTrue(bare_tofu_commands("Then run `tofu plan`."))
        self.assertTrue(bare_tofu_commands("4. `tofu apply` im Terminal 1"))
        self.assertFalse(bare_tofu_commands(
            "`tofu plan -var-file lab3.local.tfvars -var-file nonprod.tfvars`"))
        self.assertFalse(bare_tofu_commands("Run **no** `tofu destroy`."))


# ---- Names, hosts, GUIDs, gendering -------------------------------------------

# Denied names, stored only as SHA-256 of the lower-case token.
DENY_TOKEN_SHA256 = {
    "4ddb6fb26b0402e3e68bb58270c9c82610ae6219e5c53afbb118e1dbc7315eb5",
    "405b7346add0db8bf54b442288f60379f87ed3ede2048aa747b8067f43aa8bd9",
    "9f6477c0280821aad312a13b633a61dd8371f5d35b1c5a5012339eadc2ed84fb",
}
INTERNAL_HOST = re.compile(r"swedencentral\.cloudapp|\.cloudapp\.azure\.com", re.I)
# Host names are written in lower case; a company name in prose is no host.
WCS_TOKEN = re.compile(r"\bwcs-[a-z0-9-]+")
# Guard against company-prefixed host names in participant text.
WCS_TOKENS_ALLOWED = set()
GUID = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
EMAIL_DOMAINS_ALLOWED = re.compile(r"(?i)^(?:[\w-]+\.)*example\.(com|org|net)$|\.invalid$")
# Capitalised words only, so code names like sign_in don't match.
GENDER_SPECIAL = re.compile(r"\b[A-ZÄÖÜ][a-zäöüß]+(?:[:*_]|/-?)(?:in|innen)\b")
GENDER_BINNEN_I = re.compile(r"\b[A-ZÄÖÜ][a-zäöüß]+(?:In|Innen)\b")


def is_placeholder_guid(guid):
    """All-zero GUID or one hex digit repeated (11111111-1111-...)."""
    return len(set(guid.replace("-", "").lower())) == 1


def scan_problems(text):
    """Problems of one text as short labels, never the matched value."""
    problems = []
    tokens = set(re.findall(r"[a-zäöüß0-9]+", text.lower()))
    if any(hashlib.sha256(t.encode("utf-8")).hexdigest() in DENY_TOKEN_SHA256
           for t in tokens):
        problems.append("customer or host name")
    if INTERNAL_HOST.search(text):
        problems.append("internal host name")
    wcs = {t.lower().rstrip("-") for t in WCS_TOKEN.findall(text)} - WCS_TOKENS_ALLOWED
    if wcs:
        problems.append("wcs- name")
    if any(not is_placeholder_guid(g) for g in GUID.findall(text)):
        problems.append("GUID")
    if any(not EMAIL_DOMAINS_ALLOWED.search(d) for d in EMAIL.findall(text)):
        problems.append("e-mail address")
    if GENDER_SPECIAL.findall(text) + GENDER_BINNEN_I.findall(text):
        problems.append("gendering with special characters")
    return problems


class NameScan(unittest.TestCase):
    def test_labs_and_trainer_notes_are_clean(self):
        files = lab_files() + trainer_notes()
        self.assertGreater(len(files), 50)
        offenders = {}
        for f in files:
            problems = scan_problems(read(f))
            if problems:
                offenders[rel(f)] = problems
        self.assertEqual(offenders, {})

    def test_scan_patterns(self):
        # Samples are assembled at run time so this file passes its own scan.
        guid = "-".join(["12345678", "abcd", "ef01", "2345", "6789abcdef01"])
        host = ".".join(["x", "swedencentral", "cloudapp", "azure", "com"])
        self.assertEqual(scan_problems("id " + guid), ["GUID"])
        self.assertEqual(scan_problems("id " + "-".join(["0" * 8, "0" * 4, "0" * 4,
                                                          "0" * 4, "0" * 12])), [])
        self.assertEqual(scan_problems(host), ["internal host name"])
        self.assertEqual(scan_problems("ssh " + "-".join(["wcs", "gitlab"])), ["wcs- name"])
        self.assertEqual(scan_problems('mktemp -d "/tmp/course-check.XXXXXX"'), [])
        self.assertEqual(scan_problems("mail " + "a" + "@" + "corp.de"), ["e-mail address"])
        self.assertEqual(scan_problems("mail " + "a" + "@" + "example.com"), [])
        self.assertEqual(scan_problems("Teilnehmer" + ":innen"), [
            "gendering with special characters"])
        for sample in ("Teilnehmer" + "_innen", "Teilnehmer" + "/-in", "Teilnehmer" + "Innen"):
            self.assertEqual(scan_problems(sample), ["gendering with special characters"], sample)
        self.assertEqual(scan_problems("Teilnehmende, Innenraum, for_each, naming_peering_in, "
                                       "/users/sign_in, im Firmennetz"), [])


# ---- moved blocks of Labs 3 and 4 ---------------------------------------------

LAB_DIRS = {
    "02": "extra/02-spoke-network",
    "03": "extra/03-state-in-gitlab",
    "04": "extra/04-spoke-module",
}
BLOCK_HEAD = re.compile(
    r'^(resource|data|module|moved|variable)\b\s*((?:"[^"]*"\s*)*)\{', re.M)


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"(?m)(#|//).*$", "", text)


def top_level_blocks(text):
    """(kind, labels, body) of every top-level block of an HCL file."""
    text = strip_comments(text)
    blocks = []
    for m in BLOCK_HEAD.finditer(text):
        depth, i = 1, m.end()
        while depth and i < len(text):
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        labels = re.findall(r'"([^"]*)"', m.group(2))
        blocks.append((m.group(1), labels, text[m.end():i - 1]))
    return blocks


def config_blocks(folder):
    blocks = []
    for f in sorted(folder.glob("*.tf")):
        blocks += top_level_blocks(read(f))
    return blocks


def addresses(folder, prefix=""):
    """Resource and module addresses without instance keys, following local modules."""
    found = set()
    for kind, labels, body in config_blocks(folder):
        if kind == "resource":
            found.add(f"{prefix}{labels[0]}.{labels[1]}")
        elif kind == "module":
            found.add(f"{prefix}module.{labels[0]}")
            source = re.search(r'^\s*source\s*=\s*"(\./[^"]+)"', body, re.M)
            if source:
                found |= addresses(folder / source.group(1),
                                   f"{prefix}module.{labels[0]}.")
    return found


def without_keys(address):
    return re.sub(r"\[[^\]]*\]", "", address)


def moved_pairs_in(text):
    pairs = []
    for kind, _, body in top_level_blocks(text):
        if kind == "moved":
            src = re.search(r"^\s*from\s*=\s*(\S+)", body, re.M)
            dst = re.search(r"^\s*to\s*=\s*(\S+)", body, re.M)
            pairs.append((src.group(1), dst.group(1)))
    return pairs


def moved_pairs(folder):
    pairs = []
    for f in sorted(folder.glob("*.tf")):
        pairs += moved_pairs_in(read(f))
    return pairs


def map_default_keys(body):
    """Top-level keys of the map in `default = { ... }` of a variable body."""
    m = re.search(r"^\s*default\s*=\s*\{", body, re.M)
    if not m:
        return set()
    keys, depth = set(), 1
    for line in body[m.end():].splitlines():
        if depth == 1:
            key = re.match(r'^\s*"?([A-Za-z0-9_-]+)"?\s*=', line)
            if key:
                keys.add(key.group(1))
        depth += line.count("{") - line.count("}")
        if depth <= 0:
            break
    return keys


def module_instance_keys(folder, name):
    """Keys of a module call with for_each = var.<x>, from the default of x."""
    blocks = config_blocks(folder)
    for kind, labels, body in blocks:
        if kind == "module" and labels[0] == name:
            ref = re.search(r"^\s*for_each\s*=\s*var\.(\w+)", body, re.M)
            if not ref:
                return set()
            for kind2, labels2, body2 in blocks:
                if kind2 == "variable" and labels2[0] == ref.group(1):
                    return map_default_keys(body2)
    return set()


def solution(lab):
    return LABS / LAB_DIRS[lab] / "solution"


class MovedBlocks(unittest.TestCase):
    def check_lab(self, lab, earlier):
        folder = solution(lab)
        pairs = moved_pairs(folder)
        self.assertTrue(pairs, f"no moved block in {rel(folder)}")
        current = addresses(folder)
        sources = {without_keys(s): without_keys(d) for s, d in pairs}
        earlier_addresses = set()
        for other in earlier:
            earlier_addresses |= addresses(solution(other))
        for src, dst in pairs:
            where = f"{rel(folder)}: moved {src} -> {dst}"
            self.assertIn(without_keys(src), earlier_addresses,
                          f"{where}: 'from' is in no earlier solution")
            self.assertNotIn(without_keys(src), current,
                             f"{where}: 'from' still exists in the solution")
            # 'to' exists, or is the 'from' of the next link of a chain.
            target, seen = without_keys(dst), set()
            while target not in current and target in sources and target not in seen:
                seen.add(target)
                target = sources[target]
            self.assertIn(target, current, f"{where}: 'to' does not exist")
            for module, key in re.findall(r'module\.(\w+)\["([^"]+)"\]', dst):
                self.assertIn(key, module_instance_keys(folder, module),
                              f"{where}: no instance {key!r} of module.{module}")

    def test_lab3_moved_blocks(self):
        self.check_lab("03", ["02"])

    def test_lab4_moved_blocks(self):
        # The chain spoke -> this -> module lets a Lab 2 state move directly.
        self.check_lab("04", ["03", "02"])

    def test_readme_moved_snippets_are_in_the_solution(self):
        for lab in ("03", "04"):
            readme = read(LABS / LAB_DIRS[lab] / "README.md")
            snippets = re.findall(r"```hcl\n(.*?)```", readme, flags=re.S)
            shown = [p for s in snippets for p in moved_pairs_in(s)]
            self.assertTrue(shown, f"Lab {lab} README shows no moved block")
            for pair in shown:
                self.assertIn(pair, moved_pairs(solution(lab)), f"Lab {lab} README")

    def test_parser_on_samples(self):
        sample = (
            'module "spoke" {\n  source   = "./modules/spoke"\n'
            '  for_each = var.spokes\n}\n'
            'variable "spokes" {\n  default = {\n    nonprod = {\n'
            '      subnets = { app = {} }\n    }\n    prod = {}\n  }\n}\n'
            '# moved { from = a.b to = c.d }\n'
            'moved {\n  from = azurerm_virtual_network.this\n'
            '  to   = module.spoke["nonprod"].azurerm_virtual_network.this\n}\n')
        self.assertEqual(moved_pairs_in(sample), [(
            "azurerm_virtual_network.this",
            'module.spoke["nonprod"].azurerm_virtual_network.this')])
        variables = [b for b in top_level_blocks(sample) if b[0] == "variable"]
        self.assertEqual(map_default_keys(variables[0][2]), {"nonprod", "prod"})
        self.assertEqual(without_keys('module.spoke["nonprod"].module.naming'),
                         "module.spoke.module.naming")


# ---- Plan lines and slide numbers -----------------------------------------------

CLAIM = re.compile(r"\b(\d+) to (add|change|destroy)\b")
IN_AZURE = re.compile(r"\bdavon (\d+) in Azure\b")
PLAN_LINE = re.compile(r"Plan:\s*`?(\d+) to add, (\d+) to change, (\d+) to destroy")

# Lab -> (README folder, slide section, trainer notes).
PLAN_SOURCES = {
    "05": ("basics/06-merge-request", None, "05-gitlab-workflow.md"),
    "06": ("extra/06-capstone", None, "06-next-steps.md"),
}
CAPSTONE_HEADING = "## Exercise 6"


def claims(text):
    found = {(kind, int(n)) for n, kind in CLAIM.findall(text)}
    found |= {("in Azure", int(n)) for n in IN_AZURE.findall(text)}
    return found


def plan_line_claims(text):
    """Non-zero counts of every full "Plan: ..." line."""
    found = set()
    for line in PLAN_LINE.findall(text):
        found |= {(kind, int(n)) for kind, n in zip(("add", "change", "destroy"), line)
                  if int(n)}
    return found


def capstone_part(notes):
    """The section on the optional capstone in the block 6 notes."""
    start = notes.find(CAPSTONE_HEADING)
    if start < 0:
        return ""
    end = notes.find("\n## ", start + len(CAPSTONE_HEADING))
    return notes[start:end if end >= 0 else len(notes)]


def course_claims(lab):
    """Claims on the slides and in the trainer notes for one lab."""
    _, section, notes = PLAN_SOURCES[lab]
    text = read(TRAINER / notes)
    if lab == "06":
        text = capstone_part(text)
    if section:
        text += "\n" + visible_text(read(SECTIONS / section))
    return claims(text)


def deck_slides():
    """[(number, section file name, headline)] in deck order."""
    manifest = re.search(r"const\s+SECTIONS\s*=\s*\[(.*?)\]\s*;", read(INDEX), flags=re.S)
    slides = []
    for name in re.findall(r"[\"']sections/([^\"']+)[\"']", manifest.group(1)):
        path = SECTIONS / name
        if not path.is_file():
            continue
        text = re.sub(r"<!--.*?-->", "", read(path), flags=re.S)
        stack = []
        for m in re.finditer(r"<(/?)section\b[^>]*>", text):
            if m.group(1):
                start, leaf = stack.pop()
                if leaf:
                    h1 = re.search(r"<h1>(.*?)</h1>", text[start:m.start()], flags=re.S)
                    headline = visible_text(h1.group(1)) if h1 else ""
                    slides.append((len(slides) + 1, name, " ".join(headline.split())))
            else:
                if stack:
                    stack[-1][1] = False
                stack.append([m.end(), True])
    return slides


@needs_slides
class PlanLines(unittest.TestCase):
    def test_slides_and_trainer_notes_match_the_readmes(self):
        for lab, (folder, _, _) in PLAN_SOURCES.items():
            readme = read(LABS / folder / "README.md")
            course = course_claims(lab)
            self.assertTrue(course, f"Lab {lab}: no plan counts on slides or in notes")
            self.assertEqual(sorted(course - claims(readme)), [],
                             f"Lab {lab}: counts on slides/notes that the README does not have")
            self.assertEqual(sorted(plan_line_claims(readme) - course), [],
                             f"Lab {lab}: README plan lines missing on slides/notes")

    def test_claim_patterns(self):
        self.assertEqual(claims("Erwartet: 4 to add, davon 2 in Azure."),
                         {("add", 4), ("in Azure", 2)})
        self.assertEqual(plan_line_claims("Plan: 2 to add, 0 to change, 2 to destroy."),
                         {("add", 2), ("destroy", 2)})
        self.assertEqual(plan_line_claims("Erwarteter Plan: `12 to add, 0 to change, 0 to destroy.`"),
                         {("add", 12)})
        self.assertEqual(capstone_part("## A\n1 to add\n## Exercise 6 (x)\n3 to add\n## B\n"),
                         "## Exercise 6 (x)\n3 to add")


SHEET = TRAINER / "quick-guide.md"


def deck_slides_with_exercises():
    """[(number, section path, exercise number or None)] of the deck."""
    manifest = re.search(r"const\s+SECTIONS\s*=\s*\[(.*?)\]\s*;", read(INDEX), flags=re.S)
    slides = []
    for name in re.findall(r"[\"']([^\"']+\.html)[\"']", manifest.group(1)):
        text = re.sub(r"<!--.*?-->", "", read(INDEX.parent / name), flags=re.S)
        stack = []
        for m in re.finditer(r"<(/?)section\b([^>]*)>", text):
            if m.group(1):
                attrs, leaf = stack.pop()
                if leaf:
                    exercise = re.search(r'data-exercise="(\d+)"', attrs)
                    slides.append((len(slides) + 1, name,
                                   int(exercise.group(1)) if exercise else None))
            else:
                if stack:
                    stack[-1][1] = False
                stack.append([m.group(2), True])
    return slides


def sheet_exercises(text):
    """{exercise number: text of its part} from the headings "### Exercise N: ..."."""
    parts = {}
    heads = list(re.finditer(r"^### Exercise (\d): ", text, flags=re.M))
    for i, head in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        parts[int(head.group(1))] = text[head.start():end]
    return parts


@needs_slides
class TrainerSheet(unittest.TestCase):
    """The trainer guide matches the deck and the basics READMEs."""

    def test_timetable_covers_every_section_once(self):
        slides = deck_slides_with_exercises()
        self.assertGreater(len(slides), 40)
        ranges = {}
        for number, name, _ in slides:
            first, _ = ranges.get(name, (number, number))
            ranges[name] = (first, number)
        rows = re.findall(r"^\| (\d{2})–(\d{2}) \| `([^`]+)` \|", read(SHEET), flags=re.M)
        self.assertEqual(sorted(name for _, _, name in rows), sorted(ranges))
        for first, last, name in rows:
            self.assertEqual((int(first), int(last)), ranges[name], name)

    def test_exercises_match_slides_and_readmes(self):
        slides = deck_slides_with_exercises()
        exercise_slide = {ex: n for n, _, ex in slides if ex is not None}
        self.assertTrue(exercise_slide, "no slide with data-exercise in the deck")
        parts = sheet_exercises(read(SHEET))
        self.assertEqual(sorted(parts), [1, 2, 3, 4, 5, 6])
        for ex, number in exercise_slide.items():
            self.assertIn(ex, parts, f"exercise {ex} has a slide but no part")
            self.assertIn(f"Slide {number}", parts[ex], f"Exercise {ex}")
        for ex, text in parts.items():
            folder = re.search(r"`(basics/0\d-[a-z-]+)`", text)
            self.assertIsNotNone(folder, f"Exercise {ex}: no basics folder named")
            self.assertTrue(folder.group(1).startswith(f"basics/0{ex}-"), folder.group(1))
            readme = read(LABS / folder.group(1) / "README.md")
            blocks = re.findall(r"```text\n(.*?)```", text, flags=re.S)
            self.assertTrue(blocks, f"Exercise {ex}: no expected lines")
            for line in "\n".join(blocks).splitlines():
                if line.strip():
                    self.assertIn(line.strip(), readme, f"Exercise {ex}: {line!r}")

    def test_slide_references_exist(self):
        total = len(deck_slides_with_exercises())
        for n in re.findall(r"\bFolien? (\d{2})\b", read(SHEET)):
            self.assertTrue(1 <= int(n) <= total, f"Folie {n}")

    def test_sheet_parser(self):
        parts = sheet_exercises("x\n### Exercise 1: A\none\n### Exercise 2: B\ntwo\n")
        self.assertEqual(parts, {1: "### Exercise 1: A\none\n", 2: "### Exercise 2: B\ntwo\n"})


@needs_slides
class SlideReferences(unittest.TestCase):
    def test_slide_references_exist(self):
        total = len(deck_slides())
        for f in committed_sections() + [n for n in trainer_notes() if n != SHEET]:
            text = visible_text(read(f)) if f.suffix == ".html" else read(f)
            for n in re.findall(r"\b[Ss]lides? (\d{2})\b", text):
                self.assertTrue(1 <= int(n) <= total, f"{f.name}: slide {n}")


# ---- Terminology -----------------------------------------------------------------

TERMINOLOGY = {
    "Lab instead of Exercise": re.compile(r"(?<![`/\w-])[Ll]abs?\b"),
}


def terminology_problems(text):
    return sorted(name for name, pattern in TERMINOLOGY.items() if pattern.search(text))


class Terminology(unittest.TestCase):
    def test_participant_text(self):
        offenders = {}
        for f in lab_files({".md"}):
            if "extra" in f.relative_to(LABS).parts:
                continue  # the extra labs keep the word lab
            problems = terminology_problems(read(f))
            if problems:
                offenders[rel(f)] = problems
        self.assertEqual(offenders, {})

    def test_terminology_patterns(self):
        self.assertEqual(terminology_problems("the labs 1, 2 and 4"), ["Lab instead of Exercise"])
        self.assertEqual(terminology_problems("in the project `labs`, folder course-labs/"), [])


# ---- Setup check: subscription from the invitation ---------------------------------

HOST = "gitlab.example.invalid"
GROUP = "rg-example-participant-00"
SUBSCRIPTION = "-".join(["0" * 8, "0" * 4, "0" * 4, "0" * 4, "0" * 12])

AZ_LOGGING_STUB = r"""#!/bin/sh
echo "$*" >> "$STUB_LOG_DIR/az-calls"
exit 0
"""
TOFU_OK_STUB = r"""#!/bin/sh
case "$1" in
  version) echo "OpenTofu v1.13.10"; exit 0 ;;
  init) exit 0 ;;
esac
exit 64
"""
CURL_OK_STUB = "#!/bin/sh\nexit 0\n"


def write_exe(directory, name, body):
    path = Path(directory) / name
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class SetupCheckSubscription(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.stubs = self.tmp / "stubs"
        self.logs = self.tmp / "logs"
        self.stubs.mkdir()
        self.logs.mkdir()
        write_exe(self.stubs, "az", AZ_LOGGING_STUB)
        write_exe(self.stubs, "tofu", TOFU_OK_STUB)
        write_exe(self.stubs, "curl", CURL_OK_STUB)
        self.env = dict(os.environ)
        self.env["PATH"] = str(self.stubs) + os.pathsep + "/usr/bin:/bin:/usr/sbin:/sbin"
        self.env["STUB_LOG_DIR"] = str(self.logs)
        self.env["TMPDIR"] = str(self.tmp)

    def az_calls(self):
        log = self.logs / "az-calls"
        return log.read_text().splitlines() if log.exists() else []

    def run_sh(self, *args):
        return subprocess.run(["bash", str(CHECK_SH), *args], env=self.env,
                              capture_output=True, text=True, timeout=60)

    def test_sh_passes_the_subscription_to_every_az_call(self):
        result = self.run_sh(HOST, GROUP, SUBSCRIPTION)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.az_calls()
        self.assertEqual(len(calls), 2, calls)
        self.assertTrue(calls[0].startswith("account show"), calls)
        self.assertTrue(calls[1].startswith("group show"), calls)
        for call in calls:
            self.assertIn(f"--subscription {SUBSCRIPTION}", call)
        self.assertIn(f"--name {GROUP}", calls[1])

    def test_sh_requires_the_subscription(self):
        result = self.run_sh(HOST, GROUP)
        self.assertEqual(result.returncode, 2)
        self.assertIn("ERROR usage", result.stdout)
        self.assertIn("<subscription-id>", result.stdout)
        self.assertEqual(self.az_calls(), [])

    def test_sh_rejects_a_subscription_that_is_no_guid(self):
        for bad in ("abc", SUBSCRIPTION + "0", SUBSCRIPTION[:-1] + "g", "x;id"):
            result = self.run_sh(HOST, GROUP, bad)
            self.assertEqual(result.returncode, 2, bad)
            self.assertIn("ERROR usage", result.stdout, bad)
        self.assertEqual(self.az_calls(), [])

    def test_ps1_passes_the_subscription_to_every_az_call(self):
        text = read(CHECK_PS1)
        self.assertTrue(re.search(r"\[string\]\$SubscriptionId\b", text),
                        "check.ps1 has no parameter SubscriptionId")
        self.assertTrue(re.search(
            r"\$SubscriptionId\s+-notmatch\s+'\^\[0-9a-fA-F\]\{8\}-", text),
            "check.ps1 does not check SubscriptionId against the GUID form")
        az_calls = re.findall(r"-ToolPath \$azPath -Arguments \(?([^\n]*?)-TimeoutSec", text)
        self.assertEqual(len(az_calls), 2, az_calls)
        for call in az_calls:
            self.assertIn("--subscription ", call)
            self.assertIn("$SubscriptionId", call)

    @unittest.skipUnless(shutil.which("pwsh"), "pwsh not installed")
    def test_ps1_run_with_pwsh_uses_the_subscription(self):
        # PowerShell 7 on this machine, not Windows PowerShell 5.1: proves the
        # arguments, not the Windows-only paths (taskkill, .cmd wrapper).
        result = subprocess.run(
            [shutil.which("pwsh"), "-NoProfile", "-NonInteractive", "-File", str(CHECK_PS1),
             "-GitLabHost", HOST, "-ResourceGroup", GROUP, "-SubscriptionId", SUBSCRIPTION],
            env=self.env, capture_output=True, text=True, timeout=120)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(lines[1:3], ["OK az account show", "OK az group show"],
                         result.stdout + result.stderr)
        calls = self.az_calls()
        self.assertEqual(len(calls), 2, calls)
        for call in calls:
            self.assertIn(f"--subscription {SUBSCRIPTION}", call)


if __name__ == "__main__":
    unittest.main()
