---
date: 2026-12-11
kind: fact-finding report (catalog; read by section)
scope: mutercim at 21a8d04 (2026-11-29), Go 1.27.5 on darwin/arm64
author: fact-finder agent; no web research, no models or containers run
---

# mutercim: state of the project on 2026-12-11

Each section separates **Facts** (with a file:line or commit as source) from
**Assessment** (my reading). Line numbers refer to the tree at `21a8d04`.

The one thing to read first: **no artifact anywhere shows the pipeline translating
a page of the owner's book.** The only workspace (`example/`) stopped at the read
phase on 2026-03-22. The page text that the 2026-05-12 spikes used as their
reference ("baseline") was hallucinated by a vision LLM (it is not on the page),
so several spike verdicts were measured against the wrong text (section 4).

---

## 1. The pipeline as implemented today

### Facts

Seven phases, run in order by `mutercim all` (`internal/cli/make.go:90-227`);
each also runs alone. Output is per page, as JSON, in a directory per phase
(README.md "Workspace layout"). A phase rebuilds a page only when an input is newer
than its output (`internal/rebuild/rebuild.go`, DECISIONS.md:94-106).

| # | Phase | Takes | Produces | Calls (default) |
|---|---|---|---|---|
| 1 | cut | PDF or image dir | `cut/<input>/NNN.png` at 300 DPI | `pdftoppm` in Docker image `mutercim/poppler` (`internal/input/pdf.go:19`) |
| 2 | layout | page PNG | `layout/<input>/NNN.json`: bboxes + type, **no text** | DocLayout-YOLO in Docker (default) or uv (`layout.backend: uv`); Surya optional; `""` disables (`internal/layout/layout.go:40-68`, `config.go:128`) |
| 3 | ocr (optional, off by default) | PNG + layout regions | `ocr/<input>/NNN.json` text per region or full page | Qari-OCR v0.3 (Qwen2-VL 2B fine-tune) as a local HTTP server, Docker or uv (`internal/ocr/qari.go`); `DEVICE` defaults to `cpu` (`python-tools/qari-ocr/server.py:20`) |
| 4 | read | PNG (+ layout bboxes) **or** OCR text | `read/<input>/NNN.json`, region schema v2.0: id, bbox, text, type, style, reading_order | An LLM through the failover chain. Without OCR: a **vision LLM does the OCR itself** from the image, guided by layout bboxes (`internal/pipeline/read.go:344-375`, `internal/reader/region_reader.go:55-123`). With OCR: a text-only LLM structures the OCR text (`read.go:460-468`) |
| 5 | solve | read JSON | `solve/<input>/NNN.json` | Local, no model: Arabic 2-column reading-order fixup (`internal/solver/solver.go:65-73`, `internal/lang/ar/ar.go:107`), glossary matching with tashkeel stripped, structure validation, previous-page summary |
| 6 | translate | solved JSON + glossary + summaries of the last 2 translated pages | `translate/<lang>/<input>/NNN.json`, one `translated_text` per region id | One LLM call per page, all regions in one prompt, "Do NOT merge or split regions" (`internal/translation/prompts.go:11-39, 71-133`) |
| 7 | write | translated JSON | `write/<lang>/<input>.{md,tex,typ,pdf,docx}` | see "Rendering" below |

**Providers** (`internal/provider/provider.go:40-53`): cloud = gemini, claude,
openai, groq, mistral, openrouter, xai; local = ollama, llamacpp, mlx (the last two
are OpenAI-compatible clients to a server the user starts himself, DECISIONS.md:389-392).
Each phase takes an ordered failover list; on HTTP 429 a model is marked exhausted
for 60 s and the next one is tried (DECISIONS.md:69-75). Since 2026-05-12
(`2c53888`), cloud and unknown providers are removed from the chain unless
`allow_cloud: true` (`internal/cli/read.go:242-248`).

**Defaults** (`internal/config/config.go:122-149, 208-224, 332`): layout
doclayout-yolo via Docker; OCR off; read and translate models both
`gemini/gemini-2.0-flash`; `allow_cloud: false`; target language `tr`; write
formats `[md, pdf]` from viper, but `[md, latex, docx, pdf]` from `applyDefaults`
when the list comes back empty (the two disagree); PDF engine xelatex.

