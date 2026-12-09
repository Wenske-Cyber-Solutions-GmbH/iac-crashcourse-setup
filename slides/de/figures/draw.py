#!/usr/bin/env python3
"""Draw the course figures as plain SVG: hand-made vectors, icons from draw.io.

Every figure is built here from simple shapes (document, folder, server,
terminal window, cloud, arrows) in the WCS slide palette: ink, grey and the
one blue accent, Inter Regular only. Product icons come as files from
figures/icons/ (Azure icons and the GitLab logo from the draw.io desktop
bundle, the OpenTofu symbol from github.com/opentofu/brand-artifacts) and are
embedded as data URIs, so each SVG is complete on its own.

The slides reference the files as <img src="figures/NAME.svg">; index.html
and build.py replace that tag with the SVG itself, so the text inherits the
self-hosted Inter of the deck. Element IDs carry the figure name, because all
figures end up in one HTML document.

Usage, from the repo root:
    python3 figures/draw.py            writes all figures/NAME.svg
    python3 figures/draw.py NAME ...   writes only these
tests/test_deck.py checks that the committed SVGs match this script.
Stdlib only.
"""
import base64
import math
import sys
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

HERE = Path(__file__).resolve().parent
ICON_DIR = HERE / "icons"
WIDTH = 1664  # content width of a slide (1920 minus 2 x 128px margin)

# WCS palette (wcs-visual-identity, tokens/colors.css), Bright world.
INK = "#1B1B1B"
GREY = "#808080"         # secondary text
LINE = "#A6A6A6"         # secondary strokes
RULE = "#BDBDBD"         # dividers
ACCENT = "#3D7BC2"
ACCENT_MUTED = "#A2C9F5"
TINT = "#F2F8FF"         # light accent area (Azure)
AREA = "#F2F2F2"         # light grey area (GitLab)
WHITE = "#FFFFFF"
PAPER = "#FDFDFD"        # slide background, used as text halo
PALETTE = (INK, GREY, LINE, RULE, ACCENT, ACCENT_MUTED, TINT, AREA, WHITE, PAPER)

SANS = "Inter, system-ui, -apple-system, 'Segoe UI', sans-serif"
MONO = "ui-monospace, 'SF Mono', Menlo, Consolas, monospace"
STROKE = 3.5             # pictogram line width


def num(v):
    """Short number for SVG attributes: 12, 12.5."""
    v = round(float(v), 1)
    return "%d" % v if v.is_integer() else "%.1f" % v


_icon_cache = {}


def icon_uri(name):
    if name not in _icon_cache:
        data = (ICON_DIR / (name + ".svg")).read_bytes()
        _icon_cache[name] = "data:image/svg+xml;base64," + base64.b64encode(data).decode("ascii")
    return _icon_cache[name]


