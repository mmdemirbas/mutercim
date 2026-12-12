# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy"]
# ///
"""Score a reader's output against the gold-set references.

    uv run eval/altin/score.py ARSIV READER_DIR [--pages P...] [--json OUT] [--ref DIR]

The references are ARSIV/final/ (apply.py: the owner's answers applied, what he
left open still disputed); --ref reference scores against merge.py's output.

READER_DIR holds one file per page: PAGE_ID.txt (### region blocks, ids as in
the reference; textfile.py) or PAGE_ID.json ({"regions": [{"id"?, "type"?,
"order", "box"?, "text"}]}). Pages without a file are listed as missing.

Metrics, per page and over all pages (sums, not averages of pages):

  CER            character error rate with harakat: Levenshtein edits between
                 the canonical reference and output texts (norm.py), divided by
                 the reference's character count. Region by region.
  CER-noharakat  the same after removing harakat (norm.HARAKAT) on both sides.
  honorifics     reference honorific glyphs (norm.HONORIFICS) that the
                 alignment pairs with the same glyph, out of all of them; and
                 how many honorific glyphs the output has where the reference
                 has none (false).
  order          reading order: over the pairs of matched text regions (not
                 header, page number or separator), the share whose order in
                 the output agrees with the reference. 1.0 = same order.

Disputed spots (reference "disputes") are left out: their characters do not
count, edits inside them do not count, and neither do insertions touching
them. A dispute of kind "harakat" is left out of CER only; CER-noharakat
counts it, since there the sources agree.

Both reference and output are put into the lafz convention after canonical
form (norm.lafz), so an output that writes الله, ﷲ or اللَّه is not charged for
the spelling of the lafz; the case vowel on its ه still counts.

Regions match by id, else by box overlap (IoU >= 0.5). A reference region with
no match counts as all deleted; an output region with no match as all inserted.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from norm import GAP, HONORIFICS, canonical_tagged, lafz_tagged, strip_harakat_tagged
from textfile import read_blocks

UNORDERED = {"header", "page-number", "separator"}


@dataclass
class Tally:
    errors: int = 0
    chars: int = 0
    hon_ok: int = 0
    hon_total: int = 0
    hon_false: int = 0

    def add(self, other: "Tally") -> None:
        self.errors += other.errors
        self.chars += other.chars
        self.hon_ok += other.hon_ok
        self.hon_total += other.hon_total
        self.hon_false += other.hon_false

    @property
    def cer(self) -> float | None:
        return self.errors / self.chars if self.chars else None


def masked_reference(text: str, disputes: list[dict], harakat: bool) -> list[tuple[str, bool]]:
    """The reference as (char, masked) after canonicalisation; disputed spans
    masked, an empty disputed span marked by a masked GAP character."""
    mask = [False] * len(text)
    gaps: dict[int, int] = {}
    for d in disputes:
        if not harakat and d.get("kind") == "harakat":
            continue
        if d["start"] == d["end"]:
            gaps[d["start"]] = gaps.get(d["start"], 0) + 1
        for i in range(d["start"], d["end"]):
            mask[i] = True
    items: list[tuple[str, object]] = []
    for i, c in enumerate(text):
        items.extend((GAP, True) for _ in range(gaps.get(i, 0)))
        items.append((c, mask[i]))
    items.extend((GAP, True) for _ in range(gaps.get(len(text), 0)))
    out = lafz_tagged(canonical_tagged(items))
    if not harakat:
        out = strip_harakat_tagged(out)
    res = [(c, bool(t)) for c, t in out]
    # A space next to a disputed span belongs to it: whether a word is there
    # at all is part of the dispute.
    return [
        (c, m or (c == " " and any(0 <= k < len(res) and res[k][1] for k in (i - 1, i + 1))))
        for i, (c, m) in enumerate(res)
    ]


def align(ref: list[tuple[str, bool]], hyp: str) -> tuple[int, list[tuple[int, int]], list[int]]:
    """Edit distance that charges nothing inside masked spans.

    Substituting or deleting a masked reference character costs 0, and so does
    inserting next to one; everything else costs 1. Returns the cost, the
    (ref, hyp) index pairs the alignment puts on the diagonal, and the hyp
    indices it inserts at a charged position. Rows are filled with numpy: the
    insertion cost is constant along a row, so a running minimum solves it.
    """
    n, m = len(ref), len(hyp)
    masked = np.array([mk for _, mk in ref], dtype=bool)
    rc = [c for c, _ in ref]
    hy = np.array([ord(c) for c in hyp], dtype=np.int64)
    j = np.arange(m + 1, dtype=np.int64)

    def ins_cost(i: int) -> int:  # inserting between ref[i-1] and ref[i]
        near = (i > 0 and masked[i - 1]) or (i < n and masked[i])
        return 0 if near else 1

    D = np.zeros((n + 1, m + 1), dtype=np.int64)
    D[0] = j * ins_cost(0)
    for i in range(1, n + 1):
        cost = 0 if masked[i - 1] else 1
        t = np.empty(m + 1, dtype=np.int64)
        t[0] = D[i - 1, 0] + cost
        sub = np.where(hy == ord(rc[i - 1]), 0, cost)
        t[1:] = np.minimum(D[i - 1, 1:] + cost, D[i - 1, :-1] + sub)
        c = ins_cost(i)
        D[i] = np.minimum.accumulate(t - c * j) + c * j
    pairs: list[tuple[int, int]] = []
    inserted: list[int] = []
    i, k = n, m
    while i > 0 or k > 0:
        cost = 0 if i > 0 and masked[i - 1] else 1
        if i > 0 and k > 0:
            sub = 0 if rc[i - 1] == hyp[k - 1] else cost
            if D[i, k] == D[i - 1, k - 1] + sub:
                pairs.append((i - 1, k - 1))
                i, k = i - 1, k - 1
                continue
        if i > 0 and D[i, k] == D[i - 1, k] + cost:
            i -= 1
            continue
        if ins_cost(i):
            inserted.append(k - 1)
        k -= 1
    return int(D[n, m]), pairs, inserted


def score_text(ref: list[tuple[str, bool]], hyp: str) -> Tally:
    """Edits between a masked reference and an output text (both already in
    the form being compared)."""
    cost, pairs, inserted = align(ref, hyp)
    t = Tally(errors=cost, chars=sum(1 for c, m in ref if not m and c != GAP))
    same = {ri for ri, hi in pairs if ref[ri][0] == hyp[hi]}
    for ri, hi in pairs:
        if not ref[ri][1] and hyp[hi] in HONORIFICS and ref[ri][0] not in HONORIFICS:
            t.hon_false += 1
    t.hon_false += sum(hyp[k] in HONORIFICS for k in inserted)
    for i, (c, m) in enumerate(ref):
        if c in HONORIFICS and not m:
            t.hon_total += 1
            t.hon_ok += i in same
    return t


def hyp_form(text: str, harakat: bool) -> str:
    items = lafz_tagged(canonical_tagged((c, None) for c in text))
    if not harakat:
        items = strip_harakat_tagged(items)
    return "".join(c for c, _ in items)


def iou(a: list[float], b: list[float]) -> float:
    w = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = w * h
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def match_regions(ref: list[dict], hyp: list[dict]) -> dict[str, int]:
    """Reference region id -> index into hyp: same id first, then best box
    overlap of at least 0.5 among the regions still free."""
    out: dict[str, int] = {}
    used: set[int] = set()
    by_id: dict[str, int] = {h["id"]: i for i, h in enumerate(hyp) if h.get("id")}
    for r in ref:
        if r["id"] in by_id:
            out[r["id"]] = by_id[r["id"]]
            used.add(by_id[r["id"]])
    for r in ref:
        if r["id"] in out:
            continue
        best, best_iou = None, 0.5
        for i, h in enumerate(hyp):
            if i in used or not h.get("box"):
                continue
            v = iou(r["box"], h["box"])
            if v >= best_iou:
                best, best_iou = i, v
        if best is not None:
            out[r["id"]] = best
            used.add(best)
    return out


def order_score(ref: list[dict], hyp: list[dict], matched: dict[str, int]) -> tuple[int, int]:
    """(agreeing pairs, pairs) over matched text regions."""
    seq = [(r["order"], hyp[matched[r["id"]]]["order"]) for r in ref if r["id"] in matched and r["type"] not in UNORDERED]
    agree = total = 0
    for i in range(len(seq)):
        for j in range(i + 1, len(seq)):
            total += 1
            agree += (seq[i][0] < seq[j][0]) == (seq[i][1] < seq[j][1])
    return agree, total


def load_output(path: Path) -> list[dict]:
    if path.suffix == ".json":
        regions = json.loads(path.read_text(encoding="utf-8"))["regions"]
        for k, r in enumerate(regions):
            r.setdefault("order", k + 1)
            if isinstance(r.get("text"), list):
                r["text"] = "\n".join(r["text"])
        return regions
    return [{"id": rid, "order": k + 1, "text": "\n".join(lines)} for k, (rid, lines) in enumerate(read_blocks(path).items())]


@dataclass
class PageScore:
    page: str
    with_h: Tally = field(default_factory=Tally)
    without_h: Tally = field(default_factory=Tally)
    order: tuple[int, int] = (0, 0)
    unmatched_ref: list[str] = field(default_factory=list)
    unmatched_out: int = 0
    built: bool = False  # the reader is one of the sources this page's reference was merged from


def builders(reference: dict) -> set[str]:
    """The sources a reference's text was merged from (not the witness, which
    only adds candidates to disputes)."""
    src = reference.get("sources") or {}
    return {src[k] for k in ("base", "other") if src.get(k)}


def score_page(reference: dict, output: list[dict]) -> PageScore:
    ref = [r for r in reference["regions"] if r["type"] != "separator"]
    out = [h for h in output if h.get("type") != "separator"]
    matched = match_regions(ref, out)
    ps = PageScore(reference["page"])
    for r in ref:
        hyp = out[matched[r["id"]]]["text"] if r["id"] in matched else ""
        if r["id"] not in matched:
            ps.unmatched_ref.append(r["id"])
        for harakat, tally in ((True, ps.with_h), (False, ps.without_h)):
            tally.add(score_text(masked_reference(r["text"], r["disputes"], harakat), hyp_form(hyp, harakat)))
    for i, h in enumerate(out):
        if i not in matched.values():
            ps.unmatched_out += 1
            for harakat, tally in ((True, ps.with_h), (False, ps.without_h)):
                extra = hyp_form(h.get("text", ""), harakat)
                tally.errors += len(extra)
                tally.hon_false += sum(c in HONORIFICS for c in extra)
    ps.order = order_score(ref, out, matched)
    return ps


def _pct(v: float | None) -> str:
    return "  n/a" if v is None else f"{100 * v:5.2f}%"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("arsiv", type=Path)
    ap.add_argument("reader", type=Path)
    ap.add_argument("--pages", nargs="*")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--reader-name", help="the reader's source name (glyph, claude, gemini, ...); default: the "
                    "reader directory's name. A page whose reference this reader helped build is flagged.")
    ap.add_argument("--ref", default="final",
                    help="reference directory under ARSIV: final (after apply.py, default) or reference (merge.py's)")
    a = ap.parse_args()
    if not (a.arsiv / a.ref).is_dir():
        raise SystemExit(f"no {a.arsiv / a.ref}: run eval/altin/apply.py {a.arsiv} first")
    refs = sorted((a.arsiv / a.ref).glob("*.json"))
    pages = a.pages or [p.stem for p in refs]
    reader = a.reader_name or a.reader.resolve().name
    rows, total_w, total_n, order, missing = [], Tally(), Tally(), [0, 0], []
    for pid in pages:
        found = [p for p in (a.reader / f"{pid}.txt", a.reader / f"{pid}.json") if p.exists()]
        if not found:
            missing.append(pid)
            continue
        reference = json.loads((a.arsiv / a.ref / f"{pid}.json").read_text())
        ps = score_page(reference, load_output(found[0]))
        ps.built = reader in builders(reference)
        rows.append(ps)
        total_w.add(ps.with_h)
        total_n.add(ps.without_h)
        order[0] += ps.order[0]
        order[1] += ps.order[1]
    print(f"{'page':<12} {'chars':>6} {'CER':>7} {'CER-nh':>7} {'honorific':>10} {'false':>5} {'order':>7}  unmatched / flag")
    for ps in rows:
        o = ps.order[0] / ps.order[1] if ps.order[1] else None
        hon = f"{ps.with_h.hon_ok}/{ps.with_h.hon_total}"
        um = ",".join(ps.unmatched_ref) + (f" +{ps.unmatched_out} extra" if ps.unmatched_out else "")
        um += "  BUILT-BY-READER" if ps.built else ""
        print(f"{ps.page:<12} {ps.with_h.chars:>6} {_pct(ps.with_h.cer):>7} {_pct(ps.without_h.cer):>7} {hon:>10} "
              f"{ps.with_h.hon_false:>5} {_pct(o):>7}  {um}")
    o = order[0] / order[1] if order[1] else None
    print(f"{'all':<12} {total_w.chars:>6} {_pct(total_w.cer):>7} {_pct(total_n.cer):>7} "
          f"{total_w.hon_ok}/{total_w.hon_total:<5} {total_w.hon_false:>5} {_pct(o):>7}")
    if missing:
        print("missing:", " ".join(missing))
    built = [ps.page for ps in rows if ps.built]
    if built:
        print(f"BUILT-BY-READER: {reader} is a source of the reference on {len(built)} of {len(rows)} pages "
              f"({' '.join(built)}). Where it agreed with the other source its text was accepted unchecked, "
              f"so its score there is an upper bound, not a clean measurement.")
    if a.json:
        a.json.write_text(json.dumps({
            "pages": [{"page": p.page, "chars": p.with_h.chars, "cer": p.with_h.cer, "cer_noharakat": p.without_h.cer,
                       "honorific_ok": p.with_h.hon_ok, "honorific_total": p.with_h.hon_total,
                       "honorific_false": p.with_h.hon_false, "order_agree": p.order[0], "order_pairs": p.order[1],
                       "built_by_reader": p.built,
                       "unmatched_reference": p.unmatched_ref, "unmatched_output": p.unmatched_out} for p in rows],
            "all": {"chars": total_w.chars, "cer": total_w.cer, "cer_noharakat": total_n.cer,
                    "honorific_ok": total_w.hon_ok, "honorific_total": total_w.hon_total,
                    "honorific_false": total_w.hon_false, "order_agree": order[0], "order_pairs": order[1]},
            "reader": reader, "missing": missing}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
