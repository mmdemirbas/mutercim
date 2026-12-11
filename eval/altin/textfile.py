"""The plain-text form every source and reader output uses.

    ### r01
    first printed line of region r01
    second printed line
    ### r02
    ...

One block per region id, lines as printed. Blank lines are ignored.
"""

from __future__ import annotations

from pathlib import Path


def parse_blocks(text: str) -> dict[str, list[str]]:
    """Region id -> its lines, in file order."""
    blocks: dict[str, list[str]] = {}
    current: list[str] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("### "):
            current = blocks.setdefault(line[4:].strip(), [])
        elif line and current is not None:
            current.append(line)
    return blocks


def read_blocks(path: Path) -> dict[str, list[str]]:
    return parse_blocks(path.read_text(encoding="utf-8"))
