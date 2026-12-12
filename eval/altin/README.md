# Gold set (altın set) for the reading race

A reference document: what the first gold set is, how it was built, how to
score a reader against it. Step 1 of the plan in
`notes/2026-12-11-degerlendirme/degerlendirme.md` ("Ne ekleyelim, hangi
sırayla?"); step 2, the race between readers, uses it.

Built 2026-12-12. Ten pages, every reference text from two independent
sources, every disagreement kept as a dispute for the owner to decide.

## Where things are

| What | Where | In git |
|---|---|---|
| Code, tests, this file | `eval/altin/` | yes |
| Page images, region boxes, crops, source texts, references, dispute crops, Antigravity's raw output, scores | `arsiv/altin-set/` in the main checkout | no (`/arsiv/` is ignored; neither book's pages or text may enter git) |
| Scratch | `~/dev/mmdemirbas/atolye/tmp/altin-set/` | no |

`eval/` is new: `python-tools/` holds tools the Go pipeline calls, while this is
measurement that the pipeline never runs.

Layout of `arsiv/altin-set/`:

```
pages/<page>.png              page image (Anfas: 300 dpi render; Riyaz: native 632 ppi 1-bit scan)
regions/<page>.json           region annotation (schema below)
crops/<page>/<region>.png     region crops; <region>-b<k>.png reading bands
lines/<page>.json             line boxes from the ink profile (bands only; merged lines happen)
sources/glyph/<page>.txt      source: PDF glyph ids (Anfas)       + .meta.json glyphs per route
sources/claude/<page>.txt     source: Claude's reading of the crops (all ten pages)
sources/gemini/<page>.txt     source: Gemini via Antigravity (Riyaz), see "Gemini" below
antigravity/                  the hand-off: BRIEF.md, regions.md, in/ crops, out/ raw output
riyaz-ar/riyaz-ar-{1,2}.txt   witness text (see "Third source")
reference/<page>.json         merged reference with disputes (merge.py)
answers.json                  the owner's answers to the decisions (review page)
final/<page>.json             the reference score.py reads: answers applied (apply.py)
disputes/<page>/dNNN.png      crop of the printed line holding each dispute
scores/*.json                 sanity scores
```

## The ten pages

| Page id | Book, PDF page (printed) | Why |
|---|---|---|
| `anfas1-200` | Anfas1.pdf p.200 (٢٠٥) | Mandatory: two-column block of sayings with full harakat above a commentary; the page the May spike's reference got wrong |
| `anfas2-569` | Anfas2.pdf p.569 (٥٧٢) | Plain commentary: one full-page prose block, 29 lines, 25 honorific glyphs |
| `anfas1-011` | Anfas1.pdf p.11 (١٦) | Front matter: two-line section title, hadith quotes in the Quran face inside ﴿﴾, numbered footnotes under a rule |
| `anfas2-400` | Anfas2.pdf p.400 (٤٠٣) | Section start: a one-line section heading in Koufi 20 pt, then sayings in two columns and their sources |
| `anfas1-389` | Anfas1.pdf p.389 (٣٩٤) | Densest harakat in the book (0.65 marks per letter in the saying lists), 17 sayings in two columns |
| `anfas1-305` | Anfas1.pdf p.305 (٣١٠) | Most varied honorifics (ﷺ ×12, ﵃ ×5, ﵁, ﵇) and a Quran verse in ﴿﴾ with its sura reference |
| `riyaz-116` | Riyaz p.116 (١١٦) | Standard page: hadith 157-158 with harakat, a gloss, eight footnotes under a rule |
| `riyaz-121` | Riyaz p.121 (١٢١) | Opens باب ١٧ mid-page (two-line heading), verses in ﴿﴾ with sura refs, hadith 168, footnotes |
| `riyaz-130` | Riyaz p.130 (١٣٠) | Opens باب ٢٣ at the top; almost all Quran verses (eight quotations), ayah-end glyphs, footnotes with ﷾ |
| `riyaz-139` | Riyaz p.139 (١٣٩) | Footnote-heavy: nine footnotes fill the lower half under a long hadith |