**Rendering — reflow, not overlay.** No renderer reads a bbox or the page size
(`grep BBox|PageSize internal/renderer/*.go` → no hits). Every renderer walks
`reading_order` and emits flowing text by region type, one source page per output
page:

- Markdown (`internal/renderer/markdown.go:17-58`): `#` header, paragraph per
  entry, `>` quote per footnote, `---` separator. A second "source" Markdown is
  always written with `ArabicMarkdownRenderer`, whatever the source language
  (`internal/pipeline/write.go:268`).
- LaTeX/XeLaTeX (`internal/renderer/latex.go:30-138`): A4 article, polyglossia,
  Amiri; for a non-Arabic target it prints each translated entry followed by the
  original Arabic in an `Arabic` environment (a bilingual reflow). PDF is
  compiled in Docker image `mutercim/xelatex` (`latex.go:161`).
- Typst (`internal/renderer/typst.go:33-117`): translated text only (no
  original), footnote regions become `#footnote[...]`, page break per source page.
  `write.pdf_engine: typst` compiles with the system `typst` binary, with no font
  path (`write.go:309`), so the Shaikh Hamdullah font named in the preamble is
  used only if installed system-wide.
- DOCX: the Markdown file converted by pandoc in Docker (`internal/renderer/docx.go:16`).

### Assessment

The README's promise "same layout" (README.md:3, 7) is met only at the level of
logical structure (region types, order, page breaks). Geometry, columns, fonts,
sizes and positions are not carried to the output. For the owner's goal ("the same
file back, translated, layout preserved") the write side is a reflow
typesetter, not a layout-preserving one. The read side carries bboxes all the way to
the translated JSON, so an overlay renderer would have its inputs; none exists.

---

## 2. Which design does the code implement?

### Facts {#facts-2}

The code is the **pre-2026-05-12 seven-phase design plus the additive parts of
the revised plan** ("Option B-lite", `notes/2026-05-12-plan.md`). The direction
note's recommended Option B (collapse to `cut → parse → translate → write`,
`notes/2026-05-12-direction.md:95-126`) was rejected after the MinerU spike and never built.

Built on 2026-05-12 (8 commits that day, then the notes committed in `50e9060` on 2026-05-20):

| Plan phase | Commit | State |
|---|---|---|
| 1 allow_cloud gate | `2c53888` | built |
| 2 uv pyhelper; qari uv backend | `ed21a42` | built; Docker stays default |
| 3 llamacpp + mlx providers | `8803161` | built; user starts servers |
| 5 `internal/lang` + Arabic profile + 2-col RTL fixup | `b7d8d57` | built; only the fixup and RTL hint are consumed |
| 6 Typst renderer | `8ed0399`, `0fcd790` | built, incl. `write.pdf_engine: typst` |
| P5-14 doclayout-yolo uv backend | `78d95f6` | built |
| 7 docs | `097ab1d` | built |

Never built (all from the plan or direction notes):

- Phase 4 `parse` phase / MinerU / `--mode` flag — deferred with reopen criteria (DECISIONS.md:397-428).
- Chunking translation input to ≤2k tokens (plan.md:71; deferred, DECISIONS.md:393-395). `grep -il chunk internal` finds only a test file.
- `write.docx_engine` (pypandoc-binary) and `write.cut_engine` / `cut.skip` (plan.md:110-113).
- Surya uv backend (DECISIONS.md:516-519); removal of any Docker image.
- `OcrOverride()` is not consumed; `PromptCorpus()` is empty (DECISIONS.md:461-466). No Adab corpus exists in the code at all (`grep -ri adab` hits only PLAN.md), although the direction note lists "Adab.md as default prompt corpus" as a current problem (direction.md:62-64).
- Workspace `knowledge/lang/<code>/` overrides (direction.md:262-263).
- Offline detection that moves local models up the chain (direction.md:241-243); replaced by the allow_cloud gate.
- Per-platform model templates (T1/T2) — present only as commented examples in `config/mutercim.example.yaml:212-217`.
- CHANGELOG entry for the breaking allow_cloud flip (plan.md:47): no CHANGELOG file exists.
- Follow-up spikes: dots.mocr / PaddleOCR-VL, Gemma 12B speed, local-vs-cloud translation A/B, MinerU layout + Qari text (spikes.md:472-487).

