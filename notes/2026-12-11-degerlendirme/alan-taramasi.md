---
date: 2026-12-11
topic: Layout-preserving document translation — what changed between 2026-05-12 and 2026-12-11
kind: catalog (look-up), not a guide
scope: external landscape only; the project's code is audited separately (proje-durumu.md)
baseline: notes/2026-05-12-direction.md, notes/2026-05-12-spikes.md, notes/research-2026-05-12-*.md
---

# Field scan, 2026-12-11: what moved since the May 2026 decisions

## How to read this

Every claim carries its source URL, the source's date, and one evidence tag:

| Tag | Meaning |
|---|---|
| **[D]** | Primary page fetched and read in this session (indexed, then searched for the cited passage). |
| **[S]** | Search-result summary only; the primary page was not read. Treat as a lead. |
| **[M]** | Package-index metadata (PyPI JSON / GitHub releases API) fetched in this session, 2026-12-11. |
| **candidate — not verified** | Named in a source but not confirmed. Do not build on it. |

Benchmark numbers are copied from the primary page only. Every vendor number is self-reported unless marked otherwise. Nothing was installed or run; no claim below is a `run`-tier result on the owner's books.

---

## (a) The May 2026 baseline

What the five May notes surveyed: end-to-end document-parsing VLMs (MinerU 2.5-Pro, dots.mocr, PaddleOCR-VL-1.5, Qwen3-VL, Marker+Surya, GLM-OCR, MinerU-Diffusion); a multi-phase stack (DocLayout-YOLO / PP-DocLayout, PP-OCRv5, Qari-OCR, dots.ocr, olmOCR-2); local translation models (Gemma 3, Qwen3, Babel-9B, Tower+, ALMA, TranslateGemma, Qwen-MT, Aya); serving (MLX-LM, llama.cpp, vLLM); packaging (uv vs Docker); renderers (XeLaTeX, Typst, WeasyPrint, PyMuPDF Story, pandoc).

| May choice | Reason given in May | May spike result |
|---|---|---|
| Collapse cut+layout+ocr+read into one `parse` phase on MinerU 2.5-Pro (dots.mocr runner-up) | Top public benchmark (OmniDocBench v1.6 95.69), 1.2B, Apple-silicon MLX backend, region JSON maps onto schema v2 | **Failed on Arabic.** VLM: good regions, corrupted Arabic text (wrong numbers, Chinese/Latin tokens). Pipeline: OK prose, broken 2-col RTL. Phase deferred. |
| Keep DocLayout-YOLO + Qari-OCR for Arabic pages | Qari v0.2 CER 0.061 / WER 0.160 on diacritised text; fine layout granularity | Kept as the Arabic path |
| Geometry-based RTL reading-order fixup on parse output | MDPBench (Mar 2026): every open VLM tested misorders Arabic two-column pages | Became "load-bearing" after Spike 1 |
| Local translation: Gemma 3 27B IT 4-bit via MLX-LM (T2), Gemma 3 12B QAT (T1); Qwen3 32B/8B as the Apache-2.0 alternative | No translation specialist covers ar+tr; general LLM with ar+tr pretraining | **Passed.** "Publication-quality" ar→tr on Anfas pages, 5–6 tok/s on M1 Max, ~8 h per 100-page book |
| Chunk input to ≤2k tokens | Long-context degradation finding | Not spiked |
| Reject TranslateGemma (2k cap), Tower+/ALMA (no ar/tr), Aya (CC-BY-NC) | Coverage / licence | — |
| Cloud LLMs stay in the failover chain; cloud single-shot doc APIs (Mistral Document AI, Gemini Files) ruled out | Local-first constraint | Cloud vs local A/B not done |
| PDF: XeLaTeX stays the reference renderer; parallel Typst 0.14 lane | Typst 0.14 added kashida/character-level justification and fixed the RTL crash | **Passed** (Typst 0.14.2 + Shaikh Hamdullah Mushaf on Anfas content) |
| Region-positioned PDF assembly with PyMuPDF Story; DOCX via pandoc (`pypandoc-binary`); avoid WeasyPrint | Story shapes runs at given positions; WeasyPrint RTL bugs | — |
| Go orchestrator + uv-managed Python helpers; drop Python-wrapping Docker images | Rewrite cost 10–16 weeks for little gain | — |

