# /// script
# requires-python = ">=3.11"
# ///
"""Apply the owner's answers to the merged references: the final reference.

    uv run eval/altin/apply.py ARSIV [--answers FILE]

Reads reference/PAGE.json (merge.py's output, every dispute open) and
answers.json (answers.py; written by the review page, review.py), and writes
final/PAGE.json for every page: the form score.py reads.

A decision answered with a candidate or a typed form is settled: each of its
disputes is replaced by that text and leaves the dispute list (it is recorded
under the region's "resolved"). A decision answered "unsure", unanswered, or
answered with a candidate that is no longer among its readings (merge.py was
re-run with different sources) stays disputed and out of scoring.

Every region text in final/ follows the lafz convention (norm.lafz: اللّٰه with
shadda and dagger alif), applied after canonical form; open disputes' offsets
are moved to match. reference/ and answers.json keep the plain canonical form
the decision ids are built from.

The merged references are never changed, so running this again, with more
answers or fewer, always starts from the same input.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from answers import AnswerStore
from decisions import decision_id
from norm import GAP, canonical, canonical_tagged, lafz_tagged


def settle(answer: dict | None, dispute: dict) -> str | None:
    """The text a dispute becomes, or None while it stays disputed."""
    if not answer or answer.get("group") not in (None, "", dispute["group"]):
        return None
    if answer["answer"] == "typed":
        return canonical(answer["text"])
    if answer["answer"] == "candidate" and answer["text"] in dispute["candidates"].values():
        return answer["text"]
    return None


def apply_region(text: str, disputes: list[dict], resolve) -> tuple[str, list[dict], list[dict]]:
    """The region's text with settled disputes replaced, its open disputes with
    offsets moved to match, and the settled ones. `resolve(dispute)` gives the
    settled text or None. The result is in canonical form line by line, with
    the lafz convention (norm.py) applied."""
    items: list[tuple[str, object]] = []
    kept, resolved = [], []
    pos = 0
    for d in sorted(disputes, key=lambda d: (d["start"], d["end"])):
        if d["start"] < pos:
            raise ValueError(f"overlapping disputes at {d['id']}")
        items += [(c, None) for c in text[pos : d["start"]]]
        span = text[d["start"] : d["end"]]
        new = resolve(d)
        if new is None:
            kept.append(d)
            items += [(c, d["id"]) for c in span] if span else [(GAP, d["id"])]
        elif new == span.replace("\n", " "):
            resolved.append(d | {"text": new})
            items += [(c, None) for c in span]  # the base reading, line breaks kept
        else:
            resolved.append(d | {"text": new})
            # Spaces around a new word; canonical form drops the needless ones.
            items += [(c, None) for c in (f" {new} " if not span and new else new)]
        pos = d["end"]
    items += [(c, None) for c in text[pos:]]

    lines: list[list[tuple[str, object]]] = [[]]
    for c, t in items:
        if c == "\n":
            lines.append([])
        else:
            lines[-1].append((c, t))
    out: list[tuple[str, object]] = []
    for line in lines:
        canon = lafz_tagged(canonical_tagged(line))
        if any(c != GAP for c, _ in canon):
            if out:
                out.append(("\n", None))
            out += canon

    new_text, where = "", {}
    for c, t in out:
        if t is not None:
            lo = where[t][0] if t in where else len(new_text)
            where[t] = (lo, len(new_text) + (c != GAP))
        if c != GAP:
            new_text += c
    moved = []
    for d in kept:
        if d["id"] not in where:
            raise ValueError(f"open dispute {d['id']} vanished from the text")
        s, e = where[d["id"]]
        moved.append(d | {"start": s, "end": e, "line": new_text.count("\n", 0, s)})
    return new_text, moved, resolved


def apply_page(ref: dict, answers: dict[str, dict]) -> tuple[dict, dict]:
    page = ref["page"]
    stats = {"disputes": 0, "settled": 0, "open": 0}
    regions = []
    for reg in ref["regions"]:
        def resolve(d: dict) -> str | None:
            return settle(answers.get(decision_id(page, d["group"])), d)

        text, kept, resolved = apply_region(reg["text"], reg["disputes"], resolve)
        stats["disputes"] += len(reg["disputes"])
        stats["settled"] += len(resolved)
        stats["open"] += len(kept)
        regions.append(reg | {"text": text, "disputes": kept,
                              "resolved": [{k: d[k] for k in ("id", "kind", "group", "text")} for d in resolved]})
    return ref | {"regions": regions, "final": stats}, stats


def apply_all(arsiv: Path, answers_path: Path) -> dict:
    answers = AnswerStore(answers_path).load()
    out_dir = arsiv / "final"
    out_dir.mkdir(exist_ok=True)
    pages, decisions = {}, {}
    for path in sorted((arsiv / "reference").glob("*.json")):
        ref = json.loads(path.read_text(encoding="utf-8"))
        final, stats = apply_page(ref, answers)
        (out_dir / path.name).write_text(json.dumps(final, ensure_ascii=False, indent=1), encoding="utf-8")
        pages[ref["page"]] = stats
        for reg in ref["regions"]:
            for d in reg["disputes"]:
                did = decision_id(ref["page"], d["group"])
                settled = settle(answers.get(did), d) is not None
                decisions[did] = decisions.get(did, True) and settled
    a = {did: answers.get(did, {}).get("answer") for did in decisions}
    return {
        "pages": pages,
        "decisions": len(decisions),
        "settled": sum(decisions.values()),
        "unsure": sum(1 for v in a.values() if v == "unsure"),
        "unanswered": sum(1 for v in a.values() if v is None),
        "stale": sum(1 for did, ok in decisions.items() if not ok and a[did] in ("candidate", "typed")),
        "disputes": sum(p["disputes"] for p in pages.values()),
        "disputes_settled": sum(p["settled"] for p in pages.values()),
    }


def summary_lines(r: dict) -> list[str]:
    lines = [f"{page:<12} {s['settled']:>3} settled, {s['open']:>3} open of {s['disputes']}"
             for page, s in r["pages"].items()]
    lines.append(f"settled {r['settled']} of {r['decisions']} decisions "
                 f"({r['disputes_settled']} of {r['disputes']} disputes); "
                 f"unsure {r['unsure']}, unanswered {r['unanswered']}, stale {r['stale']}")
    return lines


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("arsiv", type=Path)
    ap.add_argument("--answers", type=Path, help="default: ARSIV/answers.json")
    a = ap.parse_args()
    r = apply_all(a.arsiv, a.answers or a.arsiv / "answers.json")
    print("\n".join(summary_lines(r)))
    print("wrote", a.arsiv / "final")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
