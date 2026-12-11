# /// script
# requires-python = ">=3.11"
# dependencies = ["pymupdf"]
# ///
"""Source 1 for born-digital pages: the PDF's own glyphs, per gold-set region.

    uv run eval/altin/glyph_source.py ARSIV PRINT_TEXT_DIR PAGE_ID...

PRINT_TEXT_DIR is the folder holding `print_text.py` from 11111-hadis
(hadis-book/scripts). That module is imported read-only: its glyph-id table
(GLYPHS, for the regular Traditional Arabic face) and its line speller are
used as they are; nothing in that repository is written (no bytecode either).

print_text.py reads only the two-column saying lists. This adapter runs the
same speller over every region of regions/PAGE_ID.json, and fills what the
table does not cover:
  * Traditional Arabic (regular)  -> print_text.GLYPHS, by glyph id
  * AGA Arabesque (honorifics)    -> HONORIFICS below, by glyph id, checked
                                     against the rendered outlines
  * Al-QuranAlKareem runs         -> print_text.QURAN_RUNS when the run is
                                     listed, else "[?]" (its text layer is noise)
  * every other face (Bold, Koufi, Times, Arial)
                                  -> the PDF text layer's code points for those
                                     glyphs ("text-layer fallback")
Writes sources/glyph/PAGE_ID.txt (### region blocks, one line per printed
line) and sources/glyph/PAGE_ID.meta.json (glyph counts per route per region).
"""

from __future__ import annotations

import json
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import pymupdf

#: AGA Arabesque glyph id -> code point. Read off the outlines rendered at
#: 900 dpi (2026-12-12). 11/12 are the ornate brackets; as in print_text's
#: table for the body face, the glyph drawn on the right of a quote (12) opens it.
HONORIFICS = {
    72: "ﷺ",  # ﷺ  salla Allahu alayhi wa sallam
    87: "﵁",  # ﵁  radiya Allahu anhu
    88: "﵇",  # ﵇  alayhi as-salam
    92: "﵃",  # ﵃  radiya Allahu anhum
    11: "﴾",  # ﴾  closes a quote
    12: "﴿",  # ﴿  opens a quote
}
BODY = "Traditional Arabic"
QURAN = "Al-QuranAlKareem"
#: Stands for a run of the Quran face that QURAN_RUNS does not list. That
#: face's text layer holds unrelated letters (checked on Anfas1 pp. 11 and
#: 305), so its runs are marked unread rather than spelled from it.
UNREAD = "[?]"
SCALE = 300 / 72
#: A gap wider than this share of the font size is a word space (print_text.WORD_GAP).
WORD_GAP = 0.1  # PDF points -> page-image pixels (pages are rendered at 300 dpi)


class Pseudo:
    """Glyph ids handed to print_text for glyphs its table does not know.
    They are negative, below print_text's own run ids, and registered in its
    module-level sets for this process only."""

    def __init__(self, pt) -> None:
        self.pt = pt
        self.ids: dict[str, int] = {}

    def gid(self, text: str) -> int:
        if text not in self.ids:
            g = -(10_000 + len(self.ids))
            self.ids[text] = g
            self.pt.GLYPHS[g] = text
            c = text[0]
            if c.isdigit():
                self.pt.DIGIT_IDS.add(g)
            elif "ً" <= c <= "ْ" or c == "ٰ":
                self.pt.MARK_IDS.add(g)
            elif "ؠ" < c < "ً":
                self.pt.LETTERS.add(g)
        return self.ids[text]