**What the May notes did not survey at all.** No layout-preserving translation tool (BabelDOC / PDFMathTranslate), no commercial document-translation API (DeepL, Google, Azure), no erase-and-overlay rendering (inpainting), no image-editing models. The search terms `babeldoc`, `deepl`, `inpaint`, `redact`, `image edit` return zero hits in the six notes. Axes 2, 4 (in part) and 5 below are therefore new ground, not a delta.

**What the May notes missed that already existed on 2026-05-12.** Gemma 4 (2026-04-02), Qwen3.5 (2026-02) and Qwen3.6 (2026-04), HunyuanOCR (2025-11-24), gpt-image-2 (2026-04-21), Nano Banana 2 (2026-02-26). Each is covered in its axis below. Why this matters: the May translation pick (Gemma 3) and its licence caveat were already out of date on the day they were written.

---

## (b) Axis by axis

### Axis 1 — Document parsing, OCR, layout

#### 1.1 PaddleOCR-VL moved from 1.5 to 1.8, and the Arabic number moved with it

- **PaddleOCR-VL-1.6**, released 2026-05-28: OmniDocBench v1.6 = 96.33; architecture compatible with 1.5. [D] https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.6 (card "News", 2026-05-28; tech report arXiv 2606.03264, 2026-06-03)
- **PaddleOCR-VL-1.8**, released 2026-12-03 (eight days ago). [D] https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8 (tech report arXiv 2612.04209). Vendor-reported:
  - OmniDocBench v1.6 overall 97.44; reading-order edit distance 0.113 (1.6: 0.127).
  - **MDPBench overall 91.02; Arabic 76.26 (v1.6) → 94.20 (v1.8)**, official MDPBench protocol, 2,810 images. MDPBench is the benchmark the May notes cited for "Arabic two-column reading order is broken on every open VLM".
  - New layout model **PP-DocLayoutV4**: predicts categories, quadrilaterals and **reading order (module "D²RO")** in one pass, plus a page-deformation head (roll, shear, perspective) for rectification.
  - 1.0B parameters (BF16). The card shows a `transformers` snippet that selects `cuda` or `cpu`; the served path is vLLM on NVIDIA. No MLX or MPS path appears on the card. Apple-silicon speed: unknown.
  - The card compares against "Gemini 4 Argon, GPT-6 Astra, Claude Opus 5.5 and Qwen3.8-Max-0902"; I did not verify those model names elsewhere.
- PaddleOCR package: 3.6.0 (2026-05-28) → 3.7.0 (2026-06-11) → 3.8.0 (2026-12-03). [M]
- Independent signal (not vendor): the **MORE** benchmark (arXiv 2607.02956, July 2026; 149 languages, 11 of them Arabic-script) found **PaddleOCR-VL had the highest Arabic-script text-recognition score (80.45)** among the models tested, while its Arabic-script **reading-order** score was weaker (76.81). [D] https://arxiv.org/html/2607.02956 — note: all authors work for Tencent, maker of HunyuanOCR, one of the evaluated models (disclosed in the paper). The model tested was PaddleOCR-VL (version not stated in the passage read), not 1.8.

Why this matters: the May spike's untried open item #1 was "dots.mocr or PaddleOCR-VL-1.5 on M1 Max". The PaddleOCR line now carries the only vendor claim that directly targets the failure mode that sank Spike 1 (Arabic on MDPBench) and the one that made the RTL fixup load-bearing (reading order). Neither claim has been tested on classical Arabic with dense harakat.

#### 1.2 MinerU moved from 3.1 to 4.4; its Arabic story is weaker in third-party data

