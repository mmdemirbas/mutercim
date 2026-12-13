# /// script
# requires-python = ">=3.11"
# ///
"""The translation comparison page: the owner reads three models' Turkish
side by side under the Arabic and marks the best, from his phone.

    uv run eval/ceviri/review.py ARSIV [--port 5471]

Serves review.html and a small JSON API on 127.0.0.1 only; the ajans board
starts it (`./ctl ceviri`, ajans.toml) and reaches it over the tailnet.

    GET  /               the page
    GET  /api/data       the regions (Arabic and the translations under their
                         letters, no model names) and the choices so far
    POST /api/choice     {"key": "<page>/<region>", "choice": letter|"hepsi-kotu"|"fark-yok"|null, "note"}
    GET  /api/reveal     which model is behind each letter, and its speed
    GET  /font/NAME.ttf  an installed Arabic font

Blind and stable: ARSIV/ceviri/blind.json fixes, once, which model sits
under which letter, in an order drawn at random; the letter stays the same on
every page. Choices go to ARSIV/ceviri/choices.json through ChoiceStore.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import secrets
import tempfile
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
PAGE = HERE / "review.html"
FONT_DIRS = [Path.home() / "Library/Fonts", Path("/Library/Fonts"), Path("/System/Library/Fonts/Supplemental")]
FONTS = {"scheherazade": "ScheherazadeNew-Regular.ttf", "amiri": "Amiri-Regular.ttf"}
SKIP_TYPES = ("page-number", "separator")
VERDICTS = ("hepsi-kotu", "fark-yok")
MAX_BODY = 16 * 1024
MAX_NOTE = 1000
LETTERS = "ABCDEFGH"


def find_font(name: str) -> Path | None:
    file = FONTS.get(name)
    if file is None:
        return None
    return next((d / file for d in FONT_DIRS if (d / file).is_file()), None)


# --- Storage -----------------------------------------------------------------


class _Flock:
    def __init__(self, path: Path) -> None:
        self.path = path

    def __enter__(self) -> None:
        self.f = open(self.path, "a")  # noqa: SIM115 - held for the with block
        fcntl.flock(self.f, fcntl.LOCK_EX)

    def __exit__(self, *_: object) -> None:
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def write_atomic(path: Path, obj: object) -> None:
    body = json.dumps(obj, ensure_ascii=False, indent=1)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class ChoiceStore:
    """The owner's choices, one JSON file:

        {"choices": {"<page>/<region>": {"choice": "A" | ... | "hepsi-kotu" | "fark-yok" | null,
                                         "model": "<model behind the letter>", "note": "...",
                                         "at": "<UTC ISO time>"}}}

    Every change is a read-modify-write under a thread lock and an flock,
    written to a temporary file and renamed over the old one, as
    eval/altin/answers.py does: two quick taps cannot lose an update and a
    crash mid-write leaves the previous file whole."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def load(self) -> dict[str, dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        return dict(data.get("choices", {}))

    def set(self, key: str, choice: str | None, note: str, model: str | None) -> dict[str, dict]:
        with self._lock, self._file_lock():
            choices = self.load()
            if choice is None and not note:
                choices.pop(key, None)
            else:
                choices[key] = {"choice": choice, "model": model, "note": note,
                                "at": datetime.now(UTC).isoformat(timespec="seconds")}
            write_atomic(self.path, {"choices": dict(sorted(choices.items()))})
            return choices

    def _file_lock(self) -> _Flock:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return _Flock(self.path.with_name(self.path.name + ".lock"))


def blind_letters(path: Path, models: list[str]) -> dict[str, str]:
    """letter -> model, drawn once at random and kept in `path`; a model that
    appears later gets the next free letter, a known one keeps its own."""
    with _Flock(path.with_name(path.name + ".lock")):
        try:
            letters = json.loads(path.read_text(encoding="utf-8"))["letters"]
        except FileNotFoundError:
            letters = {}
        new = [m for m in models if m not in letters.values()]
        secrets.SystemRandom().shuffle(new)
        for m in new:
            letters[next(c for c in LETTERS if c not in letters)] = m
        if new:
            write_atomic(path, {"letters": dict(sorted(letters.items()))})
        return dict(sorted(letters.items()))


# --- Data --------------------------------------------------------------------


def load_runs(ceviri: Path) -> dict[str, dict[str, dict]]:
    """{model: {page: <page>.json}} for every run directory with a run.json."""
    runs: dict[str, dict[str, dict]] = {}
    for d in sorted((ceviri / "runs").glob("*/")):
        info = d / "run.json"
        if not info.is_file():
            continue
        model = json.loads(info.read_text(encoding="utf-8"))["model"]
        runs[model] = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in d.glob("*.json") if f.name != "run.json"}
    return runs


def translated_text(page_result: dict | None, region: str) -> str | None:
    if not page_result or not page_result.get("translated"):
        return None
    return next((r.get("translated_text") or "" for r in page_result["translated"]["regions"] if r["id"] == region), "")


