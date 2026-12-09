# Vendored files

Everything under `vendor/` and `fonts/` is third-party code or font data,
copied unchanged from the npm registry. Nothing is loaded from a CDN at run
time. `tests/test_deck.py` recomputes the SHA-256 of every file listed here
and fails on a mismatch or on an unlisted file.

## Sources

Downloaded 2026-12-01 with the approval of the course owner from
`https://registry.npmjs.org/`; each tarball was checked against the
registry's `dist.shasum` (SHA-1) and `dist.integrity` (SHA-512) before use.

| Package | Version | Tarball SHA-256 | Registry integrity (sha512, base64) |
| --- | --- | --- | --- |
| `reveal.js` | 5.2.1 | 359b575dd51bbda32f89b2fd4c7dc46ad7389a805572158916c29252f7a27333 | r7//6mIM5p34hFiDMvYfXgyjXqGRta+/psd9YtytsgRlrpRzFv4RbH76TXd2qD+7ZPZEbpBDhdRhJaFgfQ7zNQ== |
| `@fontsource/inter` | 5.3.0 | 02034af8d41dcc67ac8eab88f642e129bb8a2e8922abf30229c32725f54d8fd6 | RofMylZmjlJEfELXeNHFWBRcSs75rGU/6bV2S2jfnvv/3rPXPGe0LgUJTklcHZ9lM4OZmAVFhcJPnACfb91A3g== |

reveal.js: pinned to the 5.x line (5.2.1 is its last 5.x release; the
registry's `latest` tag is 6.0.2, not used). Licence MIT, `vendor/reveal.js/LICENSE`.
Taken from the package: `dist/reveal.js`, `dist/reveal.css`, `dist/reset.css`,
`plugin/notes/` (`notes.js`, `speaker-view.html`), `plugin/markdown/markdown.js`.
No source maps, no bundled themes, no other plugins.

Inter: Regular (400) only, subsets `latin` and `latin-ext`, WOFF2. Licence
SIL OFL 1.1, `fonts/inter/LICENSE.txt`. The WCS design kit ships no font files.

## Updating

Download the new tarball into an empty directory, verify it against the
registry metadata, replace the files, regenerate the table below with
`sha256sum`, and update the versions above.

## reveal.js files

| File | SHA-256 |
| --- | --- |
| `vendor/reveal.js/LICENSE` | 34014800f4126ac2525e224166f099f26628612e95c41f76d70841b63138c989 |
| `vendor/reveal.js/dist/reset.css` | 1aa8e84c9cabcbfe4d95b19879fe48b9c2c5e6d54574cbe679bc22edb9fe12b6 |
| `vendor/reveal.js/dist/reveal.css` | 68f915a11ebf7203c0446576b7e952ff61c5dd02134a8a226ffaf62ed42136d2 |
| `vendor/reveal.js/dist/reveal.js` | 46538b52db48724192f59bf46f5e851a18e302777c46f4a34c32709d010d6a29 |
| `vendor/reveal.js/plugin/markdown/markdown.js` | daef024c44fe63d26ac0a403cd1e2442dd3d15c0a46ad271ecbd11ffb8197215 |
| `vendor/reveal.js/plugin/notes/notes.js` | df1201d19d03241a2897d39c3d38768177df1cbd4bde06327b321cb83461ae89 |
| `vendor/reveal.js/plugin/notes/speaker-view.html` | dee46abb809215895af5a51fd388a14bb06a66e4d17ec9f66c87b7d1264e4873 |

## Inter files

| File | SHA-256 |
| --- | --- |
| `fonts/inter/LICENSE.txt` | 3b0a5fca3d17942cde889069889dedbbbd075e9b599968c82a95f4d944e9b345 |
| `fonts/inter/inter-latin-400-normal.woff2` | 8909904ab6c872eb994093482a88a28eca2cd95912d7b6fecd72103b0dc07edc |
| `fonts/inter/inter-latin-ext-400-normal.woff2` | 6744a7f509ebc6ab220a6cd4ea77e898adf014f03d88dcda5d45d8a9feefb4e9 |