- Release cadence: 3.2.0 (2026-05-26), 3.3.0 (06-11), 3.4.0 (06-18), 4.0.0 (09-16), 4.1.0 (10-29), 4.2.0 (11-10), 4.3.0 (12-01), 4.4.0 (12-08), 4.4.4 (12-11). 53 PyPI releases since 2026-05-12. [M]
- VLM model upgraded to **MinerU2.5-Pro-2605-1.2B**: "Added native multilingual OCR support, reducing the need for extra language-parameter configuration." Listed after 3.1.0 in the 3.x history; the May spike ran the 2604 model. [D] https://opendatalab.github.io/MinerU/reference/changelog/ (page metadata: repo updated 2026-12-09)
- 3.4 (2026-06-18): pipeline OCR upgraded to PP-OCRv6 (~11% OCR gain on OmniDocBench v1.6, vendor). [D] same page. Note: a Hugging Face discussion says the PP-OCRv6 unified model covers 50 languages and **not Arabic** [S] https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_rec/discussions/2 — candidate — not verified; if true, MinerU's pipeline Arabic path still uses the older v5 Arabic model.
- 4.x: four parsing tiers (Flash/Basic/Standard/Advanced), DocVortex native parsing, Tagged-PDF reading order, VLM served by llama.cpp, vLLM or LMDeploy, "accelerated inference on … Apple Silicon GPUs"; 4.4 mentions MLX health contracts. [D] same page. I found no changelog entry about Arabic or right-to-left reading order (searched "Arabic", "right-to-left"; absence is not evidence that it is unchanged).
- Third-party: in MORE (July 2026), **MinerU2.5 scored lowest overall (48.85)** of the seven models tested; HunyuanOCR 92.42, Gemini 3 91.61, PaddleOCR-VL 87.96, dots.ocr 84.31. [D] https://arxiv.org/html/2607.02956 (Tencent-authored, see above). The MinerU version is "MinerU2.5", not 2605.

#### 1.3 Other parsers

| Tool | What is new | Source |
|---|---|---|
| **HunyuanOCR** (Tencent, 1B) | Published 2025-11-24, missed by the May notes. Spotting, parsing, information extraction **and text-image translation** in one model; 1st in ICDAR 2025 DIMT (small-model track). Top of MORE (92.42 overall, conflict of interest noted). | [D] https://huggingface.co/papers/2511.19575 ; [D] https://arxiv.org/html/2607.02956 |
| **DeepSeek-OCR 2** | Released 2026-01-27; OmniDocBench v1.5 91.09 (vendor). Pre-dates May; not in the May notes. In MORE, DeepSeek-OCR (v1) scored **99.63 on Arabic-script reading order**. | [S] https://arxiv.org/abs/2601.20552 ; [D] https://arxiv.org/html/2607.02956 |
| **dots.mocr** | Latest release found is still 2026-03-19 (pre-May). No newer version found. | [S] https://huggingface.co/rednote-hilab/dots.mocr |
| **Mistral OCR 4** | 2026-06-23. 170 languages; boxes, block types, confidence scores; **self-hosted single container** option; $4 / 1,000 pages ($2 batch). OlmOCRBench 85.20 (vendor). Leads its own "Middle Eastern" group; no Arabic figure published. A product card on the page names `mistral-ocr-4-1` (OCR 4.1). | [D] https://mistral.ai/news/ocr-4/ |
| **olmOCR** | No release since 0.4.27 (2026-03-12). | [M] |
| **Marker / Surya** | Marker 2.2.1 (2026-11-27), Surya 0.24.1 (2026-12-04). Arabic status not re-checked. | [M] |
| **Docling** | 76 releases since May (2.158.0, 2026-12-10). "Granite Docling V2" reported 2026-11-30; Arabic flagged experimental in the earlier model. | [M]; [S] https://www.unite.ai/ibm-releases-granite-docling-v2-for-structured-document-conversion/ — candidate — not verified |
| **Qari-OCR** | A **v0.4.0** exists (evaluated in arXiv 2608.22366). On handwritten manuscript lines (Muharaf) it scored far worse than Tesseract (CER 194.7 with diacritics) — a handwriting set, not printed books, so it says little about mutercim's pages. No release note for v0.4 was read. | [D] https://arxiv.org/html/2608.22366 |

#### 1.4 Arabic-specific evidence