class Figure:
    """Collects SVG elements for one figure of WIDTH x height pixels."""

    def __init__(self, name, height):
        self.name = name
        self.height = height
        self.parts = []
        self.markers = set()

    def add(self, s):
        self.parts.append(s)

    # ---- text ------------------------------------------------------------
    def text(self, x, y, s, size=24, color=INK, anchor="middle", mono=False, halo=None):
        """One line of text; s is a string or a list of (string, colour) runs."""
        attrs = 'x="%s" y="%s" font-size="%d" fill="%s"' % (num(x), num(y), size, color)
        if anchor != "start":
            attrs += ' text-anchor="%s"' % anchor
        if mono:
            attrs += ' font-family=%s style="white-space:pre"' % quoteattr(MONO)
        if halo:
            attrs += ' stroke="%s" stroke-width="10" stroke-linejoin="round" paint-order="stroke"' % halo
        if isinstance(s, str):
            body = escape(s)
        else:
            body = "".join('<tspan fill="%s">%s</tspan>' % (c, escape(t)) for t, c in s)
        self.add("<text %s>%s</text>" % (attrs, body))

    def label(self, x, y, title, *subs, anchor="middle", size=24, sub=20, gap=28, mono_title=False):
        """Title in ink, then grey lines below. y is the title baseline."""
        if title:
            self.text(x, y, title, size=size, anchor=anchor, mono=mono_title)
            y += gap
        for s in subs:
            self.text(x, y, s, size=sub, color=GREY, anchor=anchor)
            y += sub + 6

    # ---- lines and arrows ------------------------------------------------
    def _marker(self, color):
        key = {INK: "ink", GREY: "grey", ACCENT: "accent", LINE: "line"}[color]
        self.markers.add((key, color))
        return "url(#%s-arrow-%s)" % (self.name, key)

    def path(self, pts, color=GREY, width=3, end=True, start=False, dash=None, dots=False, radius=14):
        """Polyline through pts with rounded corners, optional arrowheads."""
        pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
        d = "M%s %s" % (num(pts[0][0]), num(pts[0][1]))
        for i in range(1, len(pts)):
            x, y = pts[i]
            if i < len(pts) - 1:
                px, py = pts[i - 1]
                nx, ny = pts[i + 1]
                l1 = math.hypot(x - px, y - py)
                l2 = math.hypot(nx - x, ny - y)
                r = min(radius, l1 / 2, l2 / 2)
                ax, ay = x - (x - px) / l1 * r, y - (y - py) / l1 * r
                bx, by = x + (nx - x) / l2 * r, y + (ny - y) / l2 * r
                d += "L%s %s" % (num(ax), num(ay))
                d += "Q%s %s %s %s" % (num(x), num(y), num(bx), num(by))
            else:
                d += "L%s %s" % (num(x), num(y))
        attrs = 'd="%s" fill="none" stroke="%s" stroke-width="%s"' % (d, color, num(width))
        if dots:
            attrs += ' stroke-dasharray="0 %s" stroke-linecap="round"' % num(width * 3)
        elif dash:
            attrs += ' stroke-dasharray="%s"' % dash
        if end:
            attrs += ' marker-end="%s"' % self._marker(color)
        if start:
            attrs += ' marker-start="%s"' % self._marker(color)
        self.add("<path %s/>" % attrs)

    def area(self, x, y, w, h, fill=AREA, stroke=None, dash=None):
        attrs = 'x="%s" y="%s" width="%s" height="%s" fill="%s"' % (num(x), num(y), num(w), num(h), fill)
        if stroke:
            attrs += ' stroke="%s" stroke-width="2"' % stroke
            if dash:
                attrs += ' stroke-dasharray="%s"' % dash
        self.add("<rect %s/>" % attrs)

    def zone_title(self, x, y, title, logo=None, color=INK, size=24):
        """Title of an area at its top left corner, with an optional logo."""
        if logo:
            self.image(logo, x, y - 26, 32, 32)
            x += 44
        self.text(x, y, title, size=size, color=color, anchor="start")

    def cloud(self, x, y, w, h):
        """Cloud from circles and a rectangle: blue outline, light blue fill."""
        c = Cloud(x, y, w, h)
        shapes = c.shapes()
        out = ['<g fill="%s" stroke="%s" stroke-width="6">' % (ACCENT, ACCENT)]
        out += [s for s in shapes]
        out.append("</g>")
        out.append('<g fill="%s">' % TINT)
        out += [s for s in shapes]
        out.append("</g>")
        self.add("".join(out))
        return c

    # ---- icons and pictograms -----------------------------------------------
    def image(self, name, x, y, w, h):
        self.add('<image href="%s" x="%s" y="%s" width="%s" height="%s"/>'
                 % (icon_uri(name), num(x), num(y), num(w), num(h)))

    def icon(self, name, cx, cy, r=36, size=46, ring=None, fill=WHITE):
        """Product icon in a circle (white, or light blue with a blue ring)."""
        attrs = 'cx="%s" cy="%s" r="%s" fill="%s"' % (num(cx), num(cy), num(r), fill)
        if ring:
            attrs += ' stroke="%s" stroke-width="3"' % ring
        self.add("<circle %s/>" % attrs)
        self.image(name, cx - size / 2, cy - size / 2, size, size)

    def server(self, cx, cy, h=100, color=INK):
        w = h * 0.52
        x, y = cx - w / 2, cy - h / 2
        self.add('<rect x="%s" y="%s" width="%s" height="%s" rx="8" fill="%s" stroke="%s" stroke-width="%s"/>'
                 % (num(x), num(y), num(w), num(h), WHITE, color, STROKE))
        for ly in (0.2, 0.34):
            self.add('<path d="M%s %sh%s" stroke="%s" stroke-width="3" stroke-linecap="round"/>'
                     % (num(x + w * 0.2), num(y + h * ly), num(w * 0.6), color))
        self.add('<circle cx="%s" cy="%s" r="4" fill="%s"/>' % (num(cx), num(y + h * 0.78), color))

    def document(self, cx, cy, w=66, h=86, color=INK, code=False, fill=WHITE):
        """Page with a folded corner; code=True draws indented code lines."""
        x, y, f = cx - w / 2, cy - h / 2, w * 0.28
        self.add('<path d="M%s %sH%sL%s %sV%sH%sZ" fill="%s" stroke="%s" stroke-width="%s" stroke-linejoin="round"/>'
                 % (num(x), num(y), num(x + w - f), num(x + w), num(y + f), num(y + h), num(x), fill, color, STROKE))
        self.add('<path d="M%s %sV%sH%s" fill="none" stroke="%s" stroke-width="%s" stroke-linejoin="round"/>'
                 % (num(x + w - f), num(y), num(y + f), num(x + w), color, STROKE))
        rows = ((0.18, 0.5), (0.3, 0.42), (0.3, 0.3), (0.18, 0.36)) if code else \
               ((0.2, 0.6), (0.2, 0.6), (0.2, 0.4))
        for i, (ix, lw) in enumerate(rows):
            ly = y + h * (0.48 + i * 0.13) if code else y + h * (0.5 + i * 0.15)
            self.add('<path d="M%s %sh%s" stroke="%s" stroke-width="3" stroke-linecap="round"/>'
                     % (num(x + w * ix), num(ly), num(w * lw), color))

    def folder(self, cx, cy, w=88, h=64, color=INK):
        x, y = cx - w / 2, cy - h / 2
        self.add('<path d="M%s %sV%sH%sL%s %sH%sV%sZ" fill="%s" stroke="%s" stroke-width="%s" stroke-linejoin="round"/>'
                 % (num(x), num(y + h), num(y), num(x + w * 0.36), num(x + w * 0.46), num(y + 10),
                    num(x + w), num(y + h), WHITE, color, STROKE))

    def terminal(self, x, y, w, h, lines, logo=True, color=INK):
        """Terminal window: title bar with the OpenTofu symbol, mono lines.

        lines: list of str or run lists, drawn from the top, 32px apart."""
        self.add('<rect x="%s" y="%s" width="%s" height="%s" fill="%s" stroke="%s" stroke-width="%s"/>'
                 % (num(x), num(y), num(w), num(h), WHITE, color, STROKE))
        self.add('<path d="M%s %sh%s" stroke="%s" stroke-width="%s"/>' % (num(x), num(y + 36), num(w), color, STROKE))
        if logo:
            self.image("opentofu", x + 10, y + 6, 24, 26)
        for i, s in enumerate(lines):
            self.text(x + 20, y + 76 + i * 34, s, size=22, anchor="start", mono=True)

    def glyph_circle(self, cx, cy, kind, r=38, color=INK, fill=WHITE):
        """Pipeline job: circle with a small line glyph."""
        self.add('<circle cx="%s" cy="%s" r="%s" fill="%s" stroke="%s" stroke-width="%s"/>'
                 % (num(cx), num(cy), num(r), fill, color, STROKE))
        g = 'fill="none" stroke="%s" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"' % color
        if kind == "check":
            self.add('<path d="M%s %sl10 10l18 -20" %s/>' % (num(cx - 14), num(cy + 1), g))
        elif kind == "plan":
            self.add('<path d="M%s %sh12M%s %sv12" %s/>' % (num(cx - 16), num(cy - 8), num(cx - 10), num(cy - 14), g))
            self.add('<path d="M%s %sh14M%s %sh14" %s/>' % (num(cx + 2), num(cy - 8), num(cx - 16), num(cy + 10), g))
            self.add('<path d="M%s %sh14" %s/>' % (num(cx + 2), num(cy + 10), g))
        elif kind == "shield":
            self.add('<path d="M%s %sl16 6v10c0 11 -7 18 -16 22c-9 -4 -16 -11 -16 -22v-10z" %s/>'
                     % (num(cx), num(cy - 19), g))
            self.add('<path d="M%s %sl5 5l9 -10" %s/>' % (num(cx - 7), num(cy + 1), g))
        elif kind == "merge":
            self.add('<circle cx="%s" cy="%s" r="5" %s/>' % (num(cx - 10), num(cy - 16), g))
            self.add('<circle cx="%s" cy="%s" r="5" %s/>' % (num(cx - 10), num(cy + 17), g))
            self.add('<circle cx="%s" cy="%s" r="5" %s/>' % (num(cx + 13), num(cy + 3), g))
            self.add('<path d="M%s %sv23M%s %sc0 12 10 14 18 14" %s/>'
                     % (num(cx - 10), num(cy - 11), num(cx - 10), num(cy - 11), g))
        elif kind == "apply":
            self.add('<path d="M%s %sl20 13l-20 13z" %s/>' % (num(cx - 8), num(cy - 13), g))
        else:
            raise ValueError("unknown glyph " + kind)

    # ---- output ----------------------------------------------------------
    def svg(self):
        defs = ""
        if self.markers:
            defs = "<defs>" + "".join(
                '<marker id="%s-arrow-%s" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" '
                'markerHeight="6" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="%s"/></marker>'
                % (self.name, key, color) for key, color in sorted(self.markers)) + "</defs>\n"
        head = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" '
                "font-family=%s>\n" % (WIDTH, self.height, WIDTH, self.height, quoteattr(SANS)))
        return head + defs + "\n".join(self.parts) + "\n</svg>\n"


