"""Pins the review step: decisions, the answer file, applying answers, the server.

    uv run --with pytest pytest eval/altin/test_review.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from answers import AnswerStore
from apply import apply_all, apply_region, settle
from decisions import compare, decision_id, describe, load_decisions
from norm import lafz
from score import masked_reference, score_text

HERE = Path(__file__).resolve().parent
ALLAH_GLYPH, ALLAH_PLAIN = "اللّٰه", "الله"


def dispute(id_: str, text: str, start: int, end: int, cands: dict, kind: str = "harakat") -> dict:
    return {"id": id_, "start": start, "end": end, "line": text.count("\n", 0, start), "kind": kind,
            "candidates": cands, "crop": f"disputes/p/{id_}.png",
            "group": " | ".join(sorted(set(cands.values())))}


def make_arsiv(tmp: Path, regions: list[dict], page: str = "p1") -> Path:
    (tmp / "reference").mkdir(parents=True, exist_ok=True)
    ref = {"page": page, "image": "pages/p.png", "source": {}, "regions": regions,
           "sources": {"base": "glyph", "other": "claude", "witness": None}}
    (tmp / "reference" / f"{page}.json").write_text(json.dumps(ref, ensure_ascii=False), encoding="utf-8")
    return tmp


def allah_region() -> dict:
    """Two lines, the Allah question twice (one group) and an unrelated haraka."""
    text = f"قال {ALLAH_GLYPH} تعالى\nبسم {ALLAH_GLYPH} عَلَمْ"
    a1 = text.index(ALLAH_GLYPH)
    a2 = text.index(ALLAH_GLYPH, a1 + 1)
    w = text.index("عَلَمْ")
    ds = [dispute("d001", text, a1, a1 + len(ALLAH_GLYPH), {"glyph": ALLAH_GLYPH, "claude": ALLAH_PLAIN}),
          dispute("d002", text, a2, a2 + len(ALLAH_GLYPH), {"glyph": ALLAH_GLYPH, "claude": ALLAH_PLAIN}),
          dispute("d003", text, w, w + len("عَلَمْ"), {"glyph": "عَلَمْ", "claude": "عِلْم"})]
    return {"id": "r01", "type": "body", "order": 1, "box": [0, 0, 10, 10], "text": text, "disputes": ds}


# --- decisions ------------------------------------------------------------------

def test_a_group_is_one_decision_and_the_differing_marks_are_named(tmp_path):
    decs = load_decisions(make_arsiv(tmp_path, [allah_region()]))
    assert len(decs) == 2
    allah = next(d for d in decs if len(d["members"]) == 2)
    assert allah["id"] == decision_id("p1", f"{ALLAH_PLAIN} | {ALLAH_GLYPH}")
    a, b = allah["candidates"]
    assert (a["label"], a["text"], b["label"], b["text"]) == ("A", ALLAH_GLYPH, "B", ALLAH_PLAIN)
    (note,) = b["notes"]
    assert note["letter_name"] == "lam"
    assert note["a_marks"] == ["şedde", "küçük elif"] and note["b_marks"] == []
    assert [t for t, d in a["segments"] if d] == ["لّٰ"]


@pytest.mark.parametrize("a, b, want", [
    ("اللهِ", "الله", ("marks", ["esre"], [])),
    ("يَجِيءَ", "يَجِىءَ", ("letters", ["ye (noktalı)"], ["elif maksure (noktasız ye)"])),
    ("علو", "علوم", ("letters", [], ["mim"])),
])
def test_compare_names_the_difference_in_turkish(a, b, want):
    _, _, notes = compare(a, b)
    (n,) = notes
    got = (n["type"], n["a_marks"], n["b_marks"]) if n["type"] == "marks" else (n["type"], n["a_names"], n["b_names"])
    assert got == want


def test_describe_splits_letters_with_their_marks():
    assert [(c["cluster"], c["marks"]) for c in describe("بِّ")] == [("بِّ", ["esre", "şedde"])]


def test_an_unread_candidate_gets_no_label(tmp_path):
    text = "قال [?][?] قال"
    s = text.index("[?]")
    reg = {"id": "r01", "type": "body", "order": 1, "box": [0, 0, 1, 1], "text": text,
           "disputes": [dispute("d001", text, s, s + 6, {"glyph": "[?][?]", "claude": "كذا"}, "unread")]}
    (dec,) = load_decisions(make_arsiv(tmp_path, [reg]))
    assert [(c["label"], c["unread"]) for c in dec["candidates"]] == [(None, True), ("A", False)]


# --- applying answers -----------------------------------------------------------

def _resolver(table: dict):
    return lambda d: table.get(d["id"])


def test_settling_replaces_text_and_moves_open_disputes():
    reg = allah_region()
    text, kept, resolved = apply_region(reg["text"], reg["disputes"], _resolver({"d001": ALLAH_PLAIN, "d002": ALLAH_PLAIN}))
    # The settled plain reading is written in the lafz convention (norm.lafz).
    assert text == f"قال {ALLAH_GLYPH} تعالى\nبسم {ALLAH_GLYPH} عَلَمْ"
    assert [d["id"] for d in resolved] == ["d001", "d002"]
    (d3,) = kept
    assert text[d3["start"]:d3["end"]] == "عَلَمْ" and d3["line"] == 1


def test_nothing_settled_leaves_the_region_as_it_was():
    reg = allah_region()
    text, kept, resolved = apply_region(reg["text"], reg["disputes"], _resolver({}))
    assert (text, kept, resolved) == (reg["text"], reg["disputes"], [])


def test_choosing_the_base_reading_keeps_a_line_break_inside_the_span():
    text = "أول سطر\nثاني"
    d = dispute("d001", text, 4, 12, {"glyph": "سطر ثاني", "claude": "سطرثاني"}, "spacing")
    new, kept, _ = apply_region(text, [d], _resolver({"d001": "سطر ثاني"}))
    assert new == text and kept == []


def test_an_inserted_word_gets_its_spaces_and_a_deleted_one_leaves_none():
    text = "قال تعالى"
    ins = dispute("d001", text, 4, 4, {"glyph": "", "claude": "الله"}, "letters")
    assert apply_region(text, [ins], _resolver({"d001": "الله"}))[0] == f"قال {ALLAH_GLYPH} تعالى"
    text2 = "قال الله تعالى"
    dele = dispute("d001", text2, 4, 8, {"glyph": "الله", "claude": ""}, "letters")
    assert apply_region(text2, [dele], _resolver({"d001": ""}))[0] == "قال تعالى"


def test_an_open_empty_dispute_keeps_its_place_after_an_earlier_change():
    text = "قال اللّٰه تعالى"
    a = dispute("d001", text, 4, 10, {"glyph": ALLAH_GLYPH, "claude": ALLAH_PLAIN})
    gap = dispute("d002", text, 11, 11, {"glyph": "", "claude": "جل"}, "letters")
    new, kept, _ = apply_region(text, [a, gap], _resolver({"d001": ALLAH_PLAIN}))
    assert new == "قال اللّٰه تعالى"  # settled plain, written in the lafz convention
    assert (kept[0]["start"], kept[0]["end"]) == (11, 11) and new[11:].startswith("تعالى")


def test_the_lafz_convention_moves_open_disputes_after_a_bare_lafz():
    # Riyaz: both sources wrote a bare lafz, so no dispute covers it; final/
    # spells it اللّٰه (two characters longer) and later open disputes move.
    text = "قال الله عَلَمْ\nبسم اللهِ تعالى"
    w = text.index("عَلَمْ")
    open1 = dispute("d001", text, w, w + len("عَلَمْ"), {"claude": "عَلَمْ", "gemini": "عِلْم"})
    gap = dispute("d002", text, len(text) - len("تعالى"), len(text) - len("تعالى"), {"claude": "", "gemini": "جل"}, "letters")
    new, kept, _ = apply_region(text, [open1, gap], _resolver({}))
    assert new == "قال اللّٰه عَلَمْ\nبسم اللّٰهِ تعالى"
    d1, d2 = kept
    assert new[d1["start"]:d1["end"]] == "عَلَمْ" and d1["line"] == 0
    assert d2["start"] == d2["end"] == new.index("تعالى") and d2["line"] == 1


@pytest.mark.parametrize("answer, want", [
    ({"answer": "candidate", "text": ALLAH_PLAIN}, ALLAH_PLAIN),
    ({"answer": "typed", "text": "  اللـه  "}, "الله"),  # canonical form: tatweel and spaces go
    ({"answer": "unsure", "text": ""}, None),
    ({"answer": "candidate", "text": "غيره"}, None),  # stale: no longer a candidate
    (None, None),
])
def test_settle(answer, want):
    d = allah_region()["disputes"][0]
    assert settle(answer, d) == want


def test_apply_all_settles_every_member_of_an_answered_group(tmp_path):
    arsiv = make_arsiv(tmp_path, [allah_region()])
    store = AnswerStore(arsiv / "answers.json")
    store.set(decision_id("p1", f"{ALLAH_PLAIN} | {ALLAH_GLYPH}"), "candidate", ALLAH_PLAIN, f"{ALLAH_PLAIN} | {ALLAH_GLYPH}")
    store.set(decision_id("p1", "عَلَمْ | عِلْم"), "unsure")
    r = apply_all(arsiv, store.path)
    assert (r["decisions"], r["settled"], r["unsure"], r["unanswered"], r["disputes_settled"]) == (2, 1, 1, 0, 2)
    final = json.loads((arsiv / "final" / "p1.json").read_text(encoding="utf-8"))
    reg = final["regions"][0]
    assert reg["text"] == f"قال {ALLAH_GLYPH} تعالى\nبسم {ALLAH_GLYPH} عَلَمْ"  # lafz convention
    assert [d["id"] for d in reg["disputes"]] == ["d003"]
    # A reader matching the settled text scores clean; the open dispute stays masked.
    ref = masked_reference(reg["text"], reg["disputes"], True)
    assert score_text(ref, reg["text"].replace("\n", " ").replace("عَلَمْ", "عِلْم")).errors == 0
    # The merged reference is untouched, so a second run starts from the same input.
    assert apply_all(arsiv, store.path) == r


def test_apply_on_the_real_gold_set_without_answers_reproduces_the_merge(tmp_path):
    real = HERE.parents[1] / "arsiv" / "altin-set" / "reference"
    if not real.is_dir():
        pytest.skip("gold-set data not present (arsiv/ is not in git)")
    (tmp_path / "reference").symlink_to(real)
    r = apply_all(tmp_path, tmp_path / "answers.json")
    assert (r["decisions"], r["settled"]) == (68, 0)
    for f in real.glob("*.json"):
        merged = json.loads(f.read_text(encoding="utf-8"))
        final = json.loads((tmp_path / "final" / f.name).read_text(encoding="utf-8"))
        # Equal up to the lafz convention, which final/ applies and reference/ does not.
        for g, m in zip(final["regions"], merged["regions"], strict=True):
            assert g["text"] == lafz(m["text"])
            moved = ("start", "end", "line")
            assert [{k: v for k, v in d.items() if k not in moved} for d in g["disputes"]] == \
                   [{k: v for k, v in d.items() if k not in moved} for d in m["disputes"]]
            for d, e in zip(g["disputes"], m["disputes"]):
                assert g["text"][d["start"]:d["end"]] == lafz(m["text"][e["start"]:e["end"]])


# --- the answer file --------------------------------------------------------------

def test_store_set_change_and_clear(tmp_path):
    s = AnswerStore(tmp_path / "answers.json")
    s.set("p/1", "candidate", "a")
    s.set("p/1", "typed", "b")
    assert s.load()["p/1"]["answer"] == "typed"
    s.set("p/1", None)
    assert s.load() == {}
    with pytest.raises(ValueError):
        s.set("p/1", "maybe")


def test_concurrent_threads_lose_no_update(tmp_path):
    s = AnswerStore(tmp_path / "answers.json")
    with ThreadPoolExecutor(16) as ex:
        list(ex.map(lambda i: s.set(f"p/{i}", "candidate", str(i)), range(80)))
    assert len(s.load()) == 80


def test_concurrent_processes_lose_no_update(tmp_path):
    path = tmp_path / "answers.json"
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from answers import AnswerStore; from pathlib import Path;"
            "s = AnswerStore(Path(sys.argv[2]));"
            "[s.set(f'{sys.argv[3]}/{i}', 'unsure') for i in range(15)]")
    procs = [subprocess.Popen([sys.executable, "-c", code, str(HERE), str(path), f"w{k}"]) for k in range(4)]
    assert all(p.wait() == 0 for p in procs)
    assert len(AnswerStore(path).load()) == 60


def test_a_crash_mid_write_keeps_the_previous_file(tmp_path, monkeypatch):
    s = AnswerStore(tmp_path / "answers.json")
    s.set("p/1", "candidate", "a")
    before = s.path.read_bytes()

    def boom(*_):
        raise OSError("disk gone")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        s.set("p/2", "candidate", "b")
    assert s.path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir() if p.suffix == ".tmp"] == []


# --- the server -------------------------------------------------------------------

@pytest.fixture
def server(tmp_path):
    from review import serve

    arsiv = make_arsiv(tmp_path, [allah_region()])
    httpd = serve(arsiv, 0)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", arsiv
    httpd.shutdown()
    httpd.server_close()


def _post(url: str, body: dict, headers: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_server_binds_loopback_only(server):
    url, _ = server
    assert url.startswith("http://127.0.0.1:")


def test_quick_taps_on_the_server_lose_no_update(server):
    url, arsiv = server
    with urllib.request.urlopen(url + "/api/decisions") as r:
        decs = json.loads(r.read())["decisions"]
    allah, other = sorted(decs, key=lambda d: -len(d["members"]))
    taps = [{"id": allah["id"], "answer": "candidate", "text": ALLAH_PLAIN},
            {"id": other["id"], "answer": "unsure"}] * 10
    with ThreadPoolExecutor(8) as ex:
        codes = [c for c, _ in ex.map(lambda b: _post(url + "/api/answer", b), taps)]
    assert codes == [200] * 20
    saved = AnswerStore(arsiv / "answers.json").load()
    assert saved[allah["id"]]["text"] == ALLAH_PLAIN and saved[other["id"]]["answer"] == "unsure"


def test_server_refuses_bad_answers_and_foreign_origins(server):
    url, _ = server
    with urllib.request.urlopen(url + "/api/decisions") as r:
        dec = json.loads(r.read())["decisions"][0]
    assert _post(url + "/api/answer", {"id": dec["id"], "answer": "candidate", "text": "غيره"})[0] == 400
    assert _post(url + "/api/answer", {"id": "nope", "answer": "unsure"})[0] == 400
    assert _post(url + "/api/answer", {"id": dec["id"], "answer": "unsure"}, {"Origin": "https://evil.example"})[0] == 403
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(url + "/crop/../answers.json")