- **Diacritics cost VLMs heavily.** On Muharaf manuscript lines, Qwen2.5-VL-7B CER 86.7 with diacritics vs 70.4 stripped; the authors recommend reporting raw CER "for applications where tashkeel fidelity matters". Only sharpening helped as preprocessing; binarisation, denoising and CLAHE hurt. A 512-token generation cap produced a false negative on printed Arabic (SARD) that vanished at 2048 tokens. [D] https://arxiv.org/html/2608.22366 (Aug 2026). Scope: mostly handwritten manuscripts.
- **MDPBench** (arXiv 2603.28130, NeurIPS 2026 poster): still states that models misorder Arabic two-column documents. [S] https://arxiv.org/html/2603.28130v1 — the paper pre-dates PaddleOCR-VL-1.8, whose card reports a 94.20 Arabic score on the same benchmark.
- **Baseer** (Misraj, Sep 2025, Qwen2.5-VL-3B fine-tune): Arabic document-to-Markdown, WER 0.25 on its own Misraj-DocOCR set. Pre-dates May; not in the May notes. [S] https://arxiv.org/abs/2509.18174
- No benchmark found that targets **printed classical Arabic with full harakat, ornaments and footnotes** — the owner's books. Every number above is a proxy.

#### 1.5 Benchmark landscape

- OmniDocBench moved v1.6 (2026-04-10) → **v1.7 (2026-04-30)**; leaderboard additions through 2026-12-07 (PaddleOCR-VL-1.8, Ki-OCR, OvisOCR3, Sangfor-OCR, Youtu-Parsing-Omni). [D] https://raw.githubusercontent.com/opendatalab/OmniDocBench/main/README.md
- OmniDocBench covers Chinese and English only (stated in MORE). A May 2026 paper argues the top scores have saturated above 90% and may be contaminated. [S] https://arxiv.org/html/2605.07492 — so OmniDocBench rank says little about Arabic.

### Axis 2 — Layout-preserving translation tools

#### 2.1 Open source: BabelDOC / PDFMathTranslate-next

- Active: BabelDOC 0.8.2 (2026-12-08), 6 releases since May; pdf2zh-next 2.10.2 (2026-11-07); the old `pdf2zh` 1.x is frozen at 2025-07-11. Licence AGPL-3.0; 217 releases, 70 open issues. [M] ; [D] https://github.com/funstory-ai/BabelDOC
- Published as an ACL 2026 system demo ("Better Layout-Preserving PDF Translation via Intermediate Representation"). [S] https://aclanthology.org/2026.acl-demo.25/
- **Language scope, stated directly:** "Currently, this project mainly focuses on English-to-Chinese translation, and other scenarios have not been tested yet." [D] README. The supported-languages page (updated 2026-12-02) lists **Turkish (tr)** as a target with no ligature dependency; **Arabic is not in the list**; languages that "completely rely on ligatures" are "not currently support[ed]". [D] https://funstory-ai.github.io/BabelDOC/supported_languages/
- **Scanned input:** `ocr_mode=auto` raises `ScannedPDFError` when ≥80% of checked pages are scanned without a usable text layer; `--ocr-workaround` draws white rectangles under the translation and forces black text, and "assumes background is pure white, text is pure black". [D] README. It does not OCR a scan into structure; it needs a text layer.
- Has glossary CSVs and automatic term extraction. [D] README.
- Reading for mutercim: the target side (Turkish) is supported; the source side (Arabic with harakat, scanned, RTL, ornaments) is outside what the project states it has tested.

#### 2.2 Commercial document-translation APIs

| Service | Scanned input | RTL | Limits / cost | Other | Source |
|---|---|---|---|---|---|
| **Google Cloud Translation – Document Translation** | Native and scanned PDF; "translating scanned PDF files results in some formatting loss"; mixed native+scanned → scanned part **not translated** | "including translations to or from right-to-left languages" | Scanned PDF **20 pages** per online request; native 300 (with flag); priced per page | Glossaries, AutoML models; "shadow text" overlay issue on native PDFs | [D] https://docs.cloud.google.com/translate/docs/advanced/translate-documents (updated 2026-12-05) |
| **Azure Translator – Document Translation** | OCR on scanned PDF "while retaining the original layout"; text inside images in a document is not translated (FAQ, [S]) | not stated in passages read | Image translation priced per image | **New:** image-file translation (jpeg/png/bmp/webp, GA); batch PDF via Document Intelligence (better multi-column, footnotes); **LLM translation option (GPT-5.x deployment) in public preview** | [D] https://learn.microsoft.com/en-us/azure/ai-services/translator/document-translation/overview (updated 2026-08-07); [D] https://devblogs.microsoft.com/foundry/document-translation-build-2026/ (dated 2026-06-03 per search [S]) |
| **DeepL API** | API accepts pdf and **jpeg/jpg/png images**; for scanned documents DeepL "recommend[s] using our desktop and mobile apps" | not stated | Every pdf/docx/pptx/xlsx billed a **minimum 50,000 characters** on API plans | Glossaries, style profiles, translation memories, custom instructions | [D] https://developers.deepl.com/api-reference/document/upload-and-translate-a-document.md ; [D] https://www.deepl.com/en/features/document-translation/pdf (undated) |

