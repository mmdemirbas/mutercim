# Reading race, December 2026: results

Step 2 of the plan: which reader turns these Arabic book pages into text
closest to the print. This page is a results record (look things up in it);
the gold set it measures against, and how it was built, is in `README.md`.

**Scope.** 10 pages from 2 books: 6 from Anfas (born-digital PDF, rendered at
300 dpi) and 4 from Riyaz (1-bit scans at 632 ppi). References are
`arsiv/altin-set/final/` with the owner's answers applied and the lafz
convention (commit `8dad689`). Run on 2026-12-12 on an M1 Max with 64 GB.
Every number below is for these 10 pages and nothing wider.

## Results

Every reader read the same unit: the gold set's region crops
(`crops/<page>/<region>.png`, separators left out), so layout is not part of
the measurement. Since every output carries the gold's region ids, **Order is
100% by construction** and says nothing here.

| Reader | Book | Pages | Chars | CER | CER-noharakat | Honorifics | False honorifics | Built by reader |
|---|---|---:|---:|---:|---:|---:|---:|---|
| PaddleOCR-VL-1.8 | Anfas | 6 | 8,548 | 5.25% | 4.58% | 62/80 | 1 | no |
| PaddleOCR-VL-1.8 | Riyaz | 4 | 9,768 | 3.71% | 2.02% | 16/28 | 0 | no |
| PaddleOCR-VL-1.8 | all | 10 | 18,316 | 4.43% | 3.30% | 78/108 | 1 | no |
| Qari v0.3, raw | Anfas | 6 | 8,548 | 191.11% | 203.56% | 0/80 | 0 | no |
| Qari v0.3, raw | Riyaz | 4 | 9,768 | 168.61% | 182.77% | 0/28 | 0 | no |
| Qari v0.3, raw | all | 10 | 18,316 | 179.11% | 193.17% | 0/108 | 0 | no |
| Qari v0.3, HTML removed | Anfas | 6 | 8,548 | 71.00% | 69.16% | 0/80 | 0 | no |
| Qari v0.3, HTML removed | Riyaz | 4 | 9,768 | 81.58% | 71.66% | 0/28 | 0 | no |
| Qari v0.3, HTML removed | all | 10 | 18,316 | 76.64% | 70.41% | 0/108 | 0 | no |
| Gemini (Antigravity) | Anfas | 6 | 8,548 | 0.19% | 0.08% | 74/80 | 0 | no |
| Gemini (Antigravity) | Riyaz | 4 | 9,768 | 0.15% | 0.04% | 28/28 | 0 | **4 of 4: upper bound** |
| glyph-id reader | Anfas | 6 | 8,548 | 1.42% | 1.10% | 80/80 | 0 | **6 of 6: upper bound** |
| Claude | Anfas | 6 | 8,548 | 0.61% | 0.47% | 74/80 | 0 | **6 of 6: upper bound** |
| Claude | Riyaz | 4 | 9,768 | 0.16% | 0.03% | 28/28 | 0 | **4 of 4: upper bound** |

Scored against the gold as of the owner's last two answers (2026-12-12,
afternoon): the `anfas1-389` running head now ends in الأنفاس and its one
"unsure" spot is settled without sukun. The first published table predates
them; its Anfas numbers were 0.28% for Gemini, 0.50% for Claude, 1.50% for
the glyph reader, 5.32% for PaddleOCR-VL and 64.08% for Qari without HTML.

Read the flags before the numbers. A reader that built a page's reference
had its text accepted unchecked wherever it agreed with the other source, so
its score there is an upper bound, not a measurement. Clean cells: every
PaddleOCR-VL and Qari cell, and Gemini on Anfas. Gemini on Riyaz, Claude
everywhere and the glyph reader are bounds. CER can pass 100%: insertions
count, and Qari's loops insert more characters than the reference holds.

Metrics are `score.py`'s (README "Metrics"): edits over reference characters,
summed over regions and pages; spots the owner left open are masked.

**A masked spot excuses whatever a reader wrote there, however long.**
Measured when the owner settled the one-word spot on `anfas1-389`: Qari's
CER on that page went from 287% to 485%, because about 2,350 characters of
a token-cap loop had been sitting inside the masked span. One open spot is
left (`anfas1-011`, the hadith gloss); Qari's and PaddleOCR-VL's numbers
there may still be understated. `score.py` should cap what a masked span
absorbs before the next race.

