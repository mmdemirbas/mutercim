# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Speed, glossary consistency and mechanical defects of the translation runs.

    uv run eval/ceviri/analyze.py ARSIV [--glossary config/glossary.yaml] [--json OUT]

Reads ARSIV/altin-set/final/<page>.json (the Arabic) and every
ARSIV/ceviri/runs/<model>/ (translate/main.go's output), and prints three
markdown tables that quote no book text: speed, glossary hits and misses,
defect counts. --json writes every per-region finding, translations not
included, for the review page and for a closer look.

No quality score: there is no gold Turkish. These are the checks a machine
can make without one.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import yaml

SKIP_TYPES = ("page-number", "separator")

# --- Arabic matching, as the solver does it (internal/solver/solver.go) -------

TASHKEEL = re.compile("[ً-ْٰ]")
PROCLITICS = "وفبكل"


def strip_tashkeel(s: str) -> str:
    return TASHKEEL.sub("", s)


def is_ar_letter(ch: str) -> bool:
    return unicodedata.category(ch).startswith("L") and (
        "؀" <= ch <= "ۿ" or "ݐ" <= ch <= "ݿ" or "ﭐ" <= ch <= "﻿")


def ar_word_match(text: str, term: str) -> bool:
    """`term` occurs in `text` as whole words, tashkeel ignored. A word may
    carry up to two proclitic letters (و ف ب ك ل) in front; nothing may follow
    the term's last letter. The solver itself uses a bare substring test, so a
    term can reach the prompt without passing this one."""
    text, term = strip_tashkeel(text), strip_tashkeel(term)
    if not term:
        return False
    start = text.find(term)
    while start >= 0:
        end = start + len(term)
        after_ok = end == len(text) or not is_ar_letter(text[end])
        i = start
        while i > 0 and start - i < 2 and text[i - 1] in PROCLITICS:
            i -= 1
        before_ok = i == 0 or not is_ar_letter(text[i - 1])
        if after_ok and before_ok:
            return True
        start = text.find(term, start + 1)
    return False


def solver_match(text: str, term: str) -> bool:
    t = strip_tashkeel(term)
    return bool(t) and t in strip_tashkeel(text)


# --- Turkish matching --------------------------------------------------------

FOLD = str.maketrans({"â": "a", "î": "i", "û": "u", "’": "'", "‘": "'", "-": " "})


def tr_lower(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def tr_has(text: str, form: str, lenient: bool = False) -> bool:
    """`form` occurs in `text`, case ignored the Turkish way. Lenient also
    drops circumflexes and treats hyphens as spaces."""
    a, b = tr_lower(text), tr_lower(form)
    if lenient:
        a, b = a.translate(FOLD), b.translate(FOLD)
        a, b = re.sub(r"\s+", " ", a), re.sub(r"\s+", " ", b)
    return b in a


# --- Inputs ------------------------------------------------------------------


def as_list(v) -> list[str]:
    if v is None:
        return []
    return [v] if isinstance(v, str) else [str(x) for x in v]


def load_glossary(path: Path) -> list[dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    out = []
    for e in data.get("entries", []):
        ar, tr = as_list(e.get("ar")), as_list(e.get("tr"))
        if ar and tr:
            out.append({"ar": ar, "tr": tr})
    return out


def load_gold(arsiv: Path) -> dict[str, list[dict]]:
    pages = {}
    for f in sorted((arsiv / "altin-set" / "final").glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        regions = sorted(d["regions"], key=lambda r: r["order"])
        pages[d["page"]] = [{"id": r["id"], "type": r["type"], "text": r["text"]} for r in regions]
    return pages


def load_runs(arsiv: Path) -> dict[str, dict]:
    """{model: {"run": run.json, "pages": {page: <page>.json}}}"""
    runs = {}
    for d in sorted((arsiv / "ceviri" / "runs").glob("*/")):
        info_f = d / "run.json"
        if not info_f.is_file():
            continue
        info = json.loads(info_f.read_text(encoding="utf-8"))
        pages = {}
        for f in sorted(d.glob("*.json")):
            if f.name != "run.json":
                pages[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        runs[info["model"]] = {"run": info, "pages": pages, "dir": d.name}
    return runs


def translations(page_result: dict | None) -> dict[str, str] | None:
    """Region id -> Turkish, or None when the stage produced no page."""
    if not page_result or not page_result.get("translated"):
        return None
    return {r["id"]: r.get("translated_text") or "" for r in page_result["translated"]["regions"]}


# --- Checks ------------------------------------------------------------------


def glossary_findings(ar: str, tr: str, glossary: list[dict]) -> list[dict]:
    """One finding per glossary entry whose Arabic is in the region."""
    out = []
    for e in glossary:
        hit_form = next((f for f in e["ar"] if ar_word_match(ar, f)), None)
        if hit_form is None:
            continue
        out.append({"ar": e["ar"][0], "tr": e["tr"],
                    "strict": any(tr_has(tr, f) for f in e["tr"]),
                    "lenient": any(tr_has(tr, f, lenient=True) for f in e["tr"])})
    return out


# Honorific ligatures the gold text uses for phrases the glossary lists only
# spelled out; the solver's substring test cannot see them.
LIGATURES = {"﵁": "رضي الله عنه", "﵃": "رضي الله عنهم", "﵄": "رضي الله عنهما",
             "﵇": "عليه السلام", "﷾": "سبحانه وتعالى"}


def ligature_findings(ar: str, tr: str, glossary: list[dict]) -> list[dict]:
    out = []
    for lig, spelled in LIGATURES.items():
        if lig not in ar:
            continue
        e = next((g for g in glossary if spelled in g["ar"]), None)
        if e is None:
            out.append({"ar": spelled, "tr": [], "strict": None, "lenient": None, "ligature": True})
            continue
        out.append({"ar": spelled, "tr": e["tr"], "ligature": True,
                    "strict": any(tr_has(tr, f) for f in e["tr"]),
                    "lenient": any(tr_has(tr, f, lenient=True) for f in e["tr"])})
    return out


NOTE = re.compile(r"(?i)(\bnot(?:lar)?\s*:|çevirmen|mütercim(?:in)? not|açıklama\s*:|\bnote\s*:|translator|\[\s*(?:not|açıklama|n\.b))")
ENGLISH = re.compile(r"(?i)\b(the|and|of|is|which|that|with|from|this)\b")


def letters(s: str) -> tuple[int, int]:
    """(Arabic letters, Latin letters); honorific ligatures (U+FDxx) are not
    counted as Arabic left untranslated."""
    ar = sum(1 for ch in s if is_ar_letter(ch) and not "ﴀ" <= ch <= "﷿")
    la = sum(1 for ch in s if unicodedata.category(ch).startswith("L") and ch.isascii() or ch in "çğıöşüâîûÇĞİÖŞÜÂÎÛ")
    return ar, la


def defects(ar: str, tr: str | None, others: dict[str, str]) -> list[str]:
    """Mechanical defects of one region's translation. `others` are the same
    model's translations of the page's other regions."""
    if tr is None:
        return ["sayfa-yok"]
    if not tr.strip():
        return ["bos"]
    out = []
    a_letters, l_letters = letters(tr)
    if a_letters > 0.15 * (a_letters + l_letters):
        out.append("arapca-kaldi")
    src = len(strip_tashkeel(ar))
    if src >= 40 and len(tr) < 0.5 * src:
        out.append("kisa")
    if src >= 20 and len(tr) > 4 * src:
        out.append("uzun")
    for oid, otext in others.items():
        if len(tr) >= 40 and len(otext) >= 40 and SequenceMatcher(None, tr, otext).ratio() > 0.8:
            out.append(f"baska-bolge:{oid}")
    if NOTE.search(tr):
        out.append("not-eklendi")
    if len(ENGLISH.findall(tr)) >= 3:
        out.append("ingilizce")
    return out


# --- Per model ---------------------------------------------------------------


def analyze_model(gold: dict[str, list[dict]], run: dict, glossary: list[dict]) -> dict:
    regions, gl_rows = [], []
    for page, gregions in gold.items():
        result = run["pages"].get(page)
        tmap = translations(result)
        texts = {r["id"]: (tmap or {}).get(r["id"], "") for r in gregions if r["type"] not in SKIP_TYPES}
        for r in gregions:
            if r["type"] in SKIP_TYPES:
                continue
            tr = None if tmap is None else tmap.get(r["id"], "")
            others = {k: v for k, v in texts.items() if k != r["id"]}
            g = glossary_findings(r["text"], tr or "", glossary) + ligature_findings(r["text"], tr or "", glossary)
            for x in g:
                gl_rows.append({"page": page, "region": r["id"], **x})
            regions.append({"page": page, "region": r["id"], "defects": defects(r["text"], tr, others),
                            "glossary": g})
    return {"regions": regions, "glossary": gl_rows, "speed": speed(run)}


def speed(run: dict) -> dict:
    pages = [p for p in run["pages"].values() if p.get("metrics")]
    info = run["run"]
    ev = sum(p["metrics"]["eval_count"] for p in pages)
    ev_ns = sum(p["metrics"]["eval_duration"] for p in pages)
    pe = sum(p["metrics"]["prompt_eval_count"] for p in pages)
    pe_ns = sum(p["metrics"]["prompt_eval_duration"] for p in pages)
    walls = [p["wall_seconds"] for p in pages]
    return {
        "model": info["model"], "digest": info["digest"][:12], "size_gb": info["size_bytes"] / 1e9,
        "quant": (info.get("details") or {}).get("quantization_level", "?"),
        "load_s": info["load_wall_seconds"], "pages": len(pages),
        "out_tok_s": ev / (ev_ns / 1e9) if ev_ns else 0.0,
        "prompt_tok_s": pe / (pe_ns / 1e9) if pe_ns else 0.0,
        "s_per_page": statistics.mean(walls) if walls else 0.0,
        "s_page_min": min(walls, default=0.0), "s_page_max": max(walls, default=0.0),
        "out_tokens": ev, "thinking_chars": sum(len(p.get("thinking") or "") for p in pages),
        "length_stops": sum(1 for p in pages if p["metrics"].get("done_reason") == "length"),
        "failed_pages": sorted(p["page"] for p in run["pages"].values() if p.get("error")),
        "retries": sum(len(p.get("retries") or []) for p in run["pages"].values()),
        "ps_size_gb": info["peak_ps_size_bytes"] / 1e9, "rss_gb": info["peak_runner_rss_bytes"] / 1e9,
        "context_length": info["context_length"],
    }


# --- Report ------------------------------------------------------------------


def report(results: dict[str, dict]) -> str:
    lines = ["| Model | Quant | Load s | Out tok/s | Prompt tok/s | s/page (min–max) | ollama ps GB | Runner RSS GB | Context | Thinking chars | Retries | Failed pages |",
             "|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---|"]
    for m, r in results.items():
        s = r["speed"]
        lines.append(f"| {m} | {s['quant']} | {s['load_s']:.1f} | {s['out_tok_s']:.1f} | {s['prompt_tok_s']:.0f} | "
                     f"{s['s_per_page']:.0f} ({s['s_page_min']:.0f}–{s['s_page_max']:.0f}) | {s['ps_size_gb']:.1f} | "
                     f"{s['rss_gb']:.1f} | {s['context_length']} | {s['thinking_chars']} | {s['retries']} | {', '.join(s['failed_pages']) or '—'} |")
    lines += ["", "| Model | Glossary checks | Strict hits | Lenient hits | Misses (lenient) | Ligature checks | Ligature hits |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for m, r in results.items():
        plain = [g for g in r["glossary"] if not g.get("ligature")]
        lig = [g for g in r["glossary"] if g.get("ligature") and g["strict"] is not None]
        lines.append(f"| {m} | {len(plain)} | {sum(g['strict'] for g in plain)} | {sum(g['lenient'] for g in plain)} | "
                     f"{sum(not g['lenient'] for g in plain)} | {len(lig)} | {sum(g['lenient'] for g in lig)} |")
    kinds = sorted({d.split(":")[0] for r in results.values() for x in r["regions"] for d in x["defects"]})
    lines += ["", "| Model | Regions | " + " | ".join(kinds) + " |", "|---|---:|" + "---:|" * len(kinds)]
    for m, r in results.items():
        counts = [sum(1 for x in r["regions"] if any(d.split(":")[0] == k for d in x["defects"])) for k in kinds]
        lines.append(f"| {m} | {len(r['regions'])} | " + " | ".join(map(str, counts)) + " |")
    lines += ["", "Glossary misses (lenient), per model:", ""]
    for m, r in results.items():
        miss = [g for g in r["glossary"] if not g.get("ligature") and not g["lenient"]]
        lines.append(f"- {m}: " + ("; ".join(f"{g['page']}/{g['region']} {g['ar']} → {g['tr'][0]}" for g in miss) or "none"))
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("arsiv", type=Path)
    ap.add_argument("--glossary", type=Path, default=Path("config/glossary.yaml"))
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    glossary, gold, runs = load_glossary(a.glossary), load_gold(a.arsiv), load_runs(a.arsiv)
    results = {m: analyze_model(gold, run, glossary) for m, run in runs.items()}
    print(report(results))
    if a.json:
        a.json.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