Arabic and Turkish coverage of DeepL: candidate — not verified (the language page is client-rendered and did not load).

None of the three offers anything resembling mutercim's knowledge/glossary layering for classical religious terminology beyond flat glossaries, and all are cloud-only. Their use to mutercim is as a **comparison oracle** for layout fidelity, not as the pipeline.

### Axis 3 — Translation models for Arabic → Turkish

#### 3.1 Open weights (the local path)

- **Gemma 4** — announced **2026-04-02** (before the May notes, which chose Gemma 3). [S] https://blog.google/innovation-and-ai/technology/developers-tools/gemma-4/ . Model card [D] https://gemma.ai/models/gemma-4/model-card/ (modified 2026-11-20; tech report arXiv 2607.02770):
  - **Licence: Apache 2.0.** This removes the May "Gemma ToS vs Qwen Apache" decision (direction.md, decision 2).
  - Sizes: E2B, E4B, 12B Unified, **26B A4B MoE (25.2B total, 3.8B active)**, **31B dense**; context 256K (12B/26B/31B).
  - "Out-of-the-box support for 35+ languages, pre-trained on 140+ languages." Arabic and Turkish are not named in the passages read.
  - Unsloth publishes MLX builds (e.g. `gemma-4-26b-a4b-it-MLX-8bit`). [S] https://huggingface.co/unsloth/gemma-4-26b-a4b-it-MLX-8bit
- **Qwen3.5** (2026-02, Apache 2.0 per secondary source) and **Qwen3.6** (first open-weight variant 35B-A3B; collection updated Apr 22; 262,144-token native context; card highlights agentic coding). [S] https://www.alibabagroup.com/document-1960233590314762240 ; [D] https://huggingface.co/Qwen/Qwen3.6-35B-A3B . Language count and licence of 3.6: not found on the card passages read.
- **TranslateGemma** (2026-01-15, 4B/12B/27B on Gemma 3): no update found to the input cap the May notes rejected it for. [S] https://arxiv.org/abs/2601.09012v2
- **Qwen-MT**: still API-only; no open-weights release found. [S] https://www.alibabacloud.com/help/en/model-studio/machine-translation
- Serving: mlx-lm 0.32.2 (2026-10-16), mlx-vlm 0.8.4 (2026-12-07, 35 releases since May). [M]

#### 3.2 Frontier API models

- I found no primary-source frontier release list I could read in this session. Names seen: Gemini 3.5 Flash (2026-05-19), GPT-5.5 (2026-04-23), Claude Opus 4.7/4.8 [S] https://codersera.com/blog/ai-model-releases-may-2026-roundup/ ; "Gemini 4 Argon, GPT-6 Astra, Claude Opus 5.5, Qwen3.8-Max-0902" named on the PaddleOCR-VL-1.8 card [D]. All candidate — not verified as to availability and pricing.
- Azure Document Translation now routes to GPT-5.x on request (public preview). [D] Foundry post above.

#### 3.3 Evidence on Arabic, Turkish and the religious register

