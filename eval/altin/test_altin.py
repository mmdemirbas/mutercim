"""Pins the gold-set normalisation, merge and metrics on small hand-made cases.

    uv run --with pytest --with rapidfuzz --with pillow pytest eval/altin
"""

from __future__ import annotations

import pytest

from merge import disagreements, kind, region_text
from norm import canonical, lafz, lafz_tagged, strip_harakat
from score import masked_reference, match_regions, order_score, score_page, score_text, hyp_form
from textfile import parse_blocks

PBUH = "ﷺ"  # ﷺ
RADI = "﵁"  # ﵁


# --- normalisation -----------------------------------------------------------

@pytest.mark.parametrize(
    "raw, want",
    [
        ("١٥٣٠", "1530"),  # Arabic-Indic digits
        ("۱۲", "12"),  # Extended Arabic-Indic digits
        ("كنـــز", "كنز"),  # tatweel
        ("ﻻ", "لا"),  # lam-alif presentation form
        ("ﺍﻟ", "ال"),  # isolated / initial forms
        (PBUH, PBUH),  # honorific kept, not spelled out
        ("﴿قال﴾", "﴿قال﴾"),  # ornate brackets kept
        ("(خ ٦٦٣٩ ، م)", "(خ6639،م)"),  # spaces at punctuation and digits
        ("رأى  رجل\nرؤيا", "رأى رجل رؤيا"),  # whitespace runs and line breaks
        ("a – b", "a-b"),  # dash forms
        ("ى ي ة ه أ ا", "ى ي ة ه أ ا"),  # letters are not folded
        ("وَلاَ", "وَلَا"),  # a mark after the alif of lam-alif goes to the lam
        ("إلاَّ", "إلَّا"),  # shadda and fatha both move (NFC orders them)
        ("قولاً", "قولاً"),  # tanwin stays after the alif
        ("لأَنْ", "لأَنْ"),  # a mark on a hamza alif stays
    ],
)
def test_canonical_cases(raw: str, want: str) -> None:
    assert canonical(raw) == want


def test_canonical_composes_nfc() -> None:
    assert canonical("آ") == "آ"  # alif + madda -> آ


def test_strip_harakat_keeps_letters_and_honorifics() -> None:
    assert strip_harakat("أَصَبْتَ " + PBUH + " اللّٰهِ") == "أصبت " + PBUH + " الله"


# --- the lafz convention (after canonical) -------------------------------------

G = "\u0651\u0670"  # shadda + dagger alif


@pytest.mark.parametrize(
    "raw, want",
    [
        ("الله", f"الل{G}ه"),
        ("والله", f"والل{G}ه"),
        ("فالله", f"فالل{G}ه"),
        ("بالله", f"بالل{G}ه"),
        ("تالله", f"تالل{G}ه"),
        ("وبالله", f"وبالل{G}ه"),
        ("وتالله", f"وتالل{G}ه"),
        ("فبالله", f"فبالل{G}ه"),
        ("لله", f"لل{G}ه"),
        ("ولله", f"ولل{G}ه"),
        ("فلله", f"فلل{G}ه"),
        ("اللَّهُ", f"الل{G}هُ"),  # marks on the lam replaced, the case vowel on ه kept
        ("اللهِ", f"الل{G}هِ"),
        ("لِلَّهِ", f"لِل{G}هِ"),  # the kasra on the first lam stays
        ("وَاللَّهِ", f"وَالل{G}هِ"),
        ("اللّٰهِ", "اللّٰهِ"),  # already in the convention
        ("قال الله تعالى", f"قال الل{G}ه تعالى"),
        ("(الله)", f"(الل{G}ه)"),  # punctuation ends the word
        ("اللهم", "اللهم"),
        ("اللهب", "اللهب"),
        ("اللهو", "اللهو"),
        ("له", "له"),
        ("كلله", "كلله"),
        ("بلله", "بلله"),
        ("الإله", "الإله"),
    ],
)
def test_lafz_cases(raw: str, want: str) -> None:
    assert lafz(raw) == want


