# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "rapidfuzz"]
# ///
"""Merge two independent readings of a gold-set page into its reference.

    uv run eval/altin/merge.py ARSIV PAGE_ID --base SRC --other SRC [--witness FILE]

Reads sources/<SRC>/PAGE_ID.txt for both sources (### region blocks, one line
per printed line) and regions/PAGE_ID.json. Writes reference/PAGE_ID.json and
one crop per disagreement under disputes/PAGE_ID/.

Where the two agree (after norm.canonical), the text is accepted. Where they
do not, nothing is decided: the reference keeps the base source's text at that
spot and records a dispute with every candidate, its character offsets in the
region text, its printed line, a kind and a crop of the line. The scorer leaves
disputed spans out. Kinds:
  spacing    the same characters, split into words differently
  harakat    the same letters, different vowel marks
  honorific  the same letters apart from honorific glyphs
  unread     one source marked the span "[?]": the other's reading stands alone
  letters    anything else (a missing word counts here)

--witness FILE adds a third, partial source for hadith regions (type matn): a
plain-text edition of the collection. For each letters/honorific dispute in a
matn region, the witness's wording at that spot (harakat stripped, located by
alignment) is added as one more candidate. It never creates a dispute.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image
from rapidfuzz.distance import Levenshtein

from norm import HARAKAT, HONORIFICS, canonical, strip_harakat
from textfile import read_blocks

#: What a source writes for a run it could not read (glyph_source.UNREAD).
UNREAD = "[?]"
TOKEN = re.compile(r"[^\s" + re.escape("،؛؟:.!?,;()[]{}«»\"'-*/﴾﴿") + r"]+|[^\s]")


@dataclass
class Tok:
    text: str
    start: int
    end: int


def region_text(lines: list[str]) -> str:
    """A region's canonical text, printed lines joined by newlines."""
    return "\n".join(c for c in (canonical(line) for line in lines) if c)


def tokens(text: str) -> list[Tok]:
    return [Tok(m.group(), m.start(), m.end()) for m in TOKEN.finditer(text)]


def kind(a: str, b: str) -> str:
    if UNREAD in a or UNREAD in b:
        return "unread"
    sa, sb = re.sub(r"\s", "", a), re.sub(r"\s", "", b)
    if sa == sb:
        return "spacing"
    ha, hb = strip_harakat(sa), strip_harakat(sb)
    if ha == hb:
        return "harakat"
    if "".join(c for c in ha if c not in HONORIFICS) == "".join(c for c in hb if c not in HONORIFICS):
        return "honorific"
    return "letters"


def _span(toks: list[Tok], i1: int, i2: int, end_of_text: int) -> tuple[int, int]:
    if i1 < i2:
        return toks[i1].start, toks[i2 - 1].end
    pos = toks[i1].start if i1 < len(toks) else end_of_text
    return pos, pos