- **WMT26** (Oct 2026): 23 language pairs, 46 systems incl. 16 LLM/industry baselines; new contrastive human evaluation; document-level test sets. [D] https://aclanthology.org/2026.wmt-main.48/ . The only Arabic pair visible was English→Egyptian Arabic (figure file name `eng_Latn---arz_Arab` in the PDF); no Arabic→Turkish pair seen. The PDF body was not readable through the indexer.
- No 2026 study evaluating LLMs on **Arabic → Turkish**, or on classical/religious Arabic into any language other than English, was found. [S] searches above. The closest: Al-Shamela → English at scale with gpt-4o-mini (2025) [S] https://aclanthology.org/2025.clrel-1.5.pdf ; IslamicTurathBench (understanding, not translation) [S] https://arxiv.org/pdf/2608.04703 .
- Consequence: the May Spike 2 ("Gemma 3 27B is publication-quality on Anfas") remains the **only** ar→tr quality evidence that applies to this workload, and it is the project's own reading of 10 pages.

### Axis 4 — Rendering

#### 4.1 Typesetting engines

- **Typst 0.15.0** (2026-06-15), 0.15.1 (2026-07-17); PyPI binding `typst` 0.15.2 (2026-11-05). [D] https://typst.app/docs/changelog/0.15.0/ ; [M]
  - New: variable fonts; **Arabic Abjad numerals** in numbering; MathML in HTML export; experimental "bundle" export (HTML+PDF+PNG from one project); multiple PDF standards at once; PDF/UA tagging fixes.
  - Breaking: "Baseline information is now retained in many more parts of the layout engine"; numbering systems without zero no longer silently fall back to Arabic numerals.
  - No entry about RTL or kashida justification found in 0.15.0 (searched; absence is not evidence of a regression).
- XeLaTeX, WeasyPrint, pandoc, Chromium/HTML: not re-researched in this pass.
- PyMuPDF 2.2 (2026-11-25) — a major version since May; contents not read. [M]

#### 4.2 Erasing text from a scanned page (overlay rendering)

- No maintained successor to LaMa for document text erasure was found. IOPaint last released 2025-03-18 (PyPI) and its GitHub release is 2024-11; `simple-lama-inpainting` 2023-07. [M]
- **TextWand** (arXiv 2606.05730, submitted 2026-06-04): one model for scene-text removal, generation and replacement, with a benchmark (TextWand-Bench). [D] date only, https://arxiv.org/abs/2606.05730 ; weights/code availability: candidate — not verified.
- BabelDOC's scanned-page answer is a white rectangle under the new text (above). Google warns of "shadow text" on native PDFs. Both are evidence that **overlay is the weak point** of every tool surveyed, and no tool erases cleanly on a non-white background.

### Axis 5 — Image-editing models that replace text inside the image

| Model | Date | What the vendor says | Source |
|---|---|---|---|
| **Nano Banana 2** (Gemini 3.1 Flash Image) | 2026-02-26 [S] | "supports in-image localization, allowing you to generate or translate text across multiple languages directly within the image"; demo app "Global Ad Localizer"; paid API key required | [D] https://blog.google/innovation-and-ai/technology/developers-tools/build-with-nano-banana-2/ |
| **gpt-image-2** | 2026-04-21 | "improved multilingual text rendering", "localized", up to 2K; a "Thinking mode" | [D] https://community.openai.com/t/introducing-gpt-image-2-available-today-in-the-api-and-codex/1379479 |
| GPT Image 2.5 / **2.6** | 2.6 on 2026-11-04 | thread "Images, upgraded—introducing ChatGPT Images 2.6" listed as related (Nov 6) | [D] title only, same page; contents candidate — not verified |
| **Azure image translation** | GA, 2026-06 | Vision OCR → Translator → "renders the translated text back into the image in context"; sync and batch | [D] Foundry post above |
| Qwen-Image-Edit-2511, FireRed-Image-Edit-1.1, Step1X-Edit, FLUX.1-Kontext-dev, Bagel | 2025–2026 | open-weight editors evaluated in MultiTextEdit | [D] https://arxiv.org/html/2605.08163 |

**Independent measurement — MultiTextEdit** (arXiv 2605.08163, May 2026; 12 systems): "pronounced cross-lingual degradation for every model, **largest on Hebrew and Arabic** and smallest on Dutch and Spanish, concentrated in text accuracy and script fidelity"; outputs "preserve global layout and background fidelity yet distort script-specific forms". Nano Banana 2 ranked first on most semantic and pixel metrics; Qwen-Image-Edit-2511 was the strongest open-weight model semantically. [D]

