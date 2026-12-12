"""The race table: one row per reader and book, from score_race.sh's json files.

    python3 eval/altin/readers/race_table.py [ARSIV]

Prints Markdown. "built" counts the pages whose reference this reader helped
build (score.py's BUILT-BY-READER): on those its score is an upper bound.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

S = Path(sys.argv[1] if len(sys.argv) > 1 else "arsiv/altin-set") / "scores" / "race-2026-12-12"
ORDER = ["paddleocr-vl-1.8", "qari-v0.3", "qari-v0.3-notags", "gemini", "glyph", "claude"]


def pct(v: float | None) -> str:
    return "n/a" if v is None else f"{100 * v:.2f}%"


def main() -> int:
    names = sorted({p.stem.rsplit("-", 1)[0] for p in S.glob("*-all.json")},
                   key=lambda n: (ORDER.index(n) if n in ORDER else 99, n))
    print("| Reader | Book | Pages scored | Chars | CER | CER-noharakat | Honorifics | False honorifics | Order | Built by reader |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|---|")
    for name in names:
        books = [b for b in ("anfas", "riyaz") if (S / f"{name}-{b}.json").exists()
                 and json.loads((S / f"{name}-{b}.json").read_text())["pages"]]
        for book in books + (["all"] if len(books) == 2 else []):
            d = json.loads((S / f"{name}-{book}.json").read_text())
            pages = d["pages"]
            a = d["all"]
            built = sum(pg["built_by_reader"] for pg in pages)
            order = a["order_agree"] / a["order_pairs"] if a["order_pairs"] else None
            print(f"| {name} | {book} | {len(pages)} | {a['chars']:,} | {pct(a['cer'])} | {pct(a['cer_noharakat'])} "
                  f"| {a['honorific_ok']}/{a['honorific_total']} | {a['honorific_false']} | {pct(order)} "
                  f"| {f'{built} of {len(pages)} (upper bound)' if built else 'no'} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