def disagreements(base: str, other: str) -> list[tuple[int, int, str]]:
    """(start, end, other's text) for every spot where `other` differs from
    `base`; offsets are into `base`. Word level; inside a replaced block the
    words are paired again on their harakat-free form, so one wrong vowel
    flags one word, not a line."""
    bt, ot = tokens(base), tokens(other)
    out: list[tuple[int, int, str]] = []

    def emit(i1: int, i2: int, j1: int, j2: int) -> None:
        s, e = _span(bt, i1, i2, len(base))
        os_, oe = _span(ot, j1, j2, len(other))
        out.append((s, e, other[os_:oe]))

    sm = difflib.SequenceMatcher(None, [t.text for t in bt], [t.text for t in ot], autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        if tag != "replace":
            emit(i1, i2, j1, j2)
            continue
        inner = difflib.SequenceMatcher(
            None, [strip_harakat(t.text) for t in bt[i1:i2]], [strip_harakat(t.text) for t in ot[j1:j2]], autojunk=False
        )
        for t2, a1, a2, b1, b2 in inner.get_opcodes():
            if t2 == "equal":
                for k in range(a2 - a1):
                    if bt[i1 + a1 + k].text != ot[j1 + b1 + k].text:
                        emit(i1 + a1 + k, i1 + a1 + k + 1, j1 + b1 + k, j1 + b1 + k + 1)
            else:
                emit(i1 + a1, i1 + a2, j1 + b1, j1 + b2)
    return out


class Witness:
    """A plain-text edition, harakat stripped, for locating a region's wording."""

    def __init__(self, path: Path) -> None:
        self.text = strip_harakat(canonical(path.read_text(encoding="utf-8")))

    def window(self, region: str) -> tuple[str, list[int]] | None:
        """The witness passage matching `region` and, per character of the
        region's stripped form, its position in that passage (-1: no match)."""
        flat = strip_harakat(region.replace("\n", " "))
        step = max(1, len(flat) // 6)
        hits = []
        for i in range(0, max(1, len(flat) - 18), step):
            found = self.text.find(flat[i : i + 18])
            if found >= 0:
                hits.append(found - i)
        if not hits:
            return None
        at = sorted(hits)[len(hits) // 2]
        lo, hi = max(0, at - len(flat) // 3), min(len(self.text), at + len(flat) + len(flat) // 3)
        passage = self.text[lo:hi]
        pos = [-1] * (len(flat) + 1)
        for op in Levenshtein.opcodes(flat, passage):
            if op.tag == "equal":
                for k in range(op.src_end - op.src_start):
                    pos[op.src_start + k] = op.dest_start + k
        pos[len(flat)] = len(passage)
        return passage, pos

    @staticmethod
    def wording(region: str, passage: str, pos: list[int], start: int, end: int) -> str | None:
        """The witness's text for region[start:end] (offsets into the canonical
        region text), widened to whole words."""
        index = [i for i, c in enumerate(region) if c not in HARAKAT]
        s = sum(1 for i in index if i < start)
        e = sum(1 for i in index if i < end)
        left = next((pos[k] for k in range(s, -1, -1) if pos[k] >= 0), None)
        right = next((pos[k] for k in range(e, len(pos)) if pos[k] >= 0), None)
        if left is None or right is None or right < left or right - left > 4 * (end - start) + 40:
            return None
        while left > 0 and not passage[left - 1].isspace():
            left -= 1
        while right < len(passage) and not passage[right].isspace():
            right += 1
        return passage[left:right].strip()


def crop(page: Image.Image, box: list[int], n_lines: int, line: int, out: Path) -> None:
    """The printed line holding a dispute, with half a line of margin."""
    x0, y0, x1, y1 = box
    step = (y1 - y0) / max(1, n_lines)
    top = int(y0 + step * (line - 0.5))
    bottom = int(y0 + step * (line + 1.5))
    im = page.crop((x0, max(y0, top), x1, min(y1, bottom)))
    if im.width > 1600:
        im = im.resize((1600, max(1, im.height * 1600 // im.width)))
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("arsiv", type=Path)
    ap.add_argument("page")
    ap.add_argument("--base", required=True)
    ap.add_argument("--other", required=True)
    ap.add_argument("--witness", type=Path)
    a = ap.parse_args()
    spec = json.loads((a.arsiv / "regions" / f"{a.page}.json").read_text())
    base = read_blocks(a.arsiv / "sources" / a.base / f"{a.page}.txt")
    other = read_blocks(a.arsiv / "sources" / a.other / f"{a.page}.txt")
    witness = Witness(a.witness) if a.witness else None
    page = Image.open(a.arsiv / spec["image"]).convert("L")
    for old in (a.arsiv / "disputes" / a.page).glob("*.png"):
        old.unlink()
    regions, counts, n = [], {}, 0
    for r in sorted(spec["regions"], key=lambda r: r["order"]):
        entry = {k: r[k] for k in ("id", "type", "order", "box")}
        if r["type"] == "separator":
            regions.append(entry | {"text": "", "disputes": []})
            continue
        b_lines, o_lines = base.get(r["id"], []), other.get(r["id"], [])
        text, other_text = region_text(b_lines), region_text(o_lines)
        n_lines = text.count("\n") + 1
        win = witness.window(text) if witness and r["type"] == "matn" else None
        disputes = []
        for s, e, cand in disagreements(text, other_text):
            n += 1
            k = kind(text[s:e], cand)
            line = text.count("\n", 0, s)
            d = {
                "id": f"d{n:03d}",
                "start": s,
                "end": e,
                "line": line,
                "kind": k,
                "candidates": {a.base: text[s:e].replace("\n", " "), a.other: cand.replace("\n", " ")},
                "crop": f"disputes/{a.page}/d{n:03d}.png",
            }
            # Disputes with the same candidates are one decision for the owner.
            d["group"] = " | ".join(sorted(set(d["candidates"].values())))
            if win and k in ("letters", "honorific"):
                said = Witness.wording(text, win[0], win[1], s, e)
                if said is not None:
                    d["candidates"]["witness"] = said
            crop(page, r["box"], n_lines, line, a.arsiv / d["crop"])
            disputes.append(d)
            counts[k] = counts.get(k, 0) + 1
        regions.append(entry | {"text": text, "disputes": disputes})
    ref = {
        "page": a.page,
        "image": spec["image"],
        "source": spec["source"],
        "sources": {"base": a.base, "other": a.other, "witness": str(a.witness.name) if a.witness else None},
        "regions": regions,
    }
    (a.arsiv / "reference").mkdir(exist_ok=True)
    (a.arsiv / "reference" / f"{a.page}.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
    groups = {d["group"] for reg in regions for d in reg["disputes"]}
    print(a.page, "disputes:", n, "decisions:", len(groups), dict(sorted(counts.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