class Cloud:
    """Cloud outline from a flat base, two side circles and top bumps."""

    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = x, y, w, h
        rl, rr = 0.31 * h, 0.33 * h
        self.circles = [(x + rl, y + h - rl, rl), (x + w - rr, y + h - rr, rr)]
        bumps = max(2, round(w / h / 0.9))
        span = w - rl - rr
        for i in range(bumps):
            t = (i + 0.5) / bumps
            r = 0.36 * h if i % 2 == 0 else 0.33 * h
            cx = x + rl + span * t
            cy = y + r + (0.02 * h if i % 2 == 0 else 0.07 * h)
            self.circles.append((cx, cy, r))
        self.rect = (x + rl, y + 0.56 * h, w - rl - rr, 0.44 * h)

    def shapes(self):
        out = ['<circle cx="%s" cy="%s" r="%s"/>' % (num(cx), num(cy), num(r)) for cx, cy, r in self.circles]
        rx, ry, rw, rh = self.rect
        out.append('<rect x="%s" y="%s" width="%s" height="%s"/>' % (num(rx), num(ry), num(rw), num(rh)))
        return out

    def left_x(self, y):
        """Left edge of the outline at height y (for arrows into the cloud)."""
        xs = [cx - math.sqrt(r * r - (y - cy) ** 2) for cx, cy, r in self.circles if abs(y - cy) < r]
        rx, ry, rw, rh = self.rect
        if ry <= y <= ry + rh:
            xs.append(rx)
        return min(xs) - 3

    def right_x(self, y):
        xs = [cx + math.sqrt(r * r - (y - cy) ** 2) for cx, cy, r in self.circles if abs(y - cy) < r]
        rx, ry, rw, rh = self.rect
        if ry <= y <= ry + rh:
            xs.append(rx + rw)
        return max(xs) + 3