The Anfas pages were picked by per-page features read from the PDF (faces,
sizes, honorific glyph ids, mark density; `atolye/tmp/altin-set/cand.py`),
then looked at. The Riyaz pages were picked from contact sheets of all 761
pages at 20 dpi and a closer look at eight candidates.

## Region schema (`regions/<page>.json`)

```json
{"page": "anfas1-200", "image": "pages/anfas1-200.png", "dpi": 300,
 "source": {"file": "example/Anfas1.pdf", "page": 200, "kind": "born-digital"},
 "regions": [{"id": "r01", "type": "header", "order": 1, "box": [490, 640, 1965, 725]}]}
```

- `box`: `[x0, y0, x1, y1]` in page-image pixels.
- `type`: `header` (running head), `page-number`, `heading` (chapter, باب or
  section title; added to the brief's list because section starts are one of
  the layouts asked for), `matn` (hadith or saying block), `verse` (standalone
  verse block; none on these pages: every verse is inline), `body`,
  `footnote`, `separator` (rules, asterisk lines; no text), `other`.
- `order`: reading order. A two-column saying block is two `matn` regions,
  right column first. Separators carry an order for layout but are not text.

Boxes were drawn by hand from the page images, snapped to line positions (for
Anfas from the PDF's glyph boxes, for Riyaz from the ink profile).

## Text files

Every source and every reader output uses one plain-text form (`textfile.py`):

```
### r01
first printed line of region r01
### r02
...
```

One block per region id, one line per printed line. A reader can instead
write `PAGE.json` with `{"regions": [{"id"?, "type"?, "order", "box"?, "text"}]}`;
the scorer matches its regions by id, else by box overlap (IoU >= 0.5).

## Sources

### Anfas: PDF glyph ids + Claude

Source 1 is `glyph_source.py`: it imports `print_text.py` from
`11111-hadis/hadis-book/scripts` read-only (no bytecode written; that repo's
`git status` stayed clean) and runs its glyph-id table and line speller over
every annotated region. `print_text.py` itself reads only the saying lists,
so the adapter fills what its table does not cover; each glyph's route is
counted in `sources/glyph/<page>.meta.json`:

| Face | Route |
|---|---|
| Traditional Arabic (regular), and bold digits/brackets | `print_text.GLYPHS` by glyph id |
| AGA Arabesque | `HONORIFICS` in the adapter: 72 ﷺ, 87 ﵁, 88 ﵇, 92 ﵃, 12 ﴿, 11 ﴾, read off outlines rendered at 900 dpi |
| Al-QuranAlKareem | `print_text.QURAN_RUNS` if listed, else `[?]` |
| Traditional Arabic Bold (letters), Monotype Koufi, Times, Arial | the PDF text layer's code points, words split at geometric gaps |

Source 2 is Claude reading the region crops at full resolution. Order kept
independence: all six Anfas pages were read and saved before the glyph source
was run on any of them.

### Riyaz: Claude + Gemini (Antigravity)

Source 1 is Claude reading the crops. Source 2 is Gemini 4 Carbon through the
owner's Antigravity agent (`agy` provider on the ajans board, delegation
`01M9KH6JFEGDX1E4JE6CKS1K13`), given the region crops and
`antigravity/BRIEF.md` (exactly as printed, harakat kept, no normalisation,
printed line breaks, one block per region, no OCR tools or web, stay in its
directory). Its four files are older than Claude's four (file times
00:55-01:00 vs 00:59-01:00, each Gemini page earlier than the same Claude
page), so neither saw the other.

`sources/gemini/` is `antigravity/out/` with one change: the brief's
honorific list lacked ﷾, so Gemini wrote the glyph as `[سبحانه وتعالى]` as
the brief told it to; those three spots are written as ﷾ (U+FDFE). The raw
output stays in `antigravity/out/`.

### Third source for hadith text: a witness

`riyaz-ar/riyaz-ar-1.txt` is text extracted (`textutil`) from
`ilim/hadis/Riyaz Kitap/Riyaz AR/Riyaz AR 1.doc` in the owner's Drive: a
digital Riyad as-Salihin with partial harakat and spelled-out honorifics;
where it came from before the Drive is not recorded. It is not a source of
the reference. For a `letters` or `honorific` dispute inside a `matn` region,
`merge.py --witness` adds its wording at that spot (harakat stripped, located
by alignment) as an extra candidate. On these pages it added one
(`riyaz-139`: يجئ for يَجِيءَ / يَجِىءَ).

