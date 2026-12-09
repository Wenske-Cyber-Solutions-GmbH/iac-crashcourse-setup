# Kursfolien: Infrastructure as Code, Crashkurs (deutsche Fassung)

Folien auf Basis von reveal.js 5.2.1 im Kursdesign (Inter Regular, Bright und
Dark, Blau als einziger Akzent). Alles läuft lokal: keine CDN-Aufrufe, kein
Google Fonts, Vortrag ohne Internet möglich.

Dies ist die deutsche Fassung der Folien in `../slides`. Folientext und
Sprechernotizen sind deutsch (`<html lang="de">` in `index.html`). `build.py`
übernimmt die Sprache aus `index.html`, die Prüfungen richten sich danach.
Code, Kommandos, Datei- und Ordnernamen, Jobnamen, Ressourcennamen, die
Ausgaben von OpenTofu und die Texte der GitLab-Oberfläche bleiben englisch,
so wie sie im Werkzeug erscheinen. Die Screenshots in `img/` sind dieselben
wie in der englischen Fassung.

## Ansehen

Drei Wege, alle ohne Internet:

1. Statische Seite (für den Kurstag und den Export): `python3 build.py` im
   Ordner ausführen. Das schreibt `dist/deck.html` (Folien eingebettet, kein
   `fetch()`, öffnet sich auch per Doppelklick über `file://`). Nach jeder
   Änderung in `sections/` neu bauen. `dist/` steht in `.gitignore`.
2. Entwicklungsansicht, lädt die Abschnitte bei Bedarf und braucht einen
   lokalen Webserver:

   ```
   python3 -m http.server 8000 --bind 127.0.0.1
   ```

   Danach `http://127.0.0.1:8000/` öffnen.
3. Eine einzelne Datei zur Weitergabe: `python3 build.py --standalone`
   schreibt `dist/deck-standalone.html` mit reveal.js, Theme, Schriften,
   Grafiken und Screenshots eingebettet. Mit `--output` an einen anderen Ort.

`s` öffnet die Sprecheransicht mit den Notizen, `f` den Vollbildmodus, `o` die
Übersicht.

## PDF-Export

Chrome oder Chromium an den Standardpfaden, sonst `CHROME_BIN` setzen:

```
python3 build.py
python3 export_pdf.py --output /pfad/zu/kurs.pdf
```

`export_pdf.py` steuert Headless Chrome über die DevTools-Pipe und druckt
erst, wenn reveal.js alle Druckseiten aufgebaut hat und die Schriften geladen
sind. Ein einfacher Aufruf `chrome --headless --print-to-pdf` druckt zu früh
und erzeugt manchmal leere Seiten. Seitengröße (1920x1080 Pixel, ohne Rand)
und `print-color-adjust: exact` sind in `theme/wcs.css` gesetzt.

## Aufbau

| Pfad | Inhalt |
| --- | --- |
| `index.html` | Rahmen, Loader (Liste `SECTIONS`), `Reveal.initialize()` |
| `build.py` | baut `dist/deck.html` aus `index.html`, `sections/`, `figures/` und `img/`; mit `--standalone` eine Datei ohne weitere Abhängigkeiten |
| `export_pdf.py` | PDF-Export über Headless Chrome |
| `theme/wcs.css` | Kurs-Theme: Bright- und Dark-Tokens, Raster, Typografie, Zeilen, Status, dazu die Muster für Übungs- und Demofolien |
| `sections/NN-<slug>.html` | Folienabschnitte, jeweils eine Folge von `<section>` mit Sprechernotizen in `<aside class="notes">` |
| `figures/` | Grafiken als SVG, gezeichnet von `figures/draw.py`; `figures/icons/` enthält die eingebetteten Symbole |
| `img/` | Screenshots aus dem Test-GitLab, zugeschnitten, ohne Namen und IDs |
| `vendor/reveal.js/`, `fonts/inter/` | Fremdcode und Schrift, Prüfsummen in `VENDOR.md` |
| `tests/` | Prüfungen, siehe unten |

