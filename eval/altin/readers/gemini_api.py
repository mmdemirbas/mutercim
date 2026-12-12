# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = [
#   "google-genai==3.9.0",
#   "pillow==13.0.0",
# ]
# ///
"""Gemini through the API: one generateContent call per region crop (or, with
--per-page, one per page carrying all its crops), no agent.

    uv run eval/altin/readers/gemini_api.py arsiv/altin-set arsiv/altin-set/readers/gemini-api \\
        --pages anfas1-011 ... [--model gemini-4-hydrogen] [--thinking-level low] [--per-page]
    uv run eval/altin/readers/gemini_api.py --summary arsiv/altin-set/readers/gemini-api-hydrogen

Measures what a direct call costs next to the race's Antigravity agent. The
key comes from GEMINI_API_KEY (mutercim's own variable; `example/.env` holds
one, git-ignored), never from an argument. The system prompt condenses the
transcription rules of `arsiv/altin-set/antigravity/BRIEF.md`. Each region's
usage metadata (prompt, output and thinking tokens) goes into the page's
meta file. Calls run one at a time with a pause between them; a 429 waits and
asks again, because the quota is the account's, not the run's; a 503
(model overloaded) waits the same way.
"""

from __future__ import annotations

import argparse
import io
import os
import sys
import time
from pathlib import Path

from google import genai
from google.genai import errors, types
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

SYSTEM_PROMPT = """\
You transcribe one region cut from a scanned page of a printed Arabic book.
Output only the text of the image, nothing else: no comments, no code fences.

- Arabic exactly as printed: every letter, every haraka (fatha, damma, kasra,
  sukun, shadda, tanwin, dagger alif) where the print has one, and none where
  it has none. Do not add, complete or correct harakat.
- Do not normalise: keep hamza forms (أ إ آ ء ؤ ئ), ى vs ي, ة vs ه as printed.
  Keep Arabic-Indic digits (١٢٣) as printed.
- Do not fix the text from memory: transcribe what this print shows, even
  where you know another wording of a famous hadith.
- Keep the printed line breaks: one output line per printed line.
- Punctuation as printed: « » ( ) ﴿ ﴾ ، ؛ : . ؟ ! and footnote markers like (١).
- Honorific glyphs: write the single Unicode symbol: ﷺ for "salla Allahu
  alayhi wa sallam", ﵁ for "radiya Allahu anhu", ﵂ for "anha", ﵄ for
  "anhuma", ﵃ for "anhum", ﵇ for "alayhi as-salam", ﷻ for "jalla jalaluhu".
  If a glyph is none of these, describe it in [square brackets].
- A word you cannot read: write your best reading followed by [?].
"""
USER_PROMPT = "Transcribe this region."
PAUSE_S = 2.0


PAGE_PROMPT = """\
These images are the regions of one page, in reading order; each image follows
its region id. For every region write a line `### <region id>` and then its
text, in the same order. Do not skip or merge regions."""
TOKEN_KEYS = ("prompt_tokens", "output_tokens", "thinking_tokens")


def summarize(out: Path) -> None:
    """Print token mean and range per call and per page from OUT/*.meta.json."""
    import json
    import statistics

    metas = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(out.glob("*.meta.json"))]
    calls = [m["usage"] for m in metas if "usage" in m] + [r for m in metas for r in m["regions"] if "prompt_tokens" in r]
    pages = [m["usage"] if "usage" in m else {k: sum(r[k] for r in m["regions"]) for k in TOKEN_KEYS} for m in metas]
    for label, rows in (("call", calls), ("page", pages)):
        print(f"{out.name}: {len(rows)} {label}s")
        for k in TOKEN_KEYS:
            v = [r[k] for r in rows]
            print(f"  {k:<16} mean {statistics.mean(v):8.0f}  min {min(v):6d}  max {max(v):6d}  sum {sum(v):7d}")
    secs = [m["seconds"] for m in metas]
    print(f"  page seconds     mean {statistics.mean(secs):8.1f}  min {min(secs):6.1f}  max {max(secs):6.1f}")


def png_part(image: Image.Image) -> types.Part:
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return types.Part.from_bytes(data=buf.getvalue(), mime_type="image/png")