## How each reader ran

| Reader | Version | Settings | Seconds per page (mean, range) |
|---|---|---|---|
| PaddleOCR-VL-1.8 | `PaddlePaddle/PaddleOCR-VL-1.8` rev `104b2c07`, 0.9B, 1.83 GB safetensors (HF cache) | Transformers route from the model card: `transformers==5.25.0`, `torch==2.15.0`, device MPS, float32, task prompt `OCR:`, `max_pixels` 1280·28·28 (about 1.0 Mpx), greedy, `max_new_tokens` 4096 (no region reached it) | Anfas 301 (109–413), Riyaz 562 (510–650); 2.7–3.3 tokens/s |
| Qari v0.3 | `NAMAA-Space/Qari-OCR-v0.3-VL-2B-Instruct` rev `dabe11e3`, 2B (Qwen2-VL), 4.42 GB | as `python-tools/qari-ocr/server.py` runs it: its prompt verbatim, `torch_dtype="auto"` (bfloat16), `max_new_tokens` 2000, `transformers==4.57.6` (the project's `<5` range), `torch==2.15.0`, `qwen-vl-utils==0.0.14`; device MPS; `max_pixels` 2560·28·28 (about 2.0 Mpx, see below); greedy | Anfas 377 (138–661), Riyaz 749 (411–1484); 6–8 tokens/s |
| Gemini | Gemini 4 Carbon (`gemini-4-carbon`) through Antigravity (`agy` provider), ajans delegation `01M9MHBXCVYP7ZNQPZYSFF8GKN` (Anfas) and `01M9KH6JFEGDX1E4JE6CKS1K13` (Riyaz, the gold source) | the Riyaz brief, with only the page description changed (`readers/antigravity-anfas/BRIEF.md`): exactly as printed, no added harakat, printed line breaks, no OCR tools or web, stay in the folder | about 140 wall-clock seconds per page (6 pages, 14 minutes from delegation to the last file); not comparable with the local runs |
| glyph-id reader | `sources/glyph` (README "Anfas: PDF glyph ids + Claude") | reads the PDF, not the image; Anfas only | n/a |
| Claude | `sources/claude` | gold source on all 10 pages | n/a |

Timing caveat: the local runs went through the heavy-run gate at nice +10
while the Mac's load average stood between 40 and 200, so seconds per page are
fit for comparing the two local models with each other on that day, not as
speeds on an idle machine.

Why Qari's `max_pixels` differs from its checkpoint (12.8 Mpx): a Riyaz crop is
up to 9.6 Mpx, about 49k vision patches under full attention, which does not
fit. 2.0 Mpx brings Riyaz to about 290 ppi, near the 300 dpi pages mutercim's
own pipeline feeds Qari, and leaves the 300 dpi Anfas crops (at most 2.2 Mpx)
almost untouched. A check with float32 and with the model card's own prompt
on two regions is noted under "Checks".

## Error classes per reader

Counted by `readers/error_classes.py` (word-level stretches, open disputes
left aside). Book text is quoted a word or two at a time.

**PaddleOCR-VL-1.8**
- *Rule lines read as text.* The running head's horizontal rule comes out as a
  row of `_` or `.`: about 248 of its 454 Anfas edits (counted against the
  first gold; 449 now), so Anfas CER without them is about 2.4%. A post-processing step can remove it.
- *Honorific glyph confusion.* ﵁ (radiya Allahu anhu) read as ﷺ: 26 stretches;
  this is most of the 30 missed honorifics.
- *Dropped marks*, the largest class by count on Riyaz: shadda (مُتَّفَقٌ →
  مُتَفَقٌ), whole words left bare (الثَّانِي → الثاني), tanwin alif marks.
- *Letters*, sometimes changing the meaning: قَبَّلْتُكَ → قَتَّلْتُكَ, ضَلَالَةٌ →
  ضَالَاةٌ, ينتزع → يتزع.
- *Punctuation and numbering*: the `)` after saying numbers and « » quotes
  dropped.
- *Invented*: two Riyaz page numbers written as LaTeX (`\( = [130] \)`), one
  page number read 117 for 116.
- Never hit its token cap; no repetition loops.

**Qari v0.3**
- *HTML markup*: about 2,600 tags (`<i>`, `<u>`, `<b>`, `<p>`, `<br>`, headings).
  mutercim's `ocr` stage passes Qari's text on unchanged, so the raw row is
  what the pipeline would get; the second row removes the markup
  (`readers/strip_html.py`).
- *Repetition loops*: 11 of 57 regions ran to the 2000-token cap, including a
  page-number region that produced 2,572 characters.
- *Honorific glyphs replaced by invented words*: 0 of 108 kept; ﷺ comes out as
  a plain word (شَّيْءٌ 23 times, also صَلَّاتَهُ, اللّٰه).
- *Numbers invented*: saying numbers such as `1530)` become `٢٢ (١)`.
- Between those, short regions read largely right with harakat; the errors
  above dominate the score.

**Gemini (Antigravity), Anfas, clean**
- *Marks the print lacks*, against the transcription policy: أُمَّتي → أُمَّتِي,
  عَدُوٌ → عَدُوٌّ.
- *Dropped or moved marks*: بَعْضَاً → بَعْضاً, أُبَيَّاً → أُبَيّاً, مَصايِدهُ →
  مَصايدِهُ (9 harakat stretches in all).
- *Honorific*: ﵃ read as ﵄ six times; Claude made the same reading, and the
  owner decided ﵃ from the glyph's outline.
- No invented text, no dropped words.

**glyph-id reader (bound)**: text-layer route errors on the bold and Koufi
faces (final م dropped, ف read as غ in the running head), spaces inside bold
words, and Quran-face runs it cannot read (`[?]`). Its honorifics are 80/80.

**Claude (bound)**: single harakat (أَصَبْتمْ → أَصَبْتُمْ, a mark the print
lacks), ﵃ → ﵄ six times, ى/ي on two Riyaz words.

## Notes on the gold set

- **`anfas1-389` r01 had lost a word the print has (fixed).** The running
  head ends in الأنفاس. The merge had bundled two differences into one
  decision: the glyph source's المذددة الأنغاس (ش read as ذ, ف as غ) against
  Claude's المشددة, which lacked the book name because Claude had moved it to
  the front. Neither reading was whole; the owner chose المشددة for the
  letter and the book name went with the other reading. He then confirmed
  المشددة الأنفاس, recorded as a typed answer. A decision whose two readings
  each carry part of the truth is a review-page hazard: the page should show
  when one group spans two separate differences.
- The owner's "unsure" spot in `anfas1-389` (وَأَسمَنُها) is settled without
  sukun, as the glyph source and Gemini (independent on Anfas) read it.

## What was not run, and why

- **PaddleOCR-VL-1.8 page-level** (PP-DocLayoutV4 layout, then the VLM on its
  own blocks): the Apple Silicon route of the PaddleOCR docs (PaddlePaddle
  3.3.1 CPU engine, `paddleocr[doc-parser]==3.8.0`, `pipeline_version="v1.8"`)
  installed and loaded (models: 1.9 GB in `~/.paddlex`), but after 23 minutes
  it had used 5 CPU-minutes on its first page and not finished it, under a load
  average of about 140. It was stopped; no row. The docs' faster route,
  an MLX-VLM server for the VLM stage, lists PaddleOCR-VL-1.6 and was not tried
  for 1.8.
- The glyph-id reader has no Riyaz row: it reads the PDF's glyphs and Riyaz is
  a scan.

## Checks

- Process list before and after each run: no process of these runs left.
  The first Qari run was cut off by a 2-hour session limit during
  `anfas1-305`; the resumed run read that page and the rest (its seconds are
  the resumed run's), and no Qari process outlived either run.
- Is Qari's result an artefact of this setup? On two regions (`anfas1-200`
  r02, `riyaz-116` r02) float32 gave the same text as the bfloat16 run, character
  for character on both, and the model card's own prompt gave the same
  error classes (HTML markup, `٢٢ (١)` for the saying numbers). Not checked:
  CPU instead of MPS, and the checkpoint's full 12.8 Mpx budget.

## Recommendation

(Separate from the evidence above.) For mutercim's `ocr` stage, replace Qari
v0.3 rather than tune it. Basis: on the 10 pages its raw output scores 179%
CER, 77% with its HTML removed, with 0 of 108 honorifics, and 11 of 57 regions
looped to the token cap; PaddleOCR-VL-1.8 run the same way scores 4.43% (about
2.4% on Anfas once the rule-line underscores are removed) with no loops, at a
comparable local cost. Gemini through Antigravity measured 0.19% on the six
clean Anfas pages, but it is a hosted agent, not a local stage, and it adds
marks the print lacks. Before switching, measure PaddleOCR-VL with a rule-line
filter and a ﵁/ﷺ check on more Riyaz pages: four pages are too few to settle
the scanned case.

## Direct API cost

Question (DECISIONS.md, "Owner decision after the reading race"): what does a
page cost when mutercim calls a Gemini model directly, one call per region or
per page, instead of an Antigravity agent session? Measured 2026-12-12 on the
six clean Anfas pages with `eval/altin/readers/gemini_api.py` (google-genai
3.9.0, temperature 0, the BRIEF.md rules as the system prompt; the model sees
no region type). Key: mutercim's own `GEMINI_API_KEY` in `example/.env`.

**The race's model could not be run.** The key is on the free tier, and
`gemini-4-carbon` is not offered there: every call returned 429 with quota
`limit: 0` ("Gemini 4 Carbon is not available on the Free tier", price page).
So the measured rows use the two Gemini models the free tier serves:
`gemini-4-hydrogen` (same Gemini 4 generation; `countTokens` gives the same
1,120 image + 34 text tokens per crop for Carbon and Hydrogen) and
`gemini-3.8-flash`. Hydrogen's free tier allows **20 requests a day per
model** (from the 429 text); the run used them up after 16 region calls, so
Hydrogen covers 3 of the 6 pages.

### Measured

Tokens per page, mean and range, from each call's `usage_metadata`. Output
excludes thinking; both are billed at the output price.

| Run | Calls | Pages | Input | Output | Thinking | s/page | CER | CER-nh | Honorifics |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Hydrogen, default thinking | per region | 3 | 7,898 (7,391–8,892) | 759 (478–903) | 8,042 (5,713–10,454) | 360 | 0.37% | 0.03% | 54/54 |
| Antigravity (Carbon), same 3 pages | agent | 3 | | | | | 0.19% | 0.13% | 49/54 |
| 3.8 Flash, default thinking | per page | 6 | 5,815 (3,567–6,980) | 783 (524–942) | 4,962 (1,190–11,813) | 97 | 1.12% | 0.60% | 74/80 |
| 3.8 Flash, thinking `low` | per page | 6 | 5,815 (3,567–6,980) | 774 (506–922) | 0 | 20 | 0.76% | 0.42% | 74/80 |
| Antigravity (Carbon), all 6 pages | agent | 6 | ~27k | ~16k | (in output) | ~140 | 0.19% | 0.08% | 74/80 |

Per call (Hydrogen, 16 region calls): input 1,439–1,501 tokens, of which
1,050–1,112 are the image and 389 the system prompt; output 4–714; thinking
101–3,971, the most on body regions. In a per-page call each crop still costs
about 1,090 image tokens; the page call saves only the repeated system
prompt. The Antigravity row is the ajans session record quoted in
DECISIONS.md (plus ~132k cache-read tokens a page), not a per-call count.

What the rows show:
- A direct call reads a page with 6k to 17k tokens in all; the agent session
  used about 43k plus 132k cache reads.
- Image tokens are almost fixed at ~1,100 per crop, so input scales with the
  number of regions, not with their size.
- Thinking is the variable term. On Hydrogen it is 10× the transcribed text;
  `low` on 3.8 Flash removed it entirely (0 tokens), cut a page from 97 s to
  20 s, and did not raise CER on these six pages (0.76% against 1.12%; six
  pages are too few to call that a gain).
- No direct run reached Antigravity's 0.19%. Hydrogen came closest on its 3
  pages (0.37% against 0.19% on the same pages), with fewer harakat errors
  (CER-nh 0.03% against 0.13%) and all 54 honorifics.
- The seconds include waits on 503 "high demand" answers (Hydrogen, and 3.8
  Flash on `anfas1-305`); they are not a model speed.

Scores: `arsiv/altin-set/scores/gemini-api-2026-12-12/`. Scored with
`--reader-name gemini`; none of these readers built an Anfas reference.

### Projection (estimates, not measured)

Per-page mean × pages; assumes a Riyaz page has as many regions and as much
text as these Anfas pages. Prices: paid tier, standard, per 1M tokens, from
<https://ai.google.dev/gemini-api/docs/pricing> read 2026-12-12: Carbon $4 in
/ $20 out, Hydrogen $1.50 / $7.50, 3.8 Flash $0.75 / $3.75 until 2026-12-31
and $1.50 / $7.50 from 2027-01-01. Output price includes thinking.

| Run | $ per page | 100 pages | Riyaz, 761 pages |
|---|---:|---:|---:|
| Hydrogen, per region, default thinking | 0.078 | $7.79 | $59 |
| 3.8 Flash, per page, default thinking (2026 / 2027 price) | 0.026 / 0.052 | $2.59 / $5.18 | $20 / $39 |
| 3.8 Flash, per page, thinking `low` (2026 / 2027 price) | 0.0073 / 0.015 | $0.73 / $1.45 | $5.53 / $11 |
| Carbon, per region, **estimate**: Hydrogen's input; output from none to Hydrogen's thinking | 0.047–0.21 | $4.68–$20.76 | $36–$158 |
| Antigravity session at Carbon API prices, **hypothetical** (164k in, 96k out, 790k cache at $0.20 over 6 pages) | 0.46 | $46 | $347 |

Billing does not apply to this key today: it is on the free tier, which
prices Hydrogen and 3.8 Flash at zero but limits them. At 20 requests a day,
Hydrogen reads 4 pages a day per region or 20 per page, so Riyaz would take
38 days in per-page calls. The free tier lets Google use the content to
improve its products (price page, "Used to improve our products: Yes"); the
paid tier does not. Carbon needs a paid (billing-enabled) key.

Not run: Carbon (needs billing); Hydrogen on `anfas1-389`, `anfas2-400`,
`anfas2-569` and with thinking `low` (daily quota gone; it resets about 18 h
after the run); 3.8 Flash per region; any Riyaz page; `media_resolution`
below the default (Gemini 4 and 3: 1,120 image tokens by default, 280 at
`low`, per <https://ai.google.dev/gemini-api/docs/media-resolution>), which
would cut input but may lose harakat.

```
A=arsiv/altin-set   # GEMINI_API_KEY from example/.env
uv run eval/altin/readers/gemini_api.py --model gemini-4-hydrogen $A $A/readers/gemini-api-hydrogen --pages <anfas pages>
uv run eval/altin/readers/gemini_api.py --model gemini-3.8-flash --per-page [--thinking-level low] $A $A/readers/gemini-api-3.8-flash-page[-low] --pages <anfas pages>
uv run eval/altin/readers/gemini_api.py --summary $A/readers/<dir>   # token mean / range
uv run eval/altin/score.py $A $A/readers/<dir> --reader-name gemini --pages <pages read>
```

## Re-run

```
A=arsiv/altin-set
H=~/dev/mmdemirbas/ajans/scripts/heavy-run
$H --weight 2 --label "altin: paddleocr-vl" -- uv run eval/altin/readers/paddleocr_vl.py $A $A/readers/paddleocr-vl-1.8
$H --weight 2 --label "altin: qari" -- uv run eval/altin/readers/qari.py $A $A/readers/qari-v0.3
python3 eval/altin/readers/strip_html.py $A/readers/qari-v0.3 $A/readers/qari-v0.3-notags
# Gemini, Anfas: delegate to the agy provider from $A/readers/antigravity-anfas (BRIEF.md),
# then copy out/*.txt and sources/gemini/riyaz-*.txt into $A/readers/gemini/
eval/altin/readers/score_race.sh $A          # json + tables in $A/scores/race-2026-12-12/
python3 eval/altin/readers/race_table.py $A  # the table above
uv run eval/altin/readers/error_classes.py $A <reader dir> [--pages ...]
```

Runners skip pages whose output exists; `--force` reads them again. Each
page's `<page>.meta.json` beside the output holds per-region seconds, tokens,
image grid and the exact settings.
