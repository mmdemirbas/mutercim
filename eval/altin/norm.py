"""The one normalisation the gold set uses, for merging sources and for scoring.

Every text is compared in its canonical form. The rules, in order:

1. Unicode NFC.
2. Arabic presentation forms (U+FB50-U+FDFF, U+FE70-U+FEFF) are folded to
   their base letters with NFKC, one character at a time, except the honorific
   ligatures and ornate brackets in KEEP: those are what the honorific score
   counts, and NFKC would spell ﷺ out as four words.
3. Tatweel (U+0640) is removed: it stretches a word, it is not a letter.
4. Digits: Arabic-Indic (U+0660-0669) and Extended Arabic-Indic (U+06F0-06F9)
   become ASCII 0-9. A wrong digit still counts; its script does not.
5. Dash forms (U+2010-2015, U+2212) become "-".
6. Lam-alif: a vowel mark or shadda typed after the bare alif of a lam-alif
   (لاَ) moves onto the lam (لَا). The ligature draws the mark in one place, so
   the print cannot tell the two spellings apart. Tanwin stays where it is
   (ـاً and ـًا look different), and marks after أ إ آ stay with the hamza.
7. Whitespace: every run (line breaks included) becomes one space, and a space
   next to punctuation or between a digit and a non-digit is removed, so
   "(خ ٦٦٣٩ ، م)" and "(خ6639،م)" compare equal. Leading and trailing space
   is removed.

Nothing else is folded: hamza forms, ى/ي, ة/ه, quote styles and the Arabic
comma stay as they are, because the gold text is the print as printed.

HARAKAT is what "CER without harakat" strips after these rules; HONORIFICS is
what the honorific score counts.

After canonical, one spelling convention (lafz / lafz_tagged): the lafz of
Allah is written اللّٰه, with shadda and dagger alif on the lam before the final
ه, because the print draws the ligature with those marks and not every font
has the ligature glyph (the owner, 2026-12-12). It is an encoding convention,
not a reading: a word whose letters are الله, والله, فالله, بالله, تالله, وبالله,
وتالله, فبالله, لله, ولله or فلله gets exactly U+0651 U+0670 after that lam,
whatever marks it had there; the marks on ه (the case vowel, a real reading)
and on the other letters stay. اللهم, له and the like are left alone. ﷲ is
covered because canonical() has already folded it to bare الله.

It is kept out of canonical() on purpose: the merge groups, the decision ids
(sha1 of the group) and the keys of the owner's answers.json all derive from
canonical candidate texts, so changing canonical() would orphan his answers.
apply.py applies the convention to final/, score.py to reference and output.

The functions work on (char, tag) pairs so that a caller can carry a tag per
character (the scorer carries "inside a disputed span") through the rules.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable

HONORIFICS = frozenset(
    [chr(c) for c in range(0xFD40, 0xFD50)] + ["ﷺ", "ﷻ", "﷾", "﷿"] + ["ؐ", "ؑ", "ؒ", "ؓ"]
)
#: Presentation-range characters kept as they are.
KEEP = HONORIFICS | {"﴾", "﴿", "﷽"}
HARAKAT = frozenset(
    [chr(c) for c in range(0x064B, 0x0660)] + ["ٰ"] + [chr(c) for c in range(0x06D6, 0x06EE)]
)
TATWEEL = "ـ"
DASHES = frozenset(["‐", "‑", "‒", "–", "—", "―", "−"])
PUNCT = frozenset('،؛؟:.!?,;()[]{}«»"\'-*/،﴾﴿')
#: Placeholder the scorer puts into a reference where a disputed span is empty.
GAP = ""

Tagged = list[tuple[str, object]]


def _fold(c: str) -> str:
    if c in KEEP:
        return c
    if "ﭐ" <= c <= "﷿" or "ﹰ" <= c <= "﻿":
        return unicodedata.normalize("NFKC", c)
    if "٠" <= c <= "٩":
        return chr(ord(c) - 0x0660 + 0x30)
    if "۰" <= c <= "۹":
        return chr(ord(c) - 0x06F0 + 0x30)
    if c in DASHES:
        return "-"
    if c == TATWEEL:
        return ""
    if c.isspace():
        return " "
    return c


def _nfc(items: Tagged) -> Tagged:
    """NFC per tag run: composition only joins characters with the same tag,
    which is all the scorer needs (a tag boundary inside a letter+mark pair
    keeps both characters, as before)."""
    out: Tagged = []
    run: list[str] = []
    tag: object = None
    for c, t in items:
        if run and t != tag:
            out.extend((x, tag) for x in unicodedata.normalize("NFC", "".join(run)))
            run = []
        run.append(c)
        tag = t
    if run:
        out.extend((x, tag) for x in unicodedata.normalize("NFC", "".join(run)))
    return out


def _is_digit(c: str) -> bool:
    return "0" <= c <= "9"


LAM_ALIF_MARKS = frozenset("\u064e\u064f\u0650\u0651\u0652")  # fatha damma kasra shadda sukun


def _lam_alif(items: Tagged) -> Tagged:
    """Rule 6: ل ا <marks> -> ل <marks> ا when the lam carries no mark."""
    out = list(items)
    i = 0
    while i + 2 < len(out):
        if out[i][0] == "\u0644" and out[i + 1][0] == "\u0627" and out[i + 2][0] in LAM_ALIF_MARKS:
            k = i + 2
            while k < len(out) and out[k][0] in LAM_ALIF_MARKS:
                k += 1
            out[i + 1 : k] = out[i + 2 : k] + [out[i + 1]]
            i = k
        else:
            i += 1
    return out


def canonical_tagged(items: Iterable[tuple[str, object]]) -> Tagged:
    """Rules 1-7 over tagged characters; each output character keeps the tag
    of the input character it came from."""
    folded: Tagged = []
    for c, t in _nfc(list(items)):
        for x in _fold(c):
            folded.append((x, t))
    folded = _lam_alif(folded)
    out: Tagged = []
    for c, t in folded:  # collapse whitespace runs
        if c == " " and (not out or out[-1][0] == " "):
            continue
        out.append((c, t))
    while out and out[-1][0] == " ":
        out.pop()
    result: Tagged = []
    for i, (c, t) in enumerate(out):
        if c == " ":
            prev = result[-1][0] if result else ""
            nxt = out[i + 1][0] if i + 1 < len(out) else ""
            if prev in PUNCT or nxt in PUNCT or _is_digit(prev) != _is_digit(nxt):
                continue
        result.append((c, t))
    return result


def canonical(text: str) -> str:
    """The canonical form of a text (see the module docstring)."""
    return "".join(c for c, _ in canonical_tagged((c, None) for c in text))


#: Letter skeletons of the words spelled with the lafz convention.
LAFZ_SKELETONS = frozenset(
    ["الله", "والله", "فالله", "بالله", "تالله", "وبالله", "وتالله", "فبالله", "لله", "ولله", "فلله"]
)
#: Shadda + dagger alif, in NFC order (combining classes 33, 35).
LAFZ_MARKS = "ّٰ"


def _is_letter(c: str) -> bool:
    return "ء" <= c <= "ي" and c != TATWEEL


def lafz_tagged(items: Iterable[tuple[str, object]]) -> Tagged:
    """The lafz convention (module docstring) over tagged characters. A word is
    a maximal run of Arabic letters and HARAKAT. The new shadda takes the tag of
    the first mark it replaces and the dagger alif that of the last (the lam's
    tag where there were none), so a tagged span keeps both its ends."""
    items = list(items)
    out: Tagged = []
    i = 0
    while i < len(items):
        if not (_is_letter(items[i][0]) or items[i][0] in HARAKAT):
            out.append(items[i])
            i += 1
            continue
        j = i
        while j < len(items) and (_is_letter(items[j][0]) or items[j][0] in HARAKAT):
            j += 1
        word = items[i:j]
        letters = [k for k, (c, _) in enumerate(word) if _is_letter(c)]
        if "".join(word[k][0] for k in letters) in LAFZ_SKELETONS:
            lam, ha = letters[-2], letters[-1]
            marks = word[lam + 1 : ha]
            first = marks[0][1] if marks else word[lam][1]
            last = marks[-1][1] if marks else word[lam][1]
            word = word[: lam + 1] + [(LAFZ_MARKS[0], first), (LAFZ_MARKS[1], last)] + word[ha:]
        out += word
        i = j
    return out


def lafz(text: str) -> str:
    """The lafz convention over a plain text (apply after canonical)."""
    return "".join(c for c, _ in lafz_tagged((c, None) for c in text))


def strip_harakat_tagged(items: Iterable[tuple[str, object]]) -> Tagged:
    """Drop the characters in HARAKAT, keeping tags."""
    return [(c, t) for c, t in items if c not in HARAKAT]


def strip_harakat(text: str) -> str:
    return "".join(c for c in text if c not in HARAKAT)