def build_regions(arsiv: Path, runs: dict[str, dict[str, dict]], letters: dict[str, str]) -> list[dict]:
    out = []
    for f in sorted((arsiv / "altin-set" / "final").glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        for r in sorted(d["regions"], key=lambda r: r["order"]):
            if r["type"] in SKIP_TYPES:
                continue
            outs = {c: translated_text(runs.get(m, {}).get(d["page"]), r["id"]) for c, m in letters.items()}
            out.append({"key": f"{d['page']}/{r['id']}", "page": d["page"], "id": r["id"], "type": r["type"],
                        "ar": r["text"], "out": outs})
    return out


def model_speed(run_dir: Path) -> dict:
    info = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    pages = [json.loads(f.read_text(encoding="utf-8")) for f in run_dir.glob("*.json") if f.name != "run.json"]
    timed = [p for p in pages if p.get("metrics")]
    ev = sum(p["metrics"]["eval_count"] for p in timed)
    ns = sum(p["metrics"]["eval_duration"] for p in timed)
    return {"quant": (info.get("details") or {}).get("quantization_level", ""),
            "s_per_page": sum(p["wall_seconds"] for p in timed) / len(timed) if timed else None,
            "tok_s": ev / (ns / 1e9) if ns else None, "load_s": info.get("load_wall_seconds")}


class App:
    def __init__(self, arsiv: Path) -> None:
        self.arsiv = arsiv
        self.ceviri = arsiv / "ceviri"
        self.store = ChoiceStore(self.ceviri / "choices.json")

    def letters(self) -> dict[str, str]:
        return blind_letters(self.ceviri / "blind.json", sorted(load_runs(self.ceviri)))

    def data(self) -> dict:
        letters = self.letters()
        regions = build_regions(self.arsiv, load_runs(self.ceviri), letters)
        return {"letters": list(letters), "regions": regions, "choices": self.store.load()}

    def reveal(self) -> dict:
        letters = self.letters()
        dirs = {json.loads((d / "run.json").read_text(encoding="utf-8"))["model"]: d
                for d in (self.ceviri / "runs").glob("*/") if (d / "run.json").is_file()}
        return {"letters": letters, "speed": {c: model_speed(dirs[m]) for c, m in letters.items() if m in dirs}}

    def choose(self, body: dict) -> dict[str, dict]:
        """Validate and save one choice; ValueError on a bad request."""
        key, choice, note = body.get("key"), body.get("choice"), body.get("note") or ""
        if not isinstance(note, str) or len(note) > MAX_NOTE:
            raise ValueError("not çok uzun")
        letters = self.letters()
        if key not in {r["key"] for r in build_regions(self.arsiv, {}, letters)}:
            raise ValueError("bilinmeyen bölge")
        if choice is not None and choice not in letters and choice not in VERDICTS:
            raise ValueError("bilinmeyen seçim")
        return self.store.set(key, choice, note.strip(), letters.get(choice))


# --- HTTP --------------------------------------------------------------------


def handler(app: App) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "ceviri-review"

        def _send(self, status: int, body: bytes, ctype: str, cache: str = "no-store") -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, obj: object, status: int = 200) -> None:
            self._send(status, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _error(self, status: int, message: str) -> None:
            self._json({"error": message}, status)

        def do_HEAD(self) -> None:  # noqa: N802
            self.do_GET()

        def do_GET(self) -> None:  # noqa: N802
            path = urlsplit(self.path).path
            if path in ("/", "/index.html"):
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/data":
                self._json(app.data())
            elif path == "/api/reveal":
                self._json(app.reveal())
            elif path.startswith("/font/") and path.endswith(".ttf") and (f := find_font(path[6:-4])):
                self._send(200, f.read_bytes(), "font/ttf", "private, max-age=86400")
            else:
                self._error(404, "yok")

        def do_POST(self) -> None:  # noqa: N802
            origin = self.headers.get("Origin")
            if origin and urlsplit(origin).netloc != self.headers.get("Host"):
                return self._error(403, "başka bir siteden istek")
            if not self.headers.get("Content-Type", "").startswith("application/json"):
                return self._error(415, "JSON bekleniyor")
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                return self._error(413, "istek çok büyük")
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                return self._error(400, "bozuk JSON")
            if urlsplit(self.path).path != "/api/choice" or not isinstance(body, dict):
                return self._error(404, "yok")
            try:
                choices = app.choose(body)
            except ValueError as e:
                return self._error(400, str(e))
            self._json({"choices": choices})

    return Handler


def serve(arsiv: Path, port: int) -> ThreadingHTTPServer:
    # Loopback only: the board's tailnet proxy is how the phone reaches it.
    return ThreadingHTTPServer(("127.0.0.1", port), handler(App(arsiv)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("arsiv", type=Path)
    ap.add_argument("--port", type=int, default=5471)
    a = ap.parse_args()
    if not (a.arsiv / "ceviri" / "runs").is_dir():
        raise SystemExit(f"no {a.arsiv / 'ceviri' / 'runs'}: run eval/ceviri/translate first")
    httpd = serve(a.arsiv, a.port)
    host, port = httpd.server_address[:2]
    print(f"ceviri review page on http://{host}:{port}/ (choices: {a.arsiv / 'ceviri' / 'choices.json'})", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