## Merge and disputes (`merge.py`)

Both sources are put in canonical form (below) line by line and compared word
by word. Agreement is accepted. A disagreement is not resolved: the reference
keeps the base source's text at that spot (glyph for Anfas, Claude for Riyaz)
and records a dispute:

```json
{"id": "d004", "start": 112, "end": 117, "line": 1, "kind": "harakat",
 "candidates": {"glyph": "...", "claude": "..."}, "crop": "disputes/anfas1-200/d004.png",
 "group": "<candidates sorted, joined>"}
```

Offsets are into the region's `text` (canonical lines joined by `\n`). Kinds:
`spacing` (same characters, split differently), `harakat` (same letters),
`honorific` (same letters apart from honorific glyphs), `unread` (one source
wrote `[?]`, so the other stands alone there), `letters` (everything else,
including a missing word). Disputes with identical candidates share a `group`:
one decision for the owner, applied to all of them.

### Disagreements per page

| Page | Disputes | Decisions (groups) | Kinds | Reference chars inside disputes |
|---|---|---|---|---|
| anfas1-200 | 15 | 12 | spacing 7, harakat 5, letters 3 | 5.9% |
| anfas2-569 | 31 | 5 | harakat 28, letters 2, honorific 1 | 11.9% |
| anfas1-011 | 5 | 5 | unread 2, letters 1, harakat 1, spacing 1 | 12.5% |
| anfas2-400 | 10 | 10 | letters 5, harakat 4, spacing 1 | 7.9% |
| anfas1-389 | 13 | 10 | harakat 7, letters 6 | 7.5% |
| anfas1-305 | 17 | 9 | harakat 6, honorific 5, letters 4, spacing 1, unread 1 | 6.0% |
| riyaz-116 | 4 | 4 | harakat 4 | 1.3% |
| riyaz-121 | 11 | 5 | harakat 10, letters 1 | 3.0% |
| riyaz-130 | 4 | 3 | harakat 3, unread 1 | 0.7% |
| riyaz-139 | 7 | 5 | harakat 6, letters 1 | 2.0% |
| **all** | **117** | **68** | | |

What the Anfas disputes are, by cause (read from the lists, not counted per
cause):

- The Allah ligature: the glyph table spells it اللّٰه (shadda + dagger alif),
  Claude wrote الله. 27 of the 31 disputes on `anfas2-569`, 37 across the six
  Anfas pages; one decision per spelling pair.
- Text-layer route errors on the bold and Koufi faces: final م dropped
  (حم → ح, علوم → علو), ه read as ى or و (هق → ىق, صححه → صححو), ف read as غ in
  the running head (الأنغاس), spaces inside bold words (ص ححه).
- Quran-face runs the glyph table does not list: `[?]`, so on `anfas1-011`
  the two hadith quotes and the gloss inside one of them, and on `anfas1-305`
  the Yusuf 22 verse, rest on Claude's reading alone (`unread`).
- Real reading differences: missing or extra harakat on single words
  (أَصَبْتمْ / أَصَبْتُمْ, يحِبَّهُ / يُحِبُّهُ, عَشَائِرُكُم / عَشَائِرِكُم).
- Honorific 92: Claude read ﵄ (anhuma) from context (two people named); the
  glyph's outline at 900 dpi reads رضي الله عنهم, ﵃. Six spots, one decision.

The Riyaz disputes are almost all one haraka: whether اللهِ carries a kasra
(Gemini noted it sits low, near the next line), kasra under إلا, final
harakat. Letters: ى vs ي in يجيء and أي (Gemini says the print is dotless in
`riyaz-121` footnote ٦).

## The owner's decisions (`review.py`, `apply.py`)

The 68 decisions are settled by the owner on his phone, then applied.