# ---------------------------------------------------------------- figures

def opentofu_flow():
    """Start of the day: code, the tofu command, the provider, the Azure API."""
    f = Figure("opentofu-flow", 360)
    f.document(110, 150, code=True)
    f.label(110, 232, "Code", "*.tf-Dateien")
    f.terminal(330, 80, 400, 140, ["$ tofu plan", "$ tofu apply"])
    f.label(530, 262, "OpenTofu", "das Kommando tofu")
    f.area(860, 95, 220, 110, fill=WHITE, stroke=INK)
    f.text(970, 160, "azurerm", mono=True)
    f.label(970, 262, "Provider", "Plugin für die Azure-API")
    c = f.cloud(1192, 10, 464, 330)
    f.text(1422, 110, "Azure", color=ACCENT)
    f.icon("resource-group", 1352, 210)
    f.label(1352, 280, "Ressourcengruppe")
    f.icon("nsg", 1532, 210)
    f.label(1532, 280, "NSG")
    f.path([(150, 150), (322, 150)], color=GREY)
    f.text(236, 136, "liest", size=20, color=GREY)
    f.path([(730, 150), (852, 150)], color=GREY)
    f.text(791, 136, "lädt", size=20, color=GREY)
    f.path([(1080, 150), (c.left_x(150), 150)], color=ACCENT)
    f.text(1158, 136, "API-Aufrufe", size=20, color=ACCENT, halo=PAPER)
    return f


