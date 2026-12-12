"""Copy a reader's .txt outputs with HTML markup removed.

    python3 eval/altin/readers/strip_html.py IN_DIR OUT_DIR

Qari-OCR v0.3 answers in HTML (<p>, <b>, <i>, <u>, <h3>, <br>, ...).
mutercim's ocr stage passes that text on unchanged, so the raw output is
scored as is; this makes the second row, which measures the reading alone:
<br> and block tags become line breaks, every other tag is dropped, and
HTML entities are decoded.
"""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

BREAK = re.compile(r"</?(?:br|p|div|h[1-6]|li|ul|ol|tr|table)\b[^>]*>", re.I)
TAG = re.compile(r"<[^>]+>")


def strip(text: str) -> str:
    out = []
    for line in text.splitlines():
        if line.startswith("### "):
            out.append(line)
            continue
        line = html.unescape(TAG.sub("", BREAK.sub("\n", line)))
        out.extend(part.strip() for part in line.split("\n") if part.strip())
    return "\n".join(out) + "\n"


def main() -> int:
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    dst.mkdir(parents=True, exist_ok=True)
    for p in sorted(src.glob("*.txt")):
        (dst / p.name).write_text(strip(p.read_text(encoding="utf-8")), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
