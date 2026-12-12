"""What every local reader runner shares: which crops to read, where to write.

A runner reads ARSIV/crops/<page>/<region>.png for every region of
ARSIV/regions/<page>.json except separators (the unit the gold uses, and the
one the Antigravity brief gave Gemini), and writes OUT/<page>.txt in the
`### region` form (textfile.py) plus OUT/<page>.meta.json with the timings and
settings. A page whose .txt exists is skipped unless --force, so a run that
stops halfway can be started again.
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from collections.abc import Callable
from pathlib import Path

from PIL import Image

#: A reader: crop image -> (text, extra facts for the meta file).
Reader = Callable[[Image.Image], tuple[str, dict]]


def parse_args(doc: str) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=doc, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("arsiv", type=Path, help="the gold-set folder (arsiv/altin-set)")
    ap.add_argument("out", type=Path, help="output folder, e.g. ARSIV/readers/<reader>")
    ap.add_argument("--pages", nargs="*", help="page ids; default: every page under ARSIV/regions")
    ap.add_argument("--force", action="store_true", help="read pages whose output already exists")
    return ap.parse_args()


def pages_to_read(a: argparse.Namespace) -> list[str]:
    pages = a.pages or sorted(p.stem for p in (a.arsiv / "regions").glob("*.json"))
    return [p for p in pages if a.force or not (a.out / f"{p}.txt").exists()]


def read_pages(a: argparse.Namespace, reader: Reader, settings: dict) -> None:
    """Read every pending page with `reader`; settings go into each meta file."""
    a.out.mkdir(parents=True, exist_ok=True)
    for page in pages_to_read(a):
        spec = json.loads((a.arsiv / "regions" / f"{page}.json").read_text(encoding="utf-8"))
        blocks, meta = [], []
        t_page = time.monotonic()
        for r in spec["regions"]:
            if r["type"] == "separator":
                continue
            with Image.open(a.arsiv / "crops" / page / f"{r['id']}.png") as im:
                img = im.convert("RGB")
            t0 = time.monotonic()
            text, extra = reader(img)
            secs = time.monotonic() - t0
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            blocks.append(f"### {r['id']}\n" + "\n".join(lines))
            meta.append({"id": r["id"], "type": r["type"], "size": list(img.size),
                         "seconds": round(secs, 2), "chars": sum(map(len, lines)), **extra})
            print(f"{page} {r['id']:<4} {r['type']:<12} {secs:7.1f}s {meta[-1]['chars']:5d} chars", flush=True)
        (a.out / f"{page}.txt").write_text("\n".join(blocks) + "\n", encoding="utf-8")
        (a.out / f"{page}.meta.json").write_text(json.dumps({
            "page": page, "seconds": round(time.monotonic() - t_page, 2), "settings": settings,
            "machine": f"{platform.machine()} {platform.mac_ver()[0]}", "regions": meta,
        }, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{page}: {time.monotonic() - t_page:.1f}s", flush=True)