Neue Abschnitte werden in `SECTIONS` in `index.html` eingetragen (in der
Reihenfolge der Nummern). Loader und `build.py` ergänzen Kopfzeile
(Wortmarke) und Fußzeile mit Foliennummer automatisch.

### Ablauf des Kurstags

| Abschnitt | Inhalt |
| --- | --- |
| `00-start` | Titel, was Terraform und OpenTofu sind, Aufbau eines resource-Blocks |
| `01-concepts`, `01-workflow` | Code, State und Plan, dann Übung 1 (ohne Azure) |
| `02-azure` | Provider, Data Source, Modul, Variable, dann Übung 2 |
| `03-for-each` | Map und for_each, dann Übung 3 |
| `04-plans` | Übung 4: fünf echte Pläne lesen |
| `05-state-demo` | Demo: Geheimnisse im State, Änderung im Portal |
| `06-modules` | Root- und Child-Modul, dann Übung 5 |
| `07-merge-request` | GitLab-Ablauf, Demo einer Änderung per Merge Request |
| `08-close` | Import, Runner, Plan- und Apply-Job, State in GitLab, ein echtes Projekt |

Die Übungen liegen im Repository `course-labs` unter `basics/01-workflow` bis
`basics/05-module`. Die Schrittnummern auf den Folien sind die Nummern in der
README des jeweiligen Ordners.

### Schreibregeln

- Kurze, einfache Sätze, so wie man sie vorträgt; ein Gedanke pro Satz.
- Überschriften sind vollständige Aussagen in einem Satz, keine
  Themenetiketten. Im sichtbaren Folientext keine Anrede (weder „Sie“ noch
  „du“), keine Uhrzeiten. Wo es natürlich klingt, Passiv statt Anrede. In
  den Sprechernotizen ist die Sie-Form erlaubt.
- Dasselbe Wort für dieselbe Sache, durchgehend. Ein Begriff steht sichtbar
  auf einer Folie vor der ersten Übung, die ihn braucht, nicht nur in den
  Notizen.
- Feste Begriffe: Merge Request, Pipeline, Job, Runner, State, Branch,
  Stack, Plan, Apply, Provider, Modul, Ressource, Ressourcengruppe, Übung,
  Sperre (Lock). Plan-Aktionen: anlegen, ändern, ersetzen, löschen.
- Echte Umlaute und ß. Kein Gendern mit Sonderzeichen; „Teilnehmende“ oder
  „Teilnehmer“.
- Was auf der Folie Fragen aufwirft statt zu helfen (Herkunftsdetails,
  Randbemerkungen, interne Namen), gehört in die Sprechernotizen.
- Keine Personennamen in Folien, Notizen oder Grafiken; Rollen nennen, zum
  Beispiel „Trainer“.
- Nichts erfinden: Code und Ausgaben stammen aus geprüften Läufen und sind
  höchstens gekürzt.

### Folienmuster

- Bright (Standard): `<section>` mit `<h1>`, dann `.rows` mit `.row`
  (`.title`, `.text`).
- Dark: `<section class="wcs-dark">` als Auftakt eines Blocks, mit dem
  Kursplan `<ol class="journey">`: erledigte Teile `class="done"`, der
  aktuelle `class="now"` mit `<span class="status accent">Jetzt</span>`.
- Titel: `<section class="wcs-cover">` mit `.cover-text` (Verlaufsfläche,
  Wortmarke nur in Weiß).
- Status: `<span class="status">Wort</span>`, Variante `.accent`; immer Punkt
  und Wort, nie Farbe allein.
- Übungsschritte: `.steps` mit Nummer (`.n`), Aktion (`.do`) und Ergebnis
  (`.see`).
- Grafik: `<section class="figure-slide">` mit einzeiliger Überschrift und
  `<div class="figure"><img src="figures/<name>.svg"
  alt="..."></div>`. Loader und `build.py` ersetzen das `<img>` durch das SVG
  selbst, damit der Text die Inter des Themes nutzt; der Alternativtext wird
  zum `aria-label`.
- Screenshot: `<figure class="shot strip"><img src="img/<name>.png"
  alt="..."></figure>`. Für `dist/deck.html` setzt `build.py` ein `../` vor
  den Pfad, nur im `src` eines `<img>`.