**Review page.** `./ctl review` (the ajans board starts it as a service,
`ajans.toml`) runs `review.py` on 127.0.0.1:5470 over the main checkout's
`arsiv/altin-set`; the board reaches it over the tailnet. One screen per
decision (`decisions.py`: one dispute group on one page, id
`<page>/<sha1(group)[:10]>`), all text in Turkish: the line crop (a 3x strip
centred on the spot's estimated place, the whole line, a zoom sheet), the
context, each reading in Scheherazade New (or Amiri) with the differing
letters highlighted, and a "Fark nerede?" box naming each differing letter
and its marks (şedde, küçük elif, esre ...) with the letter shown alone at
64 px. Choices: one button per reading, "Başka..." (type the form; a mark
palette and a letter-by-letter breakdown help), "Emin değilim". A source that
wrote `[?]` is shown but cannot be chosen. The fonts are not in git: the
server reads them from `~/Library/Fonts` (or `/Library/Fonts`) when the page
asks for `font/scheherazade.ttf` or `font/amiri.ttf`, so the phone needs
neither installed.

**Answers** (`answers.py`) go to `answers.json` on every tap: under a thread
lock and an flock, written to a temporary file in the same folder and renamed
over the old one, so a crash mid-write leaves the previous answers whole and
two quick taps cannot lose an update. The page sends one answer at a time, in
tap order, and moves on only when the Mac has confirmed the save.

**Apply** (`uv run eval/altin/apply.py arsiv/altin-set`, or the button on the
page's last screen) writes `final/<page>.json` from `reference/` and the
answers, and prints how many decisions and disputes were settled. A chosen
reading or typed form replaces every member of the group (in canonical form;
open disputes' offsets are moved to match); "Emin değilim", no answer, or a
reading that is no longer a candidate leave the spot disputed and out of
scoring. Every region text in `final/` is then put into the lafz convention
(see Normalisation). `reference/` and `answers.json` are never changed, so a
re-run starts from the same input; with no answers `final/` equals
`reference/` with the lafz convention applied.

**Whom his choices agreed with** (64 candidate choices, from `answers.json`;
base source first):

| Book | Kind | Base won | Other won |
|---|---|---|---|
| Anfas (glyph vs Claude) | harakat | glyph 22 | Claude 0 |
| Anfas | honorific | glyph 2 | Claude 0 |
| Anfas | letters | glyph 2 | Claude 11 |
| Anfas | spacing | glyph 0 | Claude 9 |
| Anfas | unread | glyph 0 | Claude 2 |
| Riyaz (Claude vs Gemini) | harakat | Claude 8 | Gemini 5 |
| Riyaz | letters | Claude 0 | Gemini 2 |
| Riyaz | unread | Claude 1 | Gemini 0 |

Plus 3 typed: `anfas2-569` running head الأنفاس (glyph had الأنغاس, Claude
nothing), `riyaz-116` نَجِيحٍ (neither source had it), and `anfas1-389`
running head المشددة الأنفاس (the merge had bundled the ش/ذ letter
difference with the book name's presence, so neither reading was whole; see
`RESULTS-2026-12.md` "Notes on the gold set"). One "Emin değilim" stays open
and out of scoring: `anfas1-011` (hadith gloss, unread). The other,
`anfas1-389` وَأَسمَنُها, the owner settled without sukun on 2026-12-12 after
Gemini's independent Anfas reading agreed with the glyph source.

## Transcription policy (owner, 2026-12-12)

The rules he applied while settling the decisions; the gold follows them.

1. **The print as printed.** No corrections at this stage. Where the print
   lacks a shadda or a haraka that grammar needs, the gold lacks it too, and
   a reader that supplies the right mark is wrong here. Corrections are a
   later pipeline stage.
2. **Spacing as printed.** Where the print has no space, the gold has none.
3. **The lafz of Allah is always اللّٰه** (shadda + dagger alif), because the
   print draws the ligature with those marks and not every font has the
   ligature glyph. This is an encoding convention, not a reading;
   `norm.lafz` applies it everywhere (Normalisation).
4. **Running head:** in print the section title comes first and the book name
   (الأنفاس) after it. Where a reader moved the book name ahead of the section
   title, that spot is empty.

## Normalisation (`norm.py`, the one place)

1. Unicode NFC.
2. Presentation forms (U+FB50-U+FDFF, U+FE70-U+FEFF) folded with NFKC one
   character at a time, except honorifics (U+FD40-FD4F, ﷺ ﷻ ﷾ ﷿, U+0610-0613),
   ornate brackets ﴿﴾ and ﷽, which stay as they are.
3. Tatweel removed.
4. Digits: Arabic-Indic and Extended Arabic-Indic become ASCII.
5. Dashes (U+2010-2015, U+2212) become `-`.
6. Lam-alif: a vowel mark or shadda after the bare alif of لا moves onto the
   lam (لاَ → لَا); the print cannot tell them apart. Tanwin and marks after
   أ إ آ stay.
7. Whitespace: runs (line breaks included) become one space; a space next to
   punctuation or between a digit and a non-digit is removed.

Not folded: hamza forms, ى/ي, ة/ه, quote styles, the Arabic comma.

**Lafz convention, after canonical (`norm.lafz`, `lafz_tagged`).** A word is
a maximal run of Arabic letters and harakat. If its letters are الله, والله,
فالله, بالله, تالله, وبالله, وتالله, فبالله, لله, ولله or فلله, the marks after
the lam before the final ه become exactly U+0651 U+0670 (shadda, dagger
alif). Marks on ه (the case vowel) and on other letters stay: لِلَّهِ →
لِلّٰهِ. اللهم, اللهب, اللهو, له, كلله are left alone; ﷲ arrives already folded
to الله by step 2. It is idempotent. It stays outside `canonical()` on
purpose: merge groups, decision ids (`sha1(group)`) and the keys of
`answers.json` derive from canonical candidate texts, so changing
`canonical()` would orphan the owner's answers. `apply.py` applies it to
`final/`; `score.py` to the reference and the output.
"Harakat" for CER-without-harakat: U+064B-U+065F, U+0670 (dagger alif),
U+06D6-U+06ED (Quranic marks, including the ayah-end ۝).

## Metrics (`score.py`)

```
uv run eval/altin/score.py arsiv/altin-set <reader dir> [--pages ...] [--json out.json] [--reader-name NAME] [--ref final|reference]
```

- **CER** (with harakat): edit distance between canonical reference and
  output, divided by the reference character count, summed over regions and
  pages.
- **CER-noharakat**: the same after removing harakat on both sides.
- **Lafz spelling is not charged.** Reference and output both get the lafz
  convention after canonical form, so an output writing الله, ﷲ or اللَّه
  matches اللّٰه; the case vowel on its ه still counts in CER. The convention
  adds two characters per lafz to the reference's count.
- **Honorifics**: reference honorific glyphs the alignment pairs with the same
  glyph, out of all; plus the count of honorific glyphs in the output where
  the reference has none. A spelled-out honorific counts as a miss.
- **Order**: over all pairs of matched text regions (not header, page number
  or separator), the share whose relative order in the output agrees with the
  reference (a Kendall-tau agreement rate). 1.0 = same order; n/a with fewer
  than two such regions.
- **Disputes are left out**: their characters and the spaces next to them do
  not count, edits inside them are free, and so are insertions touching them
  (a mask-aware edit distance; `align()` in `score.py`). A `harakat` dispute is
  left out of CER only.
- **Readers that built a page are flagged.** The reader's source name (the
  reader directory's name, or `--reader-name`) is checked against each page's
  `sources`; a page it was merged from is marked `BUILT-BY-READER` in the
  table, `built_by_reader` in `--json`, and a closing line says its score
  there is an upper bound (see Limits).
- Unmatched reference region: all its characters count as deleted. Unmatched
  output region: all its characters count as inserted.

Tests: `task eval:altin:test`. `test_altin.py` (75 cases) pins each
normalisation rule and the lafz convention (every skeleton, the non-matches,
ﷲ, idempotence, tags), the dispute finder and each metric on hand-made
strings; `test_review.py` (26) pins decisions and their Turkish mark names, applying
answers (groups, offsets, inserted and deleted words, stale answers, open
disputes moved by the lafz convention, the real set reproduced with no
answers), the answer file under concurrent threads,
processes and HTTP taps, a crash mid-write, and the server's refusals.

## Sanity run

Scoring each page's base source against its own reference, disputes left out
(`arsiv/altin-set/scores/`):

| Reader | Pages | Chars scored | CER | CER-noharakat | Honorifics | Order |
|---|---|---|---|---|---|---|
| glyph source | 6 Anfas | 7,837 | 0.00% | 0.00% | 74/74, 0 false | 1.00 |
| Claude | 4 Riyaz | 9,527 | 0.00% | 0.00% | 25/25, 0 false | 1.00 |

0.00% is what this run should give: the base source supplies the reference
text outside disputes, so the run checks the plumbing (regions, canonical
form, masks, matching), not the reader. Before two fixes it did not: an empty
dispute let the aligner charge the words after it, and a space beside a
disputed word was charged; both are now covered by tests. Both runs are
flagged `BUILT-BY-READER` on every page, as they should be; see Limits for
which reader can be scored cleanly where.

## Readers for the race (`readers/`)

Runners that score a reader against this set; results in
`RESULTS-2026-12.md`. Each local runner reads the region crops (not
separators) and writes `ARSIV/readers/<reader>/<page>.txt` plus a
`.meta.json` with per-region seconds and settings; heavy steps go through the
ajans heavy-run gate.

| File | What |
|---|---|
| `readers/paddleocr_vl.py` | PaddleOCR-VL-1.8 via Transformers on MPS (pinned versions in its header) |
| `readers/qari.py` | Qari-OCR v0.3 as mutercim's `python-tools/qari-ocr/server.py` ran it (removed from mutercim on 2026-12-12; this runner is self-contained) |
| `readers/ocrtool/` | Go: the crops through mutercim's own `ocr` tool and `ocr.PostProcess`, into `OUT/raw/` and `OUT/filtered/` (`go run ./eval/altin/readers/ocrtool ARSIV OUT`) |
| `readers/strip_html.py` | Qari's output with its HTML markup removed (second row) |
| `readers/score_race.sh` | `score.py` per reader and book into `ARSIV/scores/race-2026-12-12/` |
| `readers/race_table.py` | the results table from those json files |
| `readers/error_classes.py` | word-level differences by kind (harakat, letters, honorific, ...) |

## Rebuild

```
A=arsiv/altin-set
uv run eval/altin/crop.py $A <page> [--band-lines N]
uv run eval/altin/glyph_source.py $A ~/dev/mmdemirbas/11111-hadis/hadis-book/scripts anfas1-200 ...
uv run eval/altin/merge.py $A <anfas page> --base glyph --other claude
uv run eval/altin/merge.py $A <riyaz page> --base claude --other gemini --witness $A/riyaz-ar/riyaz-ar-1.txt
./ctl review                                  # the owner answers on his phone
uv run eval/altin/apply.py $A                 # final/ from reference/ + answers.json
uv run eval/altin/score.py $A <reader dir>
```

The Anfas PDFs come from `example/` (identical by SHA-1 to the copies in
11111-hadis). The Riyaz images were taken with
`pdfimages -png -f N -l N "<Drive>/ilim/hadis/Riyazu's-Sâlihîn Şerhi 160x240.pdf"`,
reading the owner's file only.

## Limits and open points

- Until the owner answers, the reference text inside a dispute is the base
  source's version, `[?]` included; it is masked, not scored.
- **mutercim's own output must follow the lafz convention too.** اللّٰه with
  shadda + dagger alif is the owner's requirement for the pipeline's output,
  not only an eval rule; the scorer forgives the spelling, the product must
  not rely on that.
- Two sources per page, both models or model-adjacent for Riyaz (Claude and
  Gemini). Where both read a haraka the same wrong way, nothing flags it.
- **No page scores Claude cleanly.** Claude was a source on all ten pages
  (Anfas: glyph reader + Claude; Riyaz: Claude + Gemini). Where Claude agreed
  with the other source its text was accepted unchecked, so a Claude score on
  this set is an upper bound on every page. Gemini can be scored cleanly on
  the six Anfas pages; the glyph reader only on the Riyaz pages, which it
  cannot read. `score.py` flags every page a reader helped build.
- `lines/` boxes merge lines whose harakat touch; dispute crops therefore cut
  a strip at the line's proportional position, with half a line of margin.
- Page images are rendered (Anfas, 300 dpi gray) or native (Riyaz, 632 ppi
  1-bit). Box coordinates are in those pixels.