Read for mutercim: in an ar→tr infographic the model must *read* Arabic and *write* Turkish. MultiTextEdit measures the written script; Turkish is Latin-script, the group with the least degradation, but Turkish was not one of its tested languages, and its letters ı/İ/ğ/ş are a specific risk no source above measures. Determinism, seeding and per-image cost at book scale: no primary figure read; prices seen only in secondary sources (dropped per evidence rule). Google image outputs and the "thinking" modes make byte-identical reruns unlikely — that is an inference, not a finding.

---

## (c) May choice → status today

Status values: **stands** (nothing found against it), **weakened** (new evidence cuts against it but does not replace it), **superseded** (a better-evidenced option now exists for the same slot), **open** (new options exist and only a spike can decide).

| # | May choice | Status | Evidence | What to try |
|---|---|---|---|---|
| 1 | MinerU 2.5-Pro as the single `parse` phase (already deferred after Spike 1) | **superseded** as the first candidate to test | PaddleOCR-VL-1.8 MDPBench Arabic 94.20 (vendor, 2026-12-03); MORE: MinerU2.5 lowest overall (48.85), PaddleOCR-VL best Arabic-script text (80.45). MinerU 2605 model claims "native multilingual OCR" — untested on Arabic. | Re-run Spike 1's Anfas pages (100, 200) on PaddleOCR-VL-1.8; MinerU 4.4 + 2605 VLM as the second arm only. |
| 2 | DocLayout-YOLO + Qari-OCR as the Arabic path | **stands, open** | No source beats Qari on printed diacritised Arabic. Qari v0.4.0 exists; its one published 2026 result is on handwriting. | Compare Qari vs PaddleOCR-VL-1.8 per region, raw CER **with** harakat, on the same crops. |
| 3 | Geometry RTL reading-order fixup is load-bearing | **weakened** | PP-DocLayoutV4 predicts reading order (D²RO); PaddleOCR-VL-1.8 reading-order ED 0.113 on OmniDocBench and Arabic 94.20 on MDPBench (vendor). MORE: DeepSeek-OCR 99.63 on Arabic-script reading order. MDPBench paper (pre-1.8) still reports Arabic 2-col misordering. | Score PP-DocLayoutV4 order on the 10–15 hand-verified 2-col pages the plan called for; keep the fixup as fallback until it loses. |
| 4 | Local translation: Gemma 3 27B IT 4-bit via MLX | **superseded** as the default candidate (untested) | Gemma 4 (2026-04-02): Apache 2.0, 31B dense and 26B A4B MoE (3.8B active), 256K context. No ar→tr measurement anywhere. | A/B Gemma 3 27B vs Gemma 4 31B vs 26B A4B on the Spike 2 pages, including the "حرز الأَلف مع الصاد" heading. Record tok/s on the M1 Max. |
| 5 | Qwen3 32B/8B as the Apache-2.0 alternative | **superseded** | Qwen3.5 (Feb) and Qwen3.6 (Apr) open weights; Gemma 4 is Apache 2.0 too, so the licence reason for a Qwen fallback is gone. | Include Qwen3.6-35B-A3B in the same A/B only if Gemma 4 disappoints. |
| 6 | License decision "Gemma ToS vs Qwen Apache" (direction.md decision 2) | **superseded** | Gemma 4 card: Apache 2.0. | Close the decision. |
| 7 | Chunk translation input to ≤2k tokens | **stands** (not re-researched) | Nothing found either way. | Revisit only if Gemma 4 output on whole sections reads better than chunks. |
| 8 | Reject TranslateGemma / Tower+ / ALMA / Aya | **stands** | No TranslateGemma cap change and no Qwen-MT weights found [S]. | — |
| 9 | Cloud LLMs in the failover chain; cloud doc APIs ruled out by local-first | **stands, open** | Azure doc translation now offers GPT-5.x; Mistral OCR 4 offers a self-hosted container (licence terms and Apple-silicon support not verified). Local-first still excludes them as the main path. | Use Google/Azure/DeepL once each as a layout-fidelity oracle on a native-PDF sample; note Google's 20-page scanned limit. |
| 10 | Typst lane, XeLaTeX as reference | **stands** | Typst 0.15.x: variable fonts, Abjad numbering, no RTL entry found; baseline-handling change is breaking. | Re-run the Spike 3 Anfas fixture on Typst 0.15.2 before upgrading. |
| 11 | PyMuPDF Story for region-positioned PDF assembly | **stands** (not re-researched) | PyMuPDF jumped to 2.x (2.2, 2026-11-25); changes not read. | Read the 2.x migration notes before bumping. |
| 12 | WeasyPrint avoided; pandoc for DOCX | **stands** (not re-researched) | — | — |
| 13 | Surya not used for Arabic | **stands** (not re-researched) | Surya 0.24.1; no Arabic evidence read. | — |
| 14 | (not in May) Use a layout-preserving translation tool | **open — not a fit for the main use** | BabelDOC: "mainly focuses on English-to-Chinese… other scenarios have not been tested"; scanned pages only black-on-white; Arabic absent from its language list; Turkish present as target. | Try BabelDOC once on a **digital** Arabic PDF to see how it handles the text layer; do not plan around it. |
| 15 | (not in May) Overlay translated text on the original scanned page | **open** | No maintained LaMa successor found; TextWand (Jun 2026) unverified; every tool surveyed falls back to white boxes. | Keep regenerate-the-document as the book path; overlay only for single images. |
| 16 | (not in May) Image-editing models for infographics | **open, single images only** | MultiTextEdit: Arabic is the worst script for every model; Nano Banana 2 and gpt-image-2 claim in-image localisation; Azure image translation is a staged pipeline (Vision OCR → Translator → re-render), not a generative edit. | Run the infographic already done by OpenCV+HTML through Nano Banana 2, gpt-image-2 and Azure image translation; compare Turkish letters ı/İ/ğ/ş and term fidelity. |
| 17 | May "re-research in 3–6 months" list | mixed | MinerU Arabic 2-col fix: no changelog entry found. TranslateGemma cap: no change found. Qwen-MT weights: none. New OmniDocBench entrants: yes (v1.7, PaddleOCR-VL-1.6/1.8, OvisOCR3, Ki-OCR, others). WheelNext/uv variant wheels: **not checked**. | — |