@pytest.mark.parametrize("raw", ["ﷲ", "وﷲ", "اللـه"])
def test_lafz_after_canonical_covers_the_ligature_and_tatweel(raw: str) -> None:
    assert lafz(canonical(raw)) == canonical(lafz(canonical(raw))) == ("و" if raw.startswith("و") else "") + f"الل{G}ه"


@pytest.mark.parametrize("raw", ["اللهُ", "لِلَّهِ", "ﷲ", "اللهم له", "قال الله"])
def test_lafz_is_idempotent(raw: str) -> None:
    once = lafz(canonical(raw))
    assert lafz(once) == once


def test_lafz_keeps_tags_at_both_ends_of_the_replaced_marks() -> None:
    items = [("ا", 0), ("ل", 0), ("ل", 1), ("\u064e", 2), ("\u0651", 3), ("ه", 4), ("\u0650", 5), (" ", 6)]
    assert lafz_tagged(items) == [("ا", 0), ("ل", 0), ("ل", 1), ("\u0651", 2), ("\u0670", 3),
                                  ("ه", 4), ("\u0650", 5), (" ", 6)]
    # No marks to replace: both new marks take the lam's tag.
    assert [t for _, t in lafz_tagged([("ل", 7), ("ل", 8), ("ه", 9)])] == [7, 8, 8, 8, 9]


def test_a_reader_is_not_charged_for_the_lafz_spelling() -> None:
    for hyp in ("قال الله", "قال ﷲ", "قال اللَّه", "قال اللّٰه"):
        assert _score("قال اللّٰه", hyp).errors == 0, hyp
    assert _score("قال اللّٰهِ", "قال الله").errors == 1  # the case vowel still counts


# --- text blocks ---------------------------------------------------------------

def test_parse_blocks_keeps_order_and_skips_blank_lines() -> None:
    assert parse_blocks("### r02\nb\n\n### r01\na\nc\n") == {"r02": ["b"], "r01": ["a", "c"]}


# --- merge -----------------------------------------------------------------------

def test_disagreements_flag_single_words() -> None:
    base = "قال رسول الله ﷺ لسعد"
    other = "قال رسول اللهِ ﷺ لسعيد"
    got = [(base[s:e], o) for s, e, o in disagreements(base, other)]
    assert got == [("الله", "اللهِ"), ("لسعد", "لسعيد")]


def test_disagreements_record_missing_and_extra_words() -> None:
    base = "أ ب ج"
    assert [(s, e, o) for s, e, o in disagreements(base, "أ ج")] == [(2, 3, "")]
    assert [(s, e, o) for s, e, o in disagreements(base, "أ ب د ج")] == [(4, 4, "د")]


def test_disagreements_ignore_line_breaks() -> None:
    assert disagreements("أ ب\nج", "أ\nب ج") == []


@pytest.mark.parametrize(
    "a, b, want",
    [
        ("النذركفارته", "النذر كفارته", "spacing"),
        ("أَصَبْتمْ", "أَصَبْتُمْ", "harakat"),
        ("﵃", "﵄", "honorific"),
        ("ح", "حم", "letters"),
        ("[?][?]", "وَلَمَّا", "unread"),
    ],
)
def test_kind(a: str, b: str, want: str) -> None:
    assert kind(a, b) == want


def test_region_text_canonicalises_each_line() -> None:
    assert region_text(["١٥٣٠) أَصَبْتَ", "", "  بَعْضَاً "]) == "1530)أَصَبْتَ\nبَعْضَاً"


# --- metrics ---------------------------------------------------------------------

def _score(ref: str, hyp: str, disputes: list[dict] | None = None, harakat: bool = True):
    return score_text(masked_reference(ref, disputes or [], harakat), hyp_form(hyp, harakat))


def test_identical_text_scores_zero() -> None:
    t = _score("قال رسول الله", "قال رسول الله")
    assert (t.errors, t.chars) == (0, 15)  # the lafz is counted as اللّٰه


def test_one_wrong_letter_is_one_edit() -> None:
    t = _score("حرف الألف", "حرز الألف")
    assert (t.errors, t.chars) == (1, 9)


def test_missing_haraka_counts_only_with_harakat() -> None:
    assert _score("أَصَبْتُمْ", "أَصَبْتمْ").errors == 1
    assert _score("أَصَبْتُمْ", "أَصَبْتمْ", harakat=False).errors == 0