After 2026-05-20 the only commits are 7 maintenance commits on 2026-11-29
(dependency bumps, golangci-lint v2.15, pyhelper process-group fix `1c1a251`, qari
server bound off the network `e6ecfc1`, CI and xelatex image-tag fixes).

**Trajectory** (`git log`; 248 commits; first commit is 2026-03-18, not 2026-04-09):
144 commits in March, 88 in April, 9 in May, 7 in November.

| Date | What changed |
|---|---|
| 03-18 → 03-19 | Initial plan and phases 1-7 (foundation, providers, extraction, knowledge, translation, LaTeX/DOCX/PDF writers); renames extract→read, enrich→solve, compile→write (`5f8df19`) |
| 03-20 | mtime rebuild replaces progress.json (`656bffa`); RTL LaTeX (`1300b74`); region-based schema with Surya (`8d248e2`, `ebf83bd`); unified glossary (`042ccd5`) |
| 03-21 | DocLayout-YOLO becomes default (`37c156a`); all external tools moved into Docker (`b938d2a`) |
| 03-22 | layout becomes its own phase (`f062173`); pages→cut (`9b01b51`); DocLayout post-processing that splits columns and rows (`f34ed57`); OCR phase with Qari (`084e38c`); the only example run (log, 15:08-15:11) |
| 04-01 → 04-09 | lint, refactors, P0-P4 audit fixes (PLAN.md "Done": 73 items) |
| 05-12 | research, direction, plan, spikes, and plan phases 1,2,3,5,6 in one day |
| 05-20 | notes committed |
| 11-29 | maintenance only |

### Assessment {#assessment-2}

