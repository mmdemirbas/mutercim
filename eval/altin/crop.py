# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy"]
# ///
"""Cut a gold-set page into region crops, text lines and viewing bands.

    uv run eval/altin/crop.py ARSIV PAGE_ID [--band-lines N]

ARSIV is the data folder (arsiv/altin-set). Reads regions/PAGE_ID.json and
the page image; writes
  crops/PAGE_ID/<region>.png           the region at full resolution
  crops/PAGE_ID/<region>-b<k>.png      bands of N lines, for reading by eye
  lines/PAGE_ID.json                   line boxes per region (page pixels)
Line boxes come from the region's horizontal ink profile; separators get none.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

#: A row belongs to a gap when its ink is below this share of the region's
#: busiest row. Harakat leave thin rows of ink between lines, hence not zero.
GAP_SHARE = 0.04
#: Lines shorter than this many pixels are merged into a neighbour (a stray
#: row of dots under a line is not a line).
MIN_LINE = 18


def line_boxes(ink: np.ndarray, box: list[int]) -> list[list[int]]:
    """Text lines of one region from its ink profile, as page-pixel boxes."""
    x0, y0, x1, _ = box
    rows = ink.sum(axis=1)
    if rows.max() == 0:
        return []
    busy = rows > rows.max() * GAP_SHARE
    runs: list[list[int]] = []
    for y, b in enumerate(busy):
        if b and runs and runs[-1][1] == y:
            runs[-1][1] = y + 1
        elif b:
            runs.append([y, y + 1])
    merged: list[list[int]] = []
    for r in runs:
        if merged and (r[1] - r[0] < MIN_LINE or merged[-1][1] - merged[-1][0] < MIN_LINE):
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    return [[x0, y0 + a, x1, y0 + b] for a, b in merged]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("arsiv", type=Path)
    ap.add_argument("page")
    ap.add_argument("--band-lines", type=int, default=6)
    a = ap.parse_args()
    spec = json.loads((a.arsiv / "regions" / f"{a.page}.json").read_text())
    page = Image.open(a.arsiv / spec["image"]).convert("L")
    out = a.arsiv / "crops" / a.page
    out.mkdir(parents=True, exist_ok=True)
    lines: dict[str, list[list[int]]] = {}
    for r in spec["regions"]:
        crop = page.crop(tuple(r["box"]))
        crop.save(out / f"{r['id']}.png")
        if r["type"] == "separator":
            continue
        ink = (np.asarray(crop) < 128).astype(np.int32)
        boxes = line_boxes(ink, r["box"])
        lines[r["id"]] = boxes
        for k in range(0, len(boxes), a.band_lines):
            group = boxes[k : k + a.band_lines]
            band = page.crop((r["box"][0], group[0][1] - 4, r["box"][2], group[-1][3] + 4))
            band.save(out / f"{r['id']}-b{k // a.band_lines + 1}.png")
    (a.arsiv / "lines").mkdir(exist_ok=True)
    (a.arsiv / "lines" / f"{a.page}.json").write_text(json.dumps(lines, indent=1))
    print(a.page, {k: len(v) for k, v in lines.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