def usage(resp: types.GenerateContentResponse, waited: int) -> dict:
    u = resp.usage_metadata
    return {
        "prompt_tokens": u.prompt_token_count, "output_tokens": u.candidates_token_count,
        "thinking_tokens": u.thoughts_token_count or 0, "total_tokens": u.total_token_count,
        "prompt_details": [{"modality": d.modality.value, "tokens": d.token_count}
                           for d in (u.prompt_tokens_details or [])],
        "rate_limit_wait_s": waited, "model_version": resp.model_version,
        "finish_reason": resp.candidates[0].finish_reason.value if resp.candidates else None,
    }


def clean(text: str | None) -> str:
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`").split("\n", 1)[-1]
    return text


def read_whole_pages(a: argparse.Namespace, call, settings: dict) -> None:
    """One call per page: every region crop in one request, `### id` blocks back."""
    import json
    import platform

    a.out.mkdir(parents=True, exist_ok=True)
    for page in common.pages_to_read(a):
        spec = json.loads((a.arsiv / "regions" / f"{page}.json").read_text(encoding="utf-8"))
        regions = [r for r in spec["regions"] if r["type"] != "separator"]
        contents: list = []
        for r in regions:
            with Image.open(a.arsiv / "crops" / page / f"{r['id']}.png") as im:
                contents += [f"### {r['id']}", png_part(im.convert("RGB"))]
        contents.append(PAGE_PROMPT)
        t0 = time.monotonic()
        resp, waited = call(contents)
        secs = time.monotonic() - t0
        got: dict[str, list[str]] = {}
        cur = None
        for ln in clean(resp.text).splitlines():
            if ln.strip().startswith("### "):
                cur = ln.strip()[4:].strip()
                got[cur] = []
            elif cur is not None and ln.strip():
                got[cur].append(ln.strip())
        missing = [r["id"] for r in regions if r["id"] not in got]
        blocks = [f"### {r['id']}\n" + "\n".join(got.get(r["id"], [])) for r in regions]
        (a.out / f"{page}.txt").write_text("\n".join(blocks) + "\n", encoding="utf-8")
        u = usage(resp, waited)
        (a.out / f"{page}.meta.json").write_text(json.dumps({
            "page": page, "seconds": round(secs, 2), "settings": settings, "usage": u,
            "missing_regions": missing, "extra_regions": sorted(set(got) - {r["id"] for r in regions}),
            "machine": f"{platform.machine()} {platform.mac_ver()[0]}",
            "regions": [{"id": r["id"], "type": r["type"], "chars": sum(map(len, got.get(r["id"], [])))}
                        for r in regions],
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{page}: {secs:.1f}s prompt {u['prompt_tokens']} out {u['output_tokens']} "
              f"thinking {u['thinking_tokens']} missing {missing}", flush=True)


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--summary":
        summarize(Path(sys.argv[2]))
        return 0
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--model", default="gemini-4-carbon")
    ap.add_argument("--thinking-level", default=None, help="e.g. low; default: the model's own")
    ap.add_argument("--per-page", action="store_true", help="one call per page instead of one per region")
    own, rest = ap.parse_known_args()
    sys.argv = [sys.argv[0], *rest]
    a = common.parse_args(__doc__)

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    thinking = types.ThinkingConfig(thinking_level=own.thinking_level) if own.thinking_level else None
    config = types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT, temperature=0, thinking_config=thinking)

    def call(contents: list) -> tuple[types.GenerateContentResponse, int]:
        waited = 0
        for wait in (10, 30, 60, 120, None):
            try:
                resp = client.models.generate_content(model=own.model, contents=contents, config=config)
                break
            except errors.APIError as e:
                # 429: the account's per-minute quota; 503: the model is
                # overloaded ("high demand"). A per-day quota (or a model the
                # tier does not offer: limit 0) will not clear by waiting.
                if e.code not in (429, 503) or wait is None or "PerDay" in str(e):
                    raise
                print(f"{e.code}, waiting {wait}s", flush=True)
                time.sleep(wait)
                waited += wait
        time.sleep(PAUSE_S)
        return resp, waited

    def read(image: Image.Image) -> tuple[str, dict]:
        resp, waited = call([png_part(image), USER_PROMPT])
        return clean(resp.text), usage(resp, waited)

    settings = {"model": own.model, "thinking_level": own.thinking_level, "temperature": 0,
                "per_page": own.per_page, "system_prompt": SYSTEM_PROMPT,
                "user_prompt": PAGE_PROMPT if own.per_page else USER_PROMPT, "google-genai": genai.__version__}
    if own.per_page:
        read_whole_pages(a, call, settings)
    else:
        common.read_pages(a, read, settings)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