def iac_loop():
    """Code and state go into the plan, apply changes Azure."""
    f = Figure("iac-loop", 640)
    f.document(110, 140, code=True)
    f.label(110, 222, "Code", "der Bauplan,", "*.tf-Dateien")
    f.document(110, 450)
    f.label(110, 532, "State", "die Bestandsliste,", "terraform.tfstate")
    f.terminal(420, 160, 430, 150, ["$ tofu plan", [("zeigt, was sich ändern würde", GREY)]])
    f.terminal(420, 420, 430, 150, ["$ tofu apply", [("Enter a value: ", INK), ("yes", ACCENT)]])
    c = f.cloud(1060, 120, 590, 470)
    f.text(1355, 230, "Azure, die Baustelle", color=ACCENT)
    f.icon("resource-group", 1355, 300)
    f.label(1355, 370, "rg-course-<nn>", "für den Kurs angelegt")
    f.icon("nsg", 1250, 450)
    f.label(1250, 518, "NSG")
    f.icon("route-table", 1460, 450)
    f.label(1460, 518, "Routentabelle")
    f.path([(150, 140), (300, 140), (300, 210), (412, 210)], color=GREY)
    f.text(225, 128, "liest", size=20, color=GREY)
    f.path([(150, 450), (300, 450), (300, 270), (412, 270)], color=GREY)
    f.text(225, 438, "liest", size=20, color=GREY)
    f.path([(635, 318), (635, 412)], color=ACCENT, width=3)
    f.path([(412, 530), (240, 530), (240, 490), (152, 490)], color=ACCENT)
    f.text(330, 518, "schreibt", size=20, color=ACCENT)
    f.path([(c.left_x(250), 250), (862, 250)], color=GREY)
    f.text(955, 236, "liest", size=20, color=GREY)
    f.path([(858, 500), (c.left_x(500), 500)], color=ACCENT)
    f.text(955, 486, "ändert", size=20, color=ACCENT)
    return f


def pipeline_flow():
    """Merge request pipeline, then the main pipeline."""
    f = Figure("pipeline-flow", 640)
    f.label(0, 40, "Merge Request", "Plan-Runner, nur Leserechte", anchor="start")
    f.label(0, 380, "main", "Apply-Runner, geschützt", anchor="start")
    xs = [400, 720, 1040, 1360]
    y1, y2 = 150, 470
    rows = (
        (y1, "merge", [("check", "Prüfungen", "fmt, validate, tflint,", "Checkov auf den Code"),
                       ("plan", "plan", "ohne Sperre"), ("shield", "Review", "Plan als Text, Checkov"),
                       ("merge", "Merge", "durch einen Maintainer")]),
        (y2, "apply", [("check", "Prüfungen", "erneut fmt und validate"), ("plan", "plan", "mit Sperre"),
                       ("shield", "Review", "Plan als Text, Checkov"), ("apply", "apply", "von Hand gestartet")]),
    )
    for y, decision, jobs in rows:
        for (g, t, *subs), x in zip(jobs, xs):
            person = g == decision
            f.glyph_circle(x, y, g, color=ACCENT if person else INK, fill=TINT if person else WHITE)
            f.label(x, y + 76, t, *subs)
        for a, b in zip(xs, xs[1:]):
            f.path([(a + 46, y), (b - 48, y)], color=GREY)
    f.path([(1408, y1), (1500, y1), (1500, 334), (330, 334), (330, y2), (352, y2)], color=ACCENT)
    f.text(915, 322, "der Merge startet die Pipeline auf main", size=20, color=ACCENT)
    f.icon("gitlab", 1590, y2, r=40, size=48, ring=LINE)
    f.label(1590, y2 + 76, "State", "in GitLab")
    f.path([(1408, y2), (1542, y2)], color=ACCENT)
    f.text(1475, y2 - 14, "schreibt", size=20, color=ACCENT)
    f.text(0, 630, "Plan und Apply eines Stacks laufen nie gleichzeitig.",
           size=20, color=GREY, anchor="start")
    return f