- Keine Icons, kein Fettdruck, keine Kursive, keine Versalien, keine Radien
  außer Kreisen, keine Schatten. Symbole gibt es nur in den Grafiken.

### Grafiken

| Datei | Abschnitt | Inhalt |
| --- | --- | --- |
| `opentofu-flow` | 00 | Code, das Kommando tofu, der Provider, die Azure-API |
| `iac-loop` | 01 | Code und State gehen in den Plan, Apply ändert Azure |
| `pipeline-flow` | 07 | Merge-Request- und main-Pipeline |
| `runner-vm` | 08 | GitLab, zwei Runner auf je einer eigenen VM, die Service Principals |

`figures/draw.py` (nur Python-Standardbibliothek) setzt die Grafiken aus
einfachen Formen zusammen: Dokument, Ordner, Server, Terminalfenster, Wolke,
Pfeile. Die Beschriftungen sind in dieser Fassung deutsch. Für eine Änderung
`figures/draw.py` bearbeiten, dann

```
python3 figures/draw.py             # alle Grafiken
python3 figures/draw.py runner-vm   # nur diese
```

Die Prüfungen vergleichen jede `figures/<name>.svg` mit der Ausgabe des
Skripts. IDs in den SVGs beginnen mit dem Namen der Grafik, weil alle
Grafiken in einem Dokument landen.

Farben: die Kurspalette, also Schrift, Grau und Blau als einziger Akzent, mit
Flächen in #F2F8FF (Azure) und #F2F2F2 (GitLab, Code). Die Grafiken sind
Lehrgrafiken, keine Kundenarchitektur; die Farbsemantik des
Diagramm-Styleguides (Rot unverschlüsselt, Grün verschlüsselt) gilt hier
nicht.

Symbole: Die Azure-Symbole stammen aus der azure2-Bibliothek von draw.io, das
GitLab-Logo aus `images/gitlab-logo.svg` derselben Anwendung (beide aus dem
Programmpaket der draw.io-Desktopanwendung). Das OpenTofu-Symbol ist die Datei
`symbol-only/transparent/SVG/on-light.svg` aus dem offiziellen Repository
github.com/opentofu/brand-artifacts.

## Prüfungen

Im Ordner:

```
python3 -m unittest discover -s tests -v
```

`tests/test_deck.py` prüft Build, Theme, Loader und Grafiken: keine externen
Verweise, lokale Schriften, nur Inter Regular, nur Kit-Farben (ohne
Statusfarben), keine Radien und Schatten, Prüfsummen laut `VENDOR.md`,
Ladereihenfolge der Abschnitte, Aufbau von `dist/deck.html` und der
Einzeldatei, Sprechernotizen auf jeder Folie, Sprachregeln abhängig von
`<html lang>` (im Deutschen keine Du-Form, kein Gendern mit Sonderzeichen),
keine Kundennamen, internen Hostnamen oder GUIDs. Für die Grafiken: gleich
der Ausgabe von `figures/draw.py`, nichts Ausführbares, keine Verweise auf
andere Dateien, nur Kit-Farben plus #F2F2F2, Text ab 20 px, jede Grafik genau
einmal eingebunden. Der Test kennt den Kundennamen nur als SHA-256-Wert, damit
der Name selbst nicht im Repository steht.

`tests/test_slides.py` prüft den Inhalt: Folienzahl pro Abschnitt, Überschrift
und Notizen auf jeder Folie, Übungen in der richtigen Reihenfolge mit Ordner
und Schrittnummern, Begriffe und Kommandos vor der Übung, die sie braucht,
Wortwahl (keine Anrede auf Folien, keine Uhrzeiten, „Übung“ statt „Lab“),
Screenshots vorhanden und genutzt, keine URLs, Tokens oder Testkonten. Die
sprachabhängigen Erwartungen (Begriffe, Tabellenköpfe, Anredewörter) stehen
pro Sprache in der Datei und folgen `<html lang>`.

Optional (`DECK_PDF_CHECK=1`, startet Chrome): Seitenzahl des PDFs gleich der
Folienzahl.
