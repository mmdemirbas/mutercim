"""Tests for the translation comparison: the analysis checks and the review
page's storage, blinding and API. Synthetic text only; no book text."""

from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import analyze  # noqa: E402
import review  # noqa: E402

GLOSSARY = [
    {"ar": ["صلى الله عليه وسلم", "ﷺ"], "tr": ["sallallâhu aleyhi ve sellem", "s.a.v."]},
    {"ar": ["أبو هريرة"], "tr": ["Ebû Hüreyre"]},
    {"ar": ["رضي الله عنه"], "tr": ["radıyallâhu anh"]},
    {"ar": ["علي"], "tr": ["Hz. Ali"]},
]


# --- analyze -----------------------------------------------------------------


@pytest.mark.parametrize(("text", "term", "want"), [
    ("قال أبو هريرة", "أبو هريرة", True),
    ("قال أَبُو هُرَيْرَةَ", "أبو هريرة", True),       # tashkeel ignored
    ("وأبو هريرة", "أبو هريرة", True),               # proclitic waw
    ("عليه السلام", "علي", False),                   # inside a longer word
    ("جاء علي", "علي", True),
    ("", "علي", False),
])
def test_ar_word_match(text, term, want):
    assert analyze.ar_word_match(text, term) is want


def test_solver_match_is_a_bare_substring():
    assert analyze.solver_match("عليه السلام", "علي")


@pytest.mark.parametrize(("text", "form", "lenient", "want"), [
    ("EBÛ HÜREYRE'den", "Ebû Hüreyre", False, True),
    ("Ebu Hureyre", "Ebû Hüreyre", False, False),
    ("Ebu Hüreyre", "Ebû Hüreyre", True, True),
    ("İSLAM", "islam", False, True),
    ("sallallahu-aleyhi ve sellem", "sallallâhu aleyhi ve sellem", True, True),
])
def test_tr_has(text, form, lenient, want):
    assert analyze.tr_has(text, form, lenient) is want


def test_glossary_findings_hit_and_miss():
    found = analyze.glossary_findings("قال أبو هريرة رضي الله عنه", "Ebû Hüreyre (r.a.) dedi", GLOSSARY)
    by_ar = {f["ar"]: f for f in found}
    assert set(by_ar) == {"أبو هريرة", "رضي الله عنه"}
    assert by_ar["أبو هريرة"]["strict"] and not by_ar["رضي الله عنه"]["lenient"]


def test_glossary_variant_form_counts():
    found = analyze.glossary_findings("النبي ﷺ", "Peygamber (s.a.v.)", GLOSSARY)
    assert found == [{"ar": "صلى الله عليه وسلم", "tr": GLOSSARY[0]["tr"], "strict": True, "lenient": True}]


def test_ligature_findings_look_up_the_spelled_phrase():
    found = analyze.ligature_findings("عمر ﵁", "Ömer radıyallâhu anh", GLOSSARY)
    assert found[0]["ligature"] and found[0]["strict"]
    assert analyze.ligature_findings("﵇", "x", GLOSSARY)[0]["strict"] is None  # not in this glossary


@pytest.mark.parametrize(("ar", "tr", "others", "want"), [
    ("نص", None, {}, ["sayfa-yok"]),
    ("نص", "  ", {}, ["bos"]),
    ("قال رسول الله", "قال رسول الله", {}, ["arapca-kaldi"]),
    ("ا" * 100, "kısa", {}, ["kisa"]),
    ("ا" * 20, "x" * 100, {}, ["uzun"]),
    ("ا" * 50, "Bu bir çeviri metnidir, oldukça uzun bir cümle.", {"r2": "Bu bir çeviri metnidir, oldukça uzun bir cümle!"},
     ["baska-bolge:r2"]),
    ("ا" * 30, "Allah'a hamd olsun. Not: burada müellif kısaltma kullanmış.", {}, ["not-eklendi"]),
    ("ا" * 30, "The Prophet said that the deeds are with intentions and", {}, ["ingilizce"]),
    ("ا" * 30, "Allah'a hamd olsun, salât ve selâm Resûlullah'a olsun.", {}, []),
])
def test_defects(ar, tr, others, want):
    assert analyze.defects(ar, tr, others) == want


# --- review: storage and blinding --------------------------------------------


def test_choice_store_set_clear_and_keep_note(tmp_path):
    store = review.ChoiceStore(tmp_path / "choices.json")
    store.set("p/r01", "A", "", "m1")
    store.set("p/r02", None, "sadece not", None)
    got = store.load()
    assert got["p/r01"]["choice"] == "A" and got["p/r01"]["model"] == "m1"
    assert got["p/r02"]["choice"] is None and got["p/r02"]["note"] == "sadece not"
    store.set("p/r01", None, "", None)
    assert "p/r01" not in store.load()