The architecture today is "the March design, hardened in April, with local-first
plumbing added in May". The May work added options next to the old paths
(the plan's "add, prove, defer removal" principle, plan.md:6) but the "prove"
step never happened: no run on real input followed, so every old path is still
default and every new path is unproven on the book.

---

## 3. Constraints and assumptions

| Constraint | Statement (short) | Where | Date | Stated rationale |
|---|---|---|---|---|
| Priority order | quality > simplicity >> speed > maintainability | direction.md:9 | 2026-05-12 | none given |
| Local-first | "local-first must always work (cloud is optional quality boost)" | direction.md:11 | 2026-05-12 | none in the note; plan.md:15 makes it code-enforced: "Failover chain never auto-falls-back to cloud" |
| Cloud opt-in | `allow_cloud: false` default; unknown providers count as cloud | DECISIONS.md:320-340, `cli/read.go:242-248` | 2026-05-12 | "local-first value"; fail-closed on new providers |
| Language-agnostic core | "Arabic/RTL/Qari are plugins, not the path" | direction.md:12; plan.md:89-99 | 2026-05-12 | user's "language-agnostic vision" |
| Layout modes | "both layout modes (strict-PDF + reflow), per input" | direction.md:13 | 2026-05-12 | none; **only reflow exists in code** (section 1) |
| Don't remove before proving | "Don't remove any logic before proving new alternatives are better in all aspects" | plan.md:13; DECISIONS.md:414-416, 488-492 | 2026-05-12 | user feedback |
| Granular phases | internal phases stay individually runnable | plan.md:14 | 2026-05-12 | user feedback |
| Model license | "License doesn't matter for model pick" | plan.md:16 | 2026-05-12 | user feedback (personal use) |
| Primary workload | Arabic Islamic books; ar→tr primary, ar→en secondary; 2-col "not common" | plan.md:17; spikes.md:10 | 2026-05-12 | user feedback |
| Hardware | MacBook Pro M1 Max, 64 GB unified memory, macOS 15.7.4 | spikes.md:5 | 2026-05-12 | the test host |
| Hardware tiers | T1 8 GB, T2 24 GB / 32-48 GB unified, T3 48-80 GB | research-…-local-translation.md:6-9; plan.md:68-70 | 2026-05-12 | research framing |
| Research scope | "local-only (consumer GPU 24–48GB, Apple Silicon, or CPU fallback)" | research-…-end-to-end-doc-parsing.md:5-6; multiphase-stack.md:6 | 2026-05-12 | research brief |
| Docker as only runtime dependency | "No host packages required besides Go and Docker" | DECISIONS.md:258-265; README.md:47-48 | 2026-03-21 | simpler install; **superseded in part** by uv backends and system `typst` |
| Host language | stay in Go; Python only as uv helpers | direction.md:27-30, 128-145 | 2026-05-12 | rewrite cost 10-16 person-weeks; Go craftsmanship already paid for |
| Dependencies | only cobra, viper, yaml.v3, x/image; stdlib HTTP; no init(); no global state | CLAUDE.md "Code Style" | undated (March) | none stated |
| Resilience | a phase never aborts on one page; per-page atomic writes | CLAUDE.md "Error Handling", "File Writes" | undated | none stated |
| Speed accepted | "batch-acceptable, not real-time": 100 pages ≈ 8 h local | spikes.md:397-402 | 2026-05-12 | overnight workflow is fine |

Constraints implicit in code or config but **written nowhere**:

- **Cost: free tiers.** The example config's chains are free-tier models
  (`…:free` on openrouter, groq, gemini flash-lite) and README.md:369 comments
  "try first (free)". No document states a budget or a "free only" rule.
- **Privacy.** No document mentions privacy, confidentiality or why local-first
  matters; the grep for privacy/private/offline finds nothing relevant.
- **Input is treated as scanned.** Every PDF is rasterised and read from pixels;
  any text layer is ignored. No document discusses scanned vs born-digital
  input. The owner's book is born-digital (section 4, "Input finding").
- **Input types:** PDF or a directory of images (README "Configuration"). No
  DOCX, EPUB or HTML input exists or is mentioned.
- **Output formats:** md, latex, typst, pdf, docx (`config.go:354`). No format
  that keeps page geometry.
- **Scale:** sequential, one page at a time. `read.concurrency` and the
  `-n/--concurrency` flag are documented as "Parallel read workers"
  (README.md:147) but the config field is "reserved for future parallel
  processing" (`config.go:78`) and nothing reads it. Page ranges are capped at
  100,000 (DECISIONS.md:204-206).
- **Translation unit = one page.** One LLM call per page with all regions; context
  = summaries of the previous 2 pages (`config.go:140`). No chunking.
- **Output-token limits:** only the Claude provider sets `max_tokens` (8192,
  `provider/claude.go:75,106`); other providers send no limit, so a long page
  depends on each API's default. PLAN.md P0-10 ("increased to 8192") describes
  only Claude.
- **Timeouts:** 120 s per HTTP call for cloud providers and for the Qari server
  (`apiclient/client.go:31`, `ocr/qari.go:63`); 10 min for local LLM servers
  (DECISIONS.md:377-378).

---

## 4. Spikes and experiments

All from `notes/2026-05-12-spikes.md` (frontmatter still says `status: in-progress`).
Spike artifacts are in `notes/spike/` (18 GB, git-ignored).

| Spike | What was run | Numbers as written | Verdict in the note |
|---|---|---|---|
| 3. Typst RTL | Typst 0.14.2, hand-written Anfas-shaped fixture, Shaikh Hamdullah font from the hadis-book project | one-page PDF 28.0 KB (spikes.md:111) | PASS |
| 1a. MinerU VLM, transformers | page 200 | 15 of 27 regions in ~10 min, then crash; 33 min 40 s wall; MPS seen as "1 GB" (spikes.md:164-185) | failed |
| 1b. MinerU VLM, MLX | page 200 | load 2.4 s; 28 regions in 22 s; 58 s wall; entry numbers 1045/1040/1047 instead of 1530-1533; "炎症" and Latin words in Arabic (spikes.md:204-232) | layout good, text bad |
| 1c. MinerU pipeline | pages 200 and 100 | 37 s wall incl. 7 s load; numbers and footnotes correct; 2-col body garbled; 5 regions vs 28 (spikes.md:234-296) | 2-col fails |
| 2. Gemma 3 27B IT 4-bit, MLX | 4 snippets from `read/200.json` raw_text | load 13.5 s; 13.7 / 14.7 / 21.3 / 44.1 s per snippet; ~5-6 tok/s; estimate 100 pages ≈ 8 h (spikes.md:351-402) | PASS, "publication-quality" |

Conclusions recorded: Phase 4 (parse collapse) deferred; the 2-col RTL fixup
became "load-bearing"; one uv venv per Python tool; Typst lane added; local
translation validated (spikes.md:412-451; DECISIONS.md:385-387, 397-428).

Planned but not done in the spikes: MinerU on 5 single-column + 5 two-column + 5
mixed pages (plan.md:29-33) — run on pages 200 and 100 only; Gemma on "10
already-solved pages" — none existed, 4 snippets used instead.

### Facts I checked that change the spikes' reading

1. **The spike "baseline" text is not on the page.** I rendered page 200 of
   `example/Anfas1.pdf` (printed page ٢٠٥). It reads: header "الأنفاس — حرف الألف مع
   الصاد"; eight short sayings ١٥٣٠-١٥٣٧ in two columns, each beginning
   "أَصَبْتَ" (e.g. ١٥٣٠ "أَصَبْتَ بَعْضاً وَأَخْطَأْتَ بَعْضاً"); an asterisk rule; eight
   commentary paragraphs with source codes "(خ ٦٦٣٩ ، م ، ت : صححه ، د)". The
   `read/200.json` raw_text instead has "حرز الأَلف مع الصاد" and entries numbered
   ١٤٦٨-١٤٧١ beginning "أَصبَحتُ بِصُحْبَةٍ أَبَداً…". Neither the numbers nor these
   sentences are on the page (script output in this session; `حرف` absent,
   `١٤٦٨` present).
2. Spike 3 (Typst) and Spike 2 (Gemma) both took their Arabic from that raw_text
   (spikes.md:93-96, 340-341). Spike 2's "entry 1530" is in fact the
   hallucinated entry ١٤٦٨.
3. Spike 2's "one concrete weakness" — "حرز الأَلف مع الصاد" → "Bin ile Sin'in
   koruması" (spikes.md:382-388) — is a faithful translation of the misread
   word حرز ("amulet/protection"). The page says حرف ("letter").
4. Spike 1b's "verb misreads: أَصْبَتَ produced instead of أَصبَحتُ" (spikes.md:222-223)
   is backwards: the page has أَصَبْتَ; MinerU VLM's "أَصْبَتَ بَعْضًا", "أَصْبَتَ يَا
   مُعَاوِيَة", "أَصْبَتَ وَأَحْسَنْتَ اللَّهُمْ وَفْقُهُ" (`notes/spike/mineru/out/Anfas1/vlm/Anfas1.md`)
   are close to the page. Its entry numbers (1045…) and the commentary
   contamination ("Jeans", "炎症" where ﷺ stands) remain real defects.
5. **Input finding: the book is born-digital.** `pdffonts` on page 200 lists
   embedded CID TrueType fonts (Traditional Arabic, Monotype Koufi) and
   `pdfimages` lists no images; `pdftotext` returns text whose damage matches
   MinerU-pipeline output character for character ("حرف األلف مع الصاد",
   "األنغاس", "1531(" for ١٥٣٠). So Spike 1c most likely read the PDF text layer,
   not OCR (inference from the identical damage pattern; MinerU's method choice
   was not logged). Anfas2.pdf has the same font profile.
6. The spike table credits the current pipeline with "Qari WER 0.16 / CER 0.06
   per spec" (spikes.md:292). Qari never produced text on this input: the OCR
   report has `pages_failed: 1` and the log shows the request timing out after
   120 s for 43 regions (`example/output/mutercim.log`, 15:08:58 → 15:10:58).
7. Spike 3 says page 200 is single-column (spikes.md:128-129); Spike 1 and the
   page image show a two-column top block.

### Assessment {#assessment-3}

Spike 3 still shows Typst shapes Arabic and tashkeel correctly; I looked at the
render and agree. Spike 2 still shows Gemma 3 27B writes fluent Turkish from
classical Arabic. But "publication-quality on real Anfas content" and the
MinerU-vs-current comparison rest on a reference that was itself wrong, and the
current pipeline never produced a correct page to compare with. The Phase 4
deferral was decided on that comparison. I would treat Spike 1's verdict as
**provisional** and re-run it against the page image as ground truth.

---

## 5. Status

### Build and tests (run 2026-12-11, `go test -count=1 -json ./...`)

- `go build ./...` exit 0; `go vet ./...` exit 0.
- 21 packages passed, 2 have no tests (`cmd/gen-schema`, `cmd/mutercim`).
- **586 top-level tests: 586 passed, 0 failed; 940 including subtests passed, 4 skipped.**
- Skips: 3 × `TestConvertMarkdownToDocx_*` ("docker daemon not running";
  `docker` CLI is installed, daemon is down) and `TestWriteAllFormatsFail`
  ("pandoc is available, cannot test all-formats-fail").
- `TestTypstRenderer_RealCompile` ran and passed (typst 0.15.1 on PATH; the code
  and notes target 0.14.2). `xelatex` is not on PATH; its Docker path was not exercised.
- No test took ~60 s: the slowest package (`internal/apiclient`) took 5.95 s. PLAN.md
  P3-4 ("Test is slow (61s)") is stale.
- Raw results: `kanit/go-test.json.gz` (gzip of `go test -json ./...`).

### What exists in `example/output/` (all from the one run on 2026-03-22, `mutercim.log`)

| Path | Stage | Content |
|---|---|---|
| `cut/Anfas1/200.png` | cut | 2481×3509 page image |
| `layout/Anfas1/200.json`, `debug/200_layout.png`, `report.json` | layout | 43 regions, all `raw_class: split`; types: 41 `footnote`, 2 `entry`; 11.6 s |
| `ocr/Anfas1/report.json` | ocr | `pages_processed: 0, pages_failed: 1` (Qari timeout) |
| `read/Anfas1/200.json`, `report.json` | read | `regions: null`; raw_text = 5,261 chars of fenced JSON that **ends mid-object** (`"text":`); not parseable even after removing the fence (checked) |
| — | solve, translate, write | none; the run stopped: "read produced 0 pages" |

The example config cannot run today without edits: it has no `allow_cloud: true`
and lists only cloud models, so the gate removes all of them; its target is
`translate.languages: [ar]` (ar→ar).

**No translated PDF, page image or text exists** in the repo or anywhere else
under `~/dev` (searched for `mutercim.yaml`, `translate/*.json`, `write/`). So
there is no translation output to judge.

### Renders I made (scratch; repo `tmp/` is **not** git-ignored, so I did not use it)

- `kanit/anfas1-p200-source.png` — source page 200
- `kanit/anfas1-p200-layout-overlay.png` — DocLayout-YOLO overlay from the run
- `kanit/spike-typst-anfas-test2-1.png` — Spike 3 Typst PDF, page 1

What they show:

- **Layout overlay:** the post-processing split the top block into 8 cells, one
  per saying, with the column gap respected; the asterisk rule and page number are
  boxed. The commentary section is cut into **32 one-line regions**. Every body
  cell is typed `footnote`; the running header is typed `entry`.
- **Typst spike:** Arabic shaping, tashkeel, Arabic-Indic digits and RTL
  justification are clean; no tofu. It renders the hallucinated text (header
  "حرز…", entries ١٤٦٨-١٤٧٠) and is Arabic only, not a translation.

### Assessment {#assessment-4}

The code is healthy as software (green suite, vet clean, small focused packages).
As a translator it is unverified end to end: the last real run failed at OCR and
read. The line-level regions matter for translation: the translate prompt forbids
merging regions, so each commentary line would be translated as its own fragment,
breaking sentences that wrap. That is a mechanism I read, not something I observed
(no translate output exists).

---

## 6. Known problems, open items, and doc/code contradictions

### Observed defects (from artifacts)

1. **Vision-LLM read hallucinates content** on the real page (section 4, item 1).
2. **Read response truncated** mid-JSON, so the page fails (`read/200.json`); the
   spike note blames "the Go parser kept the raw fenced string" (spikes.md:26-30),
   but the JSON is incomplete, so no parser could recover it. Likely an output
   token limit; non-Claude providers send none (section 3).
3. **`read_model` records the wrong model.** The page says
   `openrouter/qwen2.5-vl-72b`, but the log shows openrouter returned 404 and
   groq answered. `ReadModel` is set from the model active before the call
   (`region_reader.go:112`, `read.go:272`); only the log line uses `LastUsedModel()` (`read.go:395-400`).
4. **Qari on CPU timed out** at 120 s for 43 regions in one request; Docker on a Mac
   gets no GPU and `DEVICE` defaults to `cpu`.
5. **DocLayout types are wrong for this layout:** body sayings → `footnote`,
   header → `entry` (also spikes.md:20-24).
6. The March log printed `port=5913059130` for the existing Qari container: the
   `docker inspect` format concatenates the IPv4 and IPv6 host ports
   (`ocr/qari.go:405-418`). `e6ecfc1` binds the server to loopback, which
   probably leaves one mapping; not re-verified.
7. Layout confidence stats print `conf_min=1.00 conf_max=0.00` because split
   regions carry confidence 0 (`docker/doclayout-yolo/entrypoint.py:269,273,344`; `layout/doclayout.go:285-296`).

### Docs that the code contradicts

| Claim | Where | Code / artifact |
|---|---|---|
| "get structured output … with the same layout" | README.md:3,7 | renderers ignore bbox; reflow only |
| Quick start: set `GEMINI_API_KEY`, `mutercim all`; "sensible defaults (Gemini Flash…)" | README.md:49, 68, 98 | defaults are cloud models with `allow_cloud: false`, so `createProviderChain` returns "no usable providers … allow_cloud=false" (`cli/read.go:270-274`) |
| `-n, --concurrency` "Parallel read workers" | README.md:147 | field "reserved"; nothing reads it (`config.go:78`) |
| Docker is the single runtime dependency | DECISIONS.md:258-260 | Typst PDF needs host `typst`; uv backends need host `uv` |
| Default Gemini model | README.md (2.5-flash-lite in examples) | `DefaultModel = "gemini-2.0-flash"` (`config.go:332`) |
| Write formats default `[md, pdf]` | README.md:98, `config.go:145` | `applyDefaults` uses `[md, latex, docx, pdf]` (`config.go:223`) |
| Adab.md is the default prompt corpus | direction.md:62-64 | no such corpus in code |
| Rate-limiter test takes 61 s | PLAN.md P3-4; SDD-DECISIONS.md | apiclient package runs in 5.95 s |
| Language-agnostic core | direction.md:12 | `compileMarkdown` always writes the source with `ArabicMarkdownRenderer` (`write.go:268`); LaTeX source-text handling is Arabic-specific (`latex.go:47-65`) |
| "Integration test exercises the full path" of typst→PDF | PLAN.md P5-13 | true for compile; PDF uses no bundled fonts (`write.go:309`) |
| Project start 2026-04-09 | task brief | first commit `558fe31`, 2026-03-18 |

### Open and deferred items (from PLAN.md)

P4 code quality (global CLI flags, `interface{}` in the knowledge loader,
read/translate context duplication, …), P3 tests (OCR and pipeline coverage need
Docker), P3-17 unpinned pip packages in Docker images, P5 features (three-layer
prompts P5-1, tashkeel completion P5-5, parallel processing P5-6, side-by-side
bilingual PDF P5-7, workspace lock P5-11, Adab corpus P5-12, Surya uv P5-14), P6
exploratory (speech/video). The direction note's "re-research in 3-6 months"
list (direction.md:312-323) falls due now: MinerU Arabic 2-col fix, TranslateGemma
input cap, Qwen-MT weights, new OmniDocBench entrants.

### Abandoned paths

Sections system and section-aware prompts (DECISIONS.md:155-161); knowledge
staging/promote command (DECISIONS.md:163-170); built-in embedded glossary
(DECISIONS.md:267-272); progress.json (DECISIONS.md:94-106); MinerU parse phase
(deferred); `unoffice` for DOCX (PLAN.md P5-10, dropped).

### Assessment: what most needs a decision

1. **Ground truth first.** Until one page of Anfas goes through to a translated
   output and someone checks it against the page, no component choice is
   evidenced. The spike comparisons need re-running against the page image.
2. **The input is born-digital**, but the pipeline rasterises it and asks an LLM to
   re-read pixels. The text layer is damaged (lam-alef split, digits shifted), so it
   is no clean source either, but nobody has weighed text-layer repair against OCR.
3. **"Layout preserved" is not implemented** on the output side. Whether the owner
   wants an overlay on the original page, a typeset reflow (today's design), or a
   bilingual edition decides the renderer work, and the direction note's "both
   layout modes" constraint was never built.
4. Region granularity (one region per line) and one-call-per-page translation
   are two design choices that interact badly. Neither has been tested on real output.