---

## Recommendations (separate from the evidence above)

These are my recommendations, ranked by how much a wrong May assumption would cost if left alone.

1. **Recommendation: spike PaddleOCR-VL-1.8 on the Spike 1 pages before any parse-phase work.** Basis: it is the only release since May that claims improvement on exactly the two failures (Arabic text, Arabic reading order) that deferred the parse collapse; the claim is vendor-only and dated 2026-12-03. Measure raw CER with harakat against Qari on the same crops, and reading order on the hand-verified 2-col set. Unknown cost: no MLX path is documented, so CPU speed on the M1 Max is the first thing to measure.
2. **Recommendation: replace Gemma 3 with a Gemma 4 A/B in the translate phase, and close the licence decision.** Basis: Gemma 4 pre-dates the May choice, is Apache 2.0, and its 26B A4B variant activates 3.8B parameters, which would likely cut the ~8 h/book figure (inference from parameter count, not measured). Quality must be re-read by the owner on the Spike 2 pages; no external ar→tr evidence exists.
3. **Recommendation: keep the regenerate-the-book path (parse → translate → Typst) as the main line; do not adopt BabelDOC or a commercial API for the books.** Basis: BabelDOC states it is untested outside en→zh and needs a text layer; Google caps scanned PDFs at 20 pages per request; all three APIs are cloud-only and none handles classical terminology beyond flat glossaries.
4. **Recommendation: for single images, test an image-editing model against the current OpenCV+HTML method, and keep the current method as the default until a model wins on Turkish letters and terms.** Basis: MultiTextEdit measured Arabic as the hardest script for every model, while the current method types Turkish with a real font, so the letters are exact by construction.
5. **Recommendation: pin parser versions.** Basis: MinerU shipped 53 releases and a major version since May; Docling 76. A spike result is only reproducible against a pinned version.

## Not covered in this pass

WeasyPrint, pandoc, Chromium/HTML Arabic and Turkish shaping, uv/WheelNext, Surya's Arabic status, frontier-model pricing, image-model per-call pricing (seen only in secondary sources and dropped), DeepL's Arabic/Turkish language list.
