# /// script
# requires-python = ">=3.11"
# ///
"""The review page: the owner settles the gold set's decisions from his phone.

    uv run eval/altin/review.py ARSIV [--port 5470]

Serves review.html and a small JSON API on 127.0.0.1 only; the ajans board
starts it (`./ctl review`, ajans.toml) and reaches it over the tailnet.

    GET  /                  the page
    GET  /api/decisions     every decision (decisions.py) and the answers so far
    POST /api/answer        {"id", "answer": candidate|typed|unsure|null, "text"}
    POST /api/apply         apply.py over the saved answers; its summary
    GET  /api/describe?text=...   a typed form, letter by letter, named in Turkish
    GET  /crop/disputes/PAGE/dNNN.png   a dispute's line crop from ARSIV
    GET  /font/NAME.ttf     an installed Arabic font (not in git; read from the
                            font folders at request time)

Answers go to ARSIV/answers.json through answers.AnswerStore.
"""

from __future__ import annotations

import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from answers import AnswerStore
from apply import apply_all, summary_lines
from decisions import describe, load_decisions
from norm import canonical

HERE = Path(__file__).resolve().parent
PAGE = HERE / "review.html"
FONT_DIRS = [Path.home() / "Library/Fonts", Path("/Library/Fonts"), Path("/System/Library/Fonts/Supplemental")]
FONTS = {"scheherazade": "ScheherazadeNew-Regular.ttf", "amiri": "Amiri-Regular.ttf"}
CROP = re.compile(r"^disputes/[a-z0-9-]+/d\d{3}\.png$")
MAX_BODY = 64 * 1024


def find_font(name: str) -> Path | None:
    file = FONTS.get(name)
    if file is None:
        return None
    return next((d / file for d in FONT_DIRS if (d / file).is_file()), None)


class App:
    def __init__(self, arsiv: Path, answers: Path | None = None) -> None:
        self.arsiv = arsiv
        self.store = AnswerStore(answers or arsiv / "answers.json")

    def decisions(self) -> list[dict]:
        return load_decisions(self.arsiv)

    def answer(self, body: dict) -> dict[str, dict]:
        """Validate and save one answer; ValueError on a bad request."""
        did, answer, text = body.get("id"), body.get("answer"), body.get("text") or ""
        dec = next((d for d in self.decisions() if d["id"] == did), None)
        if dec is None:
            raise ValueError("bilinmeyen karar")
        if answer == "candidate":
            if text not in [c["text"] for c in dec["candidates"] if c["label"]]:
                raise ValueError("bu okuma bu kararın adaylarından biri değil")
        elif answer == "typed":
            text = canonical(text)
            if not text:
                raise ValueError("boş metin")
        elif answer not in ("unsure", None):
            raise ValueError("bilinmeyen cevap türü")
        return self.store.set(did, answer, text, dec["group"])


def handler(app: App) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "altin-review"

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
            url = urlsplit(self.path)
            path = url.path
            if path in ("/", "/index.html"):
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/decisions":
                self._json({"decisions": app.decisions(), "answers": app.store.load()})
            elif path == "/api/describe":
                text = canonical(parse_qs(url.query).get("text", [""])[0])[:400]
                self._json({"text": text, "clusters": describe(text)})
            elif path.startswith("/crop/") and CROP.match(path[len("/crop/"):]):
                file = app.arsiv / path[len("/crop/"):]
                if file.is_file():
                    self._send(200, file.read_bytes(), "image/png", "private, max-age=3600")
                else:
                    self._error(404, "kırpıntı yok")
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
            path = urlsplit(self.path).path
            if path == "/api/answer":
                try:
                    answers = app.answer(body)
                except ValueError as e:
                    return self._error(400, str(e))
                self._json({"answers": answers})
            elif path == "/api/apply":
                r = apply_all(app.arsiv, app.store.path)
                self._json({"summary": r, "lines": summary_lines(r)})
            else:
                self._error(404, "yok")

    return Handler


def serve(arsiv: Path, port: int, answers: Path | None = None) -> ThreadingHTTPServer:
    # Loopback only: the board's tailnet proxy is how the phone reaches it.
    return ThreadingHTTPServer(("127.0.0.1", port), handler(App(arsiv, answers)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("arsiv", type=Path)
    ap.add_argument("--port", type=int, default=5470)
    a = ap.parse_args()
    if not (a.arsiv / "reference").is_dir():
        raise SystemExit(f"no {a.arsiv / 'reference'}: run merge.py first")
    missing = [n for n in FONTS if find_font(n) is None]
    if missing:
        print("warning: fonts not installed:", ", ".join(FONTS[n] for n in missing))
    httpd = serve(a.arsiv, a.port)
    host, port = httpd.server_address[:2]
    print(f"review page on http://{host}:{port}/ (answers: {a.arsiv / 'answers.json'})", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
