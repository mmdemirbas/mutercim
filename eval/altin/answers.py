"""The owner's answers to the gold set's decisions, kept in one JSON file.

    {"answers": {"<decision id>": {"answer": "candidate" | "typed" | "unsure",
                                   "text": "...", "group": "...", "at": "<UTC ISO time>"}}}

`candidate`: one of the decision's readings, given as its text. `typed`: the
owner wrote the correct form himself. `unsure`: he looked and could not tell;
the spot stays disputed. A decision missing from the file is unanswered.

Every change is a read-modify-write under a lock (a thread lock for the
server's own threads, an flock for any other process), written to a temporary
file in the same directory and renamed over the old one: a crash mid-write
leaves the previous file whole, and two quick taps cannot lose an update.
"""

from __future__ import annotations

import fcntl
import json
import os
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path

ANSWERS = ("candidate", "typed", "unsure")


class AnswerStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def load(self) -> dict[str, dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        return dict(data.get("answers", {}))

    def set(self, decision: str, answer: str | None, text: str = "", group: str = "") -> dict[str, dict]:
        """Record (or with answer=None, clear) one decision's answer; returns
        all answers after the change."""
        if answer is not None and answer not in ANSWERS:
            raise ValueError(f"unknown answer {answer!r}")
        with self._lock, self._file_lock():
            answers = self.load()
            if answer is None:
                answers.pop(decision, None)
            else:
                answers[decision] = {"answer": answer, "text": text if answer != "unsure" else "",
                                     "group": group, "at": datetime.now(UTC).isoformat(timespec="seconds")}
            self._write(answers)
            return answers

    def _file_lock(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return _Flock(self.path.with_name(self.path.name + ".lock"))

    def _write(self, answers: dict[str, dict]) -> None:
        body = json.dumps({"answers": dict(sorted(answers.items()))}, ensure_ascii=False, indent=1)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=self.path.name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(body)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


class _Flock:
    def __init__(self, path: Path) -> None:
        self.path = path

    def __enter__(self) -> None:
        self.f = open(self.path, "a")  # noqa: SIM115 - held for the with block
        fcntl.flock(self.f, fcntl.LOCK_EX)

    def __exit__(self, *_: object) -> None:
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()