def test_choice_store_concurrent_writers_lose_nothing(tmp_path):
    store = review.ChoiceStore(tmp_path / "choices.json")
    threads = [threading.Thread(target=store.set, args=(f"p/r{i:02d}", "B", "", "m")) for i in range(40)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(store.load()) == 40


def test_blind_letters_are_stable_and_extend(tmp_path):
    path = tmp_path / "blind.json"
    first = review.blind_letters(path, ["m1", "m2", "m3"])
    assert sorted(first) == ["A", "B", "C"] and sorted(first.values()) == ["m1", "m2", "m3"]
    assert review.blind_letters(path, ["m3", "m1", "m2"]) == first
    more = review.blind_letters(path, ["m1", "m2", "m3", "m4"])
    assert more["D"] == "m4" and {k: v for k, v in more.items() if k != "D"} == first


# --- review: API -------------------------------------------------------------


def write_fixture(arsiv: Path) -> None:
    final = arsiv / "altin-set" / "final"
    final.mkdir(parents=True)
    final.joinpath("book-001.json").write_text(json.dumps({"page": "book-001", "regions": [
        {"id": "r01", "type": "header", "order": 1, "text": "باب"},
        {"id": "r02", "type": "body", "order": 2, "text": "قال أبو هريرة"},
        {"id": "r03", "type": "page-number", "order": 3, "text": "١"},
    ]}), encoding="utf-8")
    for model, text, ok in (("m1", "Ebû Hüreyre dedi", True), ("m2", "", False)):
        d = arsiv / "ceviri" / "runs" / model
        d.mkdir(parents=True)
        d.joinpath("run.json").write_text(json.dumps({"model": model, "load_wall_seconds": 3.0,
                                                      "details": {"quantization_level": "Q4_K_M"}}), encoding="utf-8")
        page = {"page": "book-001", "wall_seconds": 10.0, "error": "" if ok else "bozuk JSON",
                "metrics": {"eval_count": 100, "eval_duration": 10_000_000_000},
                "translated": {"regions": [{"id": "r01", "translated_text": "Bab"},
                                           {"id": "r02", "translated_text": text}]} if ok else None}
        d.joinpath("book-001.json").write_text(json.dumps(page), encoding="utf-8")


@pytest.fixture
def server(tmp_path):
    write_fixture(tmp_path)
    httpd = review.serve(tmp_path, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", tmp_path
    httpd.shutdown()
    httpd.server_close()


def get(url: str) -> dict:
    with urllib.request.urlopen(url) as r:
        return json.loads(r.read())


def post(url: str, body: dict, headers: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_server_binds_loopback(server):
    base, _ = server
    assert base.startswith("http://127.0.0.1:")


def test_data_is_blind_and_skips_page_numbers(server):
    base, _ = server
    d = get(base + "/api/data")
    assert [r["key"] for r in d["regions"]] == ["book-001/r01", "book-001/r02"]
    assert sorted(d["letters"]) == ["A", "B"]
    assert "m1" not in json.dumps(d) and "m2" not in json.dumps(d)
    outs = d["regions"][1]["out"]
    assert sorted(outs.values(), key=str) == ["Ebû Hüreyre dedi", None]


def test_choice_saved_with_model_and_revealed_later(server):
    base, arsiv = server
    letters = get(base + "/api/reveal")["letters"]
    m1 = next(c for c, m in letters.items() if m == "m1")
    status, body = post(base + "/api/choice", {"key": "book-001/r02", "choice": m1, "note": "iyi"})
    assert status == 200 and body["choices"]["book-001/r02"]["model"] == "m1"
    saved = json.loads((arsiv / "ceviri" / "choices.json").read_text(encoding="utf-8"))
    assert saved["choices"]["book-001/r02"]["note"] == "iyi"
    assert get(base + "/api/reveal")["speed"][m1]["tok_s"] == pytest.approx(10.0)


@pytest.mark.parametrize(("body", "status"), [
    ({"key": "book-001/r03", "choice": "A"}, 400),   # page number: not a region to judge
    ({"key": "book-001/r02", "choice": "Z"}, 400),
    ({"key": "book-001/r02", "choice": "hepsi-kotu", "note": "x" * 2000}, 400),
    ({"key": "book-001/r02", "choice": "fark-yok"}, 200),
])
def test_choice_validation(server, body, status):
    base, _ = server
    assert post(base + "/api/choice", body)[0] == status


def test_cross_site_post_refused(server):
    base, _ = server
    status, _ = post(base + "/api/choice", {"key": "book-001/r02", "choice": "A"}, {"Origin": "https://evil.example"})
    assert status == 403
