# /// script
# requires-python = ">=3.11"
# ///
"""Classify a reader's word-level differences from the gold references.

    uv run eval/altin/readers/error_classes.py ARSIV READER_DIR [--pages P...] [--examples N]

Both sides go through score.py's form (norm.canonical, then norm.lafz), region
by region (matched by id), and are compared word by word (difflib). Each
differing stretch gets one class:

  harakat    same letters, different marks
  letters    same number of words, different letters (one word or several)
  spacing    same characters once spaces are removed
  honorific  differs only in honorific glyphs (or a glyph against a spelled-out form)
  dropped    words in the reference that the output lacks
  invented   words in the output that the reference lacks
  mixed      words replaced by a different number of words

Words are tokens: a run of letters with their marks, a number, or one other
character (punctuation, honorific glyph). A stretch touching a spot the owner
left open in final/ is counted apart and not classified (score.py masks those
spots too). This counts stretches, not characters: it is for reading the kinds
of error, not for scores. Prints counts per class and up to N examples
per class (words only, a few at a time).
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from norm import HARAKAT, HONORIFICS, canonical, lafz, strip_harakat  # noqa: E402
from textfile import read_blocks  # noqa: E402

HON_WORDS = ("صلى", "رضي", "عليه", "تعالى", "سبحانه", "وسلم", "عنه", "عنها", "عنهما", "عنهم", "السلام")


_MARKS = "".join(sorted(HARAKAT))
#: A token: a run of Arabic letters with their marks, a run of digits, or any
#: other single character (punctuation, an honorific glyph, a bracket).
TOKEN = re.compile(f"[\u0621-\u063a\u0641-\u064a\u0671-\u06d3{re.escape(_MARKS)}]+|[0-9]+|\\S")


def tokens(text: str) -> list[tuple[str, int, int]]:
    """(token in score.py's form, start, end) over a text already in canonical
    form, offsets into that text."""
    return [(lafz(m.group()), m.start(), m.end()) for m in TOKEN.finditer(text)]


def form(text: str) -> list[str]:
    return [t for t, _, _ in tokens(canonical(text))]


def classify(ref: list[str], out: list[str]) -> str:
    r, o = " ".join(ref), " ".join(out)
    if not out:
        return "dropped"
    if not ref:
        return "invented"
    if r.replace(" ", "") == o.replace(" ", ""):
        return "spacing"
    if any(c in HONORIFICS for c in r + o):
        rs = "".join(c for c in r if c not in HONORIFICS)
        os_ = "".join(c for c in o if c not in HONORIFICS)
        if strip_harakat(rs).replace(" ", "") == strip_harakat(os_).replace(" ", "") or any(w in o for w in HON_WORDS) or any(w in r for w in HON_WORDS):
            return "honorific"
    if strip_harakat(r) == strip_harakat(o):
        return "harakat"
    if len(ref) == len(out):
        return "letters"
    return "mixed"


def load_output(path: Path) -> dict[str, str]:
    if path.suffix == ".json":
        return {r["id"]: r.get("text", "") for r in json.loads(path.read_text(encoding="utf-8"))["regions"] if r.get("id")}
    return {k: "\n".join(v) for k, v in read_blocks(path).items()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("arsiv", type=Path)
    ap.add_argument("reader", type=Path)
    ap.add_argument("--pages", nargs="*")
    ap.add_argument("--examples", type=int, default=4)
    a = ap.parse_args()
    pages = a.pages or sorted(p.stem for p in (a.arsiv / "final").glob("*.json"))
    counts: Counter[str] = Counter()
    words: Counter[str] = Counter()
    examples: dict[str, list[str]] = defaultdict(list)
    for pid in pages:
        found = [p for p in (a.reader / f"{pid}.txt", a.reader / f"{pid}.json") if p.exists() and p.stat().st_size]
        if not found:
            continue
        out = load_output(found[0])
        ref = json.loads((a.arsiv / "final" / f"{pid}.json").read_text(encoding="utf-8"))
        for r in ref["regions"]:
            if r["type"] == "separator":
                continue
            rt = tokens(r["text"])  # final/ texts are canonical already; dispute offsets point into them
            rw, ow = [t for t, _, _ in rt], form(out.get(r["id"], ""))
            spans = [(d["start"], d["end"]) for d in r.get("disputes", [])]
            masked = [any(s0 < e and st < e0 or (s0 == e0 and st <= s0 <= e) for s0, e0 in spans) for _, st, e in rt]
            for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, rw, ow, autojunk=False).get_opcodes():
                if op == "equal":
                    continue
                if any(masked[max(0, i1 - 1):i2 + 1]):  # touches a spot the owner left open
                    counts["(open dispute)"] += 1
                    continue
                c = classify(rw[i1:i2], ow[j1:j2])
                counts[c] += 1
                words[c] += max(i2 - i1, j2 - j1)
                if len(examples[c]) < a.examples:
                    examples[c].append(f"{pid}/{r['id']}: [{' '.join(rw[i1:i2][:4])}] -> [{' '.join(ow[j1:j2][:4])}]")
    for c, n in counts.most_common():
        print(f"{c:<10} {n:5d} stretches, {words[c]:5d} words")
        for e in examples[c]:
            print("    ", e)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