def test_disputed_span_is_left_out() -> None:
    ref = "أ ب ج"
    dispute = [{"start": 2, "end": 3, "kind": "letters"}]
    t = _score(ref, "أ س ج", dispute)
    assert (t.errors, t.chars) == (0, 2)  # "ب" and its spaces neither counted nor charged


def test_harakat_dispute_still_counts_without_harakat() -> None:
    ref = "أ بَ ج"
    dispute = [{"start": 2, "end": 4, "kind": "harakat"}]
    assert _score(ref, "أ س ج", dispute).errors == 0
    assert _score(ref, "أ س ج", dispute, harakat=False).errors == 1


def test_insertion_at_an_empty_dispute_is_left_out() -> None:
    ref = "أ ج"
    dispute = [{"start": 2, "end": 2, "kind": "letters"}]
    assert _score(ref, "أ د ج", dispute).errors == 0
    assert _score(ref, "أ د ج").errors == 2  # without the dispute: "د" and a space


def test_honorific_accuracy_and_false_glyphs() -> None:
    ref = f"النبي {PBUH} وأبو بكر {RADI}"
    t = _score(ref, f"النبي {PBUH} وأبو بكر")
    assert (t.hon_ok, t.hon_total, t.hon_false) == (1, 2, 0)
    t = _score("قال له", f"قال {PBUH} له")
    assert (t.hon_total, t.hon_false) == (0, 1)


def test_spelled_out_honorific_is_a_miss() -> None:
    t = _score(f"النبي {PBUH}", "النبي صلى الله عليه وسلم")
    assert (t.hon_ok, t.hon_total) == (0, 1)


def test_order_score_counts_agreeing_pairs() -> None:
    ref = [{"id": f"r{i}", "type": "body", "order": i} for i in (1, 2, 3)]
    same = [{"id": f"r{i}", "order": i} for i in (1, 2, 3)]
    swapped = [{"id": "r1", "order": 1}, {"id": "r2", "order": 3}, {"id": "r3", "order": 2}]
    m = match_regions(ref, same)
    assert order_score(ref, same, m) == (3, 3)
    assert order_score(ref, swapped, match_regions(ref, swapped)) == (2, 3)


def test_order_score_ignores_header_and_page_number() -> None:
    ref = [{"id": "h", "type": "header", "order": 1}, {"id": "b", "type": "body", "order": 2},
           {"id": "p", "type": "page-number", "order": 3}]
    out = [{"id": "p", "order": 1}, {"id": "b", "order": 2}, {"id": "h", "order": 3}]
    assert order_score(ref, out, match_regions(ref, out)) == (0, 0)


def test_match_regions_by_box_when_ids_differ() -> None:
    ref = [{"id": "r1", "box": [0, 0, 100, 100]}, {"id": "r2", "box": [0, 200, 100, 300]}]
    out = [{"box": [0, 190, 100, 300]}, {"box": [5, 5, 100, 100]}]
    assert match_regions(ref, out) == {"r1": 1, "r2": 0}


def test_page_counts_unmatched_regions_both_ways() -> None:
    reference = {"page": "p", "regions": [
        {"id": "r1", "type": "body", "order": 1, "box": [0, 0, 10, 10], "text": "أب", "disputes": []},
        {"id": "r2", "type": "body", "order": 2, "box": [0, 20, 10, 30], "text": "جد", "disputes": []},
    ]}
    ps = score_page(reference, [{"id": "r1", "order": 1, "text": "أب"}, {"id": "x", "order": 2, "text": "هـو"}])
    assert ps.unmatched_ref == ["r2"] and ps.unmatched_out == 1
    assert (ps.with_h.errors, ps.with_h.chars) == (4, 4)  # 2 deleted + 2 inserted ("هـو" loses its tatweel)


def test_space_next_to_a_disputed_word_is_left_out() -> None:
    ref = "حرف الياء الأنغاس"
    dispute = [{"start": 10, "end": 17, "kind": "letters"}]
    t = _score(ref, "حرف الياء", dispute)
    assert (t.errors, t.chars) == (0, 9)