def runner_vm():
    """End of the day: GitLab, two runners on their own VMs in Azure, the identities."""
    f = Figure("runner-vm", 600)
    f.area(0, 60, 400, 480, fill=AREA)
    f.zone_title(28, 116, "GitLab", logo="gitlab")
    f.folder(70, 210)
    f.label(124, 200, "Kursprojekt", "Code und Merge Requests", anchor="start")
    f.document(70, 340)
    f.label(124, 330, "Terraform-States", "einer pro Stack, mit Sperre", anchor="start")
    f.glyph_circle(70, 460, "check", r=30)
    f.label(124, 452, "Jobs", "für beide Runner", anchor="start")
    f.cloud(520, 4, 1136, 572)
    # A cloud this wide gets two bumps; fill the gap below the valley
    # between them, which no circle of the outline covers.
    f.area(1040, 270, 110, 60, fill=TINT)
    f.text(900, 130, "Azure", color=ACCENT)
    f.image("virtual-machine", 700, 246, 32, 32)
    f.text(744, 272, "Eine VM pro Runner, Docker", anchor="start")
    f.area(680, 305, 400, 108, fill=WHITE, stroke=LINE)
    f.area(680, 417, 400, 108, fill=WHITE, stroke=LINE)
    f.server(720, 360, h=80)
    f.label(760, 352, "Plan-Runner", "nicht geschützt", anchor="start")
    f.server(720, 470, h=80, color=ACCENT)
    f.label(760, 462, "Apply-Runner", "geschützt", anchor="start")
    f.icon("certificate", 1030, 360, r=22, size=32)
    f.icon("certificate", 1030, 470, r=22, size=32)
    f.text(1240, 290, "Service Principals", size=20, color=GREY)
    f.icon("app-registration", 1240, 360, r=30, size=38)
    f.label(1240, 414, "Reader", size=22)
    f.icon("app-registration", 1240, 470, r=30, size=38)
    f.label(1240, 524, "Owner", size=22)
    f.icon("resource-group", 1480, 415)
    f.label(1480, 485, "rg-course-<nn>", "eine pro Teilnehmer")
    f.path([(1052, 360), (1204, 360)], color=ACCENT)
    f.path([(1052, 470), (1204, 470)], color=ACCENT)
    f.text(1128, 346, "Anmeldung", size=20, color=ACCENT, halo=TINT)
    f.text(1128, 456, "Anmeldung", size=20, color=ACCENT, halo=TINT)
    f.path([(1270, 360), (1380, 360), (1380, 400), (1440, 400)], color=ACCENT_MUTED, end=False, dots=True)
    f.path([(1270, 470), (1380, 470), (1380, 430), (1440, 430)], color=ACCENT_MUTED, end=False, dots=True)
    f.path([(676, 340), (408, 340)], color=GREY, start=True)
    f.text(540, 326, "liest, schreibt", size=20, color=GREY, halo=PAPER)
    f.path([(676, 460), (408, 460)], color=GREY)
    f.text(540, 446, "holt Jobs ab", size=20, color=GREY, halo=PAPER)
    return f


FIGURES = {
    "opentofu-flow": opentofu_flow,
    "iac-loop": iac_loop,
    "pipeline-flow": pipeline_flow,
    "runner-vm": runner_vm,
}


def render(name):
    """SVG text of one figure."""
    return FIGURES[name]().svg()


def main(argv):
    names = argv or list(FIGURES)
    for name in names:
        if name not in FIGURES:
            raise SystemExit("draw.py: unknown figure %r (known: %s)" % (name, ", ".join(FIGURES)))
        out = HERE / (name + ".svg")
        out.write_text(render(name), encoding="utf-8")
        print("wrote", out.relative_to(HERE.parent))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