def page_glyphs(pt, page: pymupdf.Page, pseudo: Pseudo) -> list[dict]:
    """Every drawn glyph as {seq, g: (gid, x0, x1, baseline, size), route}."""
    out: list[dict] = []
    for span in page.get_texttrace():
        face = span["font"].split("+")[-1]
        size, seq = span["size"], span["seqno"]
        chars = span["chars"]
        if face == QURAN or face.startswith(QURAN + ","):
            drawn = [c for c in chars if c[1] >= 0 and c[1] != pt.SPACE]
            run = pt.QURAN_RUNS.get(tuple(c[1] for c in drawn))
            if run is not None and drawn:
                g = pseudo.gid(run)
                base = sorted(c[2][1] for c in drawn)[len(drawn) // 2]
                x0, x1 = min(c[3][0] for c in drawn), max(c[3][2] for c in drawn)
                out.append({"seq": seq, "g": (g, x0, x1, base, size), "route": "quran-run"})
                continue
            if drawn:  # an unlisted run: this face's text layer is not text at all
                g = pseudo.gid(UNREAD)
                base = sorted(c[2][1] for c in drawn)[len(drawn) // 2]
                x0, x1 = min(c[3][0] for c in drawn), max(c[3][2] for c in drawn)
                out.append({"seq": seq, "g": (g, x0, x1, base, size), "route": "unread"})
            continue
        if face not in (BODY, "AGA Arabesque") and not (face == BODY + ",Bold"):
            out.extend(text_layer_words(chars, seq, size, pseudo))
            continue
        bold_rest: list = []
        for uni, gid, org, bbox in chars:
            if face == BODY + ",Bold" and gid not in pt.NUMBERING:
                bold_rest.append((uni, gid, org, bbox))
                continue
            if gid < 0 or gid == pt.SPACE:
                continue
            if face == BODY or (face == BODY + ",Bold" and gid in pt.NUMBERING):
                if bold_rest:
                    out.extend(text_layer_words(bold_rest, seq, size, pseudo))
                    bold_rest = []
                out.append({"seq": seq, "g": (gid, bbox[0], bbox[2], org[1], size), "route": "glyph-table"})
            elif gid in HONORIFICS:
                g = pseudo.gid(HONORIFICS[gid])
                out.append({"seq": seq, "g": (g, bbox[0], bbox[2], org[1], size), "route": "honorific-table"})
        if bold_rest:
            out.extend(text_layer_words(bold_rest, seq, size, pseudo))
    return out


def _logical(visual: list[str]) -> str:
    """A word's glyphs from left-to-right drawing order to reading order: digit
    runs keep their order, other glyphs are reversed. A glyph's own code points
    (a ligature's letters) stay in the order the text layer gives them."""
    runs: list[list[str]] = []
    for g in visual:
        if runs and runs[-1][-1].isdigit() == g.isdigit():
            runs[-1].append(g)
        else:
            runs.append([g])
    return "".join("".join(r if r[0].isdigit() else r[::-1]) for r in reversed(runs))


def text_layer_words(chars: list, seq: int, size: float, pseudo: Pseudo) -> list[dict]:
    """A span the glyph table does not cover, from the text layer, each word one
    glyph in reading order. Words split where neighbouring glyphs leave a gap,
    as print_text does; the layer's own space characters sit inside words too
    and are ignored. The layer's code points are known to be wrong for some
    letters; that is why the body face is read by glyph id instead."""
    words: list[list[tuple]] = [[]]
    right = None
    for uni, gid, org, bbox in chars:
        text = chr(uni) if uni > 0 else ""
        if gid < 0:  # an extra code point of the glyph before it
            if words[-1]:
                prev = words[-1][-1]
                words[-1][-1] = (prev[0] + text, prev[1], prev[2])
            continue
        if not text.strip():
            continue
        if right is not None and bbox[0] - right > size * WORD_GAP:
            words.append([])
        right = bbox[2]
        words[-1].append((text, bbox, org[1]))
    out = []
    for w in words:
        if not w:
            continue
        visual = [
            "".join(unicodedata.normalize("NFKC", c) if "\ufb50" <= c <= "\ufeff" else c for c in t) for t, _, _ in w
        ]
        text = _logical(visual)
        if not text:
            continue
        g = pseudo.gid(text)
        base = sorted(y for _, _, y in w)[len(w) // 2]
        out.append({"seq": seq, "g": (g, min(b[0] for _, b, _ in w), max(b[2] for _, b, _ in w), base, size),
                    "route": "text-layer"})
    return out


def region_lines(pt, glyphs: list[dict]) -> list[str]:
    """The region's glyphs as printed lines, top to bottom, spelled by print_text."""
    if not glyphs or not any(e["g"][0] not in pt.MARK_IDS for e in glyphs):
        return []
    blocks: list[list[dict]] = []
    for e in glyphs:
        if blocks and blocks[-1][0]["seq"] == e["seq"]:
            blocks[-1].append(e)
        else:
            blocks.append([e])
    # Baselines from letters and digits only: marks sit above or below the line.
    def anchor(e: dict) -> bool:
        return e["g"][0] not in pt.MARK_IDS

    ys = sorted(e["g"][3] for e in glyphs if anchor(e))
    clusters: list[list[float]] = []
    for y in ys:
        if clusters and y - clusters[-1][-1] <= 4:
            clusters[-1].append(y)
        else:
            clusters.append([y])
    bases = [sum(c) / len(c) for c in clusters if len(c) > 2] or [sum(c) / len(c) for c in clusters]
    lines: dict[int, list[list[dict]]] = {}
    for b in blocks:
        anchors = [e for e in b if anchor(e)] or b
        y = sorted(e["g"][3] for e in anchors)[len(anchors) // 2]
        line = min(range(len(bases)), key=lambda i: abs(bases[i] - y))
        lines.setdefault(line, []).append(b)
    text: list[str] = []
    for line in sorted(lines):
        ordered: list[tuple] = []
        for block in lines[line]:
            ordered.extend(pt._reading_order([e["g"] for e in block]))
        text.append(pt._spell(ordered).strip())
    return [t for t in text if t]


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    arsiv, pt_dir, pages = Path(argv[0]), Path(argv[1]), argv[2:]
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(pt_dir))
    import print_text as pt  # noqa: PLC0415  (path known only at run time)

    pseudo = Pseudo(pt)
    out_dir = arsiv / "sources" / "glyph"
    out_dir.mkdir(parents=True, exist_ok=True)
    for pid in pages:
        spec = json.loads((arsiv / "regions" / f"{pid}.json").read_text())
        src = spec["source"]
        pdf = Path(__file__).resolve().parents[2] / src["file"]
        with pymupdf.open(pdf) as doc:
            glyphs = page_glyphs(pt, doc[src["page"] - 1], pseudo)
        blocks, meta = [], {}
        for r in sorted(spec["regions"], key=lambda r: r["order"]):
            if r["type"] == "separator":
                continue
            x0, y0, x1, y1 = (v / SCALE for v in r["box"])
            inside = [e for e in glyphs if x0 <= (e["g"][1] + e["g"][2]) / 2 <= x1 and y0 <= e["g"][3] <= y1]
            blocks.append(f"### {r['id']}\n" + "\n".join(region_lines(pt, inside)))
            meta[r["id"]] = dict(Counter(e["route"] for e in inside))
        (out_dir / f"{pid}.txt").write_text("\n".join(blocks) + "\n", encoding="utf-8")
        (out_dir / f"{pid}.meta.json").write_text(json.dumps(meta, indent=1))
        print(pid, {k: v for k, v in meta.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
