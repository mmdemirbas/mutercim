"""The owner's decisions over the gold set's disputes, as the review page shows them.

A decision is one dispute group on one page (merge.py gives disputes with the
same candidates one `group`): answering it once settles every member. Its id
is `<page>/<hash of the group>`, so it survives a re-run of merge.py that
yields the same candidates.

For each decision this module also works out where the candidates differ and
names the differing marks and letters in Turkish, so a single kasra need not
be found by eye on a phone.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import unicodedata
from pathlib import Path

from norm import HARAKAT

#: What a source writes for a run it could not read (merge.UNREAD).
UNREAD = "[?]"

SOURCE_NAMES = {
    "glyph": "PDF glif kimlikleri",
    "claude": "Claude",
    "gemini": "Gemini",
    "witness": "Tanık metin (Riyaz AR, harekesiz)",
}

KIND_NAMES = {
    "harakat": "Hareke farkı",
    "letters": "Harf farkı",
    "spacing": "Boşluk farkı",
    "honorific": "Dua kısaltması farkı",
    "unread": "Bir kaynak okuyamadı",
}

MARK_NAMES = {
    "ً": "iki üstün (tenvin)",
    "ٌ": "iki ötre (tenvin)",
    "ٍ": "iki esre (tenvin)",
    "َ": "üstün",
    "ُ": "ötre",
    "ِ": "esre",
    "ّ": "şedde",
    "ْ": "sükûn",
    "ٓ": "med",
    "ٔ": "hemze (üstte)",
    "ٕ": "hemze (altta)",
    "ٖ": "küçük elif (altta)",
    "ٗ": "ters ötre",
    "٘": "gunne işareti",
    "ٰ": "küçük elif",
    "۟": "küçük yuvarlak (okunmaz)",
    "۠": "küçük dikdörtgen sıfır",
    "ۡ": "sükûn (Kur'an imlası)",
    "ۢ": "küçük mim (üstte)",
    "ۥ": "küçük vav",
    "ۦ": "küçük ye",
    "ۨ": "küçük nun",
    "۪": "alttaki nokta (imâle)",
    "۫": "üstteki nokta",
    "۬": "ortadaki nokta",
    "ۭ": "küçük mim (altta)",
}

LETTER_NAMES = {
    "ا": "elif", "أ": "elif (üstte hemze)", "إ": "elif (altta hemze)", "آ": "elif (med)",
    "ٱ": "elif (vasıl)", "ء": "hemze", "ؤ": "vav (hemzeli)", "ئ": "ye (hemzeli)",
    "ب": "be", "ت": "te", "ث": "se", "ج": "cim", "ح": "ha", "خ": "hı", "د": "dal",
    "ذ": "zel", "ر": "ra", "ز": "ze", "س": "sin", "ش": "şın", "ص": "sad", "ض": "dad",
    "ط": "tı", "ظ": "zı", "ع": "ayn", "غ": "gayn", "ف": "fe", "ق": "kaf", "ك": "kef",
    "ل": "lam", "م": "mim", "ن": "nun", "ه": "he", "و": "vav", "ي": "ye (noktalı)",
    "ى": "elif maksure (noktasız ye)", "ة": "te merbuta (yuvarlak te)", "ی": "ye (Farsça, noktasız)",
    " ": "boşluk", "،": "virgül", "؛": "noktalı virgül", "؟": "soru işareti", ".": "nokta",
    ":": "iki nokta", "(": "parantez", ")": "parantez", "«": "tırnak", "»": "tırnak",
    "-": "tire", "﴿": "ayet parantezi", "﴾": "ayet parantezi",
    "ﷺ": "sallallâhu aleyhi ve sellem (ﷺ)", "﵁": "radıyallâhu anh (﵁)",
    "﵂": "radıyallâhu anhâ (﵂)", "﵃": "radıyallâhu anhum (﵃)", "﵄": "radıyallâhu anhümâ (﵄)",
    "﵇": "aleyhisselâm (﵇)", "﷾": "sübhânehû ve teâlâ (﷾)", "ﷻ": "celle celâlühû (ﷻ)",
}


def decision_id(page: str, group: str) -> str:
    return f"{page}/{hashlib.sha1(group.encode('utf-8')).hexdigest()[:10]}"


def is_mark(c: str) -> bool:
    return c in HARAKAT and unicodedata.category(c) == "Mn"


def clusters(text: str) -> list[str]:
    """A letter (or space, digit, sign) with the marks that follow it."""
    out: list[str] = []
    for c in text:
        if is_mark(c) and out and not is_mark(out[-1][0]):
            out[-1] += c
        else:
            out.append(c)
    return out


def mark_name(c: str) -> str:
    return MARK_NAMES.get(c) or unicodedata.name(c, f"U+{ord(c):04X}").lower()


def letter_name(c: str) -> str:
    if c in LETTER_NAMES:
        return LETTER_NAMES[c]
    if c.isdigit():
        return "rakam"
    if is_mark(c):
        return "harfsiz işaret"
    return "listede yok: " + unicodedata.name(c, f"U+{ord(c):04X}").lower()


def describe(text: str) -> list[dict]:
    """Each cluster of `text` with its letter's and marks' Turkish names."""
    return [
        {"cluster": cl, "letter": cl[0], "letter_name": letter_name(cl[0]),
         "marks": [mark_name(m) for m in cl[1:]]}
        for cl in clusters(text)
    ]


def compare(a: str, b: str, marks: bool = True) -> tuple[set[int], set[int], list[dict]]:
    """Where two readings differ: the differing cluster indices of each and one
    note per difference. With marks=False only letters are compared."""
    ca, cb = clusters(a), clusters(b)
    sm = difflib.SequenceMatcher(None, [c[0] for c in ca], [c[0] for c in cb], autojunk=False)
    fa: set[int] = set()
    fb: set[int] = set()
    notes: list[dict] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            if not marks:
                continue
            for k in range(i2 - i1):
                x, y = ca[i1 + k], cb[j1 + k]
                if x != y:
                    fa.add(i1 + k)
                    fb.add(j1 + k)
                    notes.append({"type": "marks", "letter": x[0], "letter_name": letter_name(x[0]),
                                  "a": x, "b": y,
                                  "a_marks": [mark_name(m) for m in x[1:]],
                                  "b_marks": [mark_name(m) for m in y[1:]]})
            continue
        fa.update(range(i1, i2))
        fb.update(range(j1, j2))
        pa, pb = "".join(ca[i1:i2]), "".join(cb[j1:j2])
        notes.append({"type": "letters", "a": pa, "b": pb,
                      "a_names": [letter_name(c[0]) for c in ca[i1:i2]],
                      "b_names": [letter_name(c[0]) for c in cb[j1:j2]]})
    return fa, fb, notes


def _segments(text: str, flagged: set[int]) -> list[list]:
    """Runs of clusters as [text, differs]."""
    segs: list[list] = []
    for i, cl in enumerate(clusters(text)):
        d = i in flagged
        if segs and segs[-1][1] == d:
            segs[-1][0] += cl
        else:
            segs.append([cl, d])
    return segs


def _context(text: str, s: int, e: int, width: int = 40) -> tuple[str, str]:
    lo, hi = max(0, s - width), min(len(text), e + width)
    while lo > 0 and not text[lo - 1].isspace():
        lo -= 1
    while hi < len(text) and not text[hi].isspace():
        hi += 1
    before = ("… " if lo > 0 else "") + text[lo:s].replace("\n", " ")
    after = text[e:hi].replace("\n", " ") + (" …" if hi < len(text) else "")
    return before, after


def _x_fraction(text: str, s: int, e: int) -> float:
    """Where the span sits along its printed line, 0 = line start (right edge)."""
    ls = text.rfind("\n", 0, s) + 1
    le = text.find("\n", s)
    le = len(text) if le < 0 else le
    n = max(1, le - ls)
    return round(min(1.0, ((s - ls) + (min(e, le) - ls)) / 2 / n), 3)


def load_decisions(arsiv: Path) -> list[dict]:
    """Every decision, in page order, then by first member."""
    out: list[dict] = []
    for path in sorted((arsiv / "reference").glob("*.json")):
        ref = json.loads(path.read_text(encoding="utf-8"))
        page, base = ref["page"], ref["sources"]["base"]
        by_group: dict[str, dict] = {}
        for reg in ref["regions"]:
            for d in reg["disputes"]:
                dec = by_group.get(d["group"])
                if dec is None:
                    dec = by_group[d["group"]] = {
                        "id": decision_id(page, d["group"]), "page": page, "group": d["group"],
                        "kind": d["kind"], "kind_name": KIND_NAMES.get(d["kind"], d["kind"]),
                        "base": base, "members": [], "values": {},
                    }
                before, after = _context(reg["text"], d["start"], d["end"])
                dec["members"].append({
                    "dispute": d["id"], "region": reg["id"], "line": d["line"], "crop": d["crop"],
                    "before": before, "after": after, "x": _x_fraction(reg["text"], d["start"], d["end"]),
                })
                for src, val in d["candidates"].items():
                    dec["values"].setdefault(val, [])
                    if src not in dec["values"][val]:
                        dec["values"][val].append(src)
        for dec in by_group.values():
            out.append(_finish(dec))
    return out


def _finish(dec: dict) -> dict:
    """Candidates with labels, the differing spots marked and notes."""
    order = {dec["base"]: 0, "witness": 2}
    vals = sorted(dec.pop("values").items(), key=lambda kv: min(order.get(s, 1) for s in kv[1]))
    cands, label = [], 0
    for text, srcs in vals:
        unread = UNREAD in text
        c = {"text": text, "sources": srcs, "source_names": [SOURCE_NAMES.get(s, s) for s in srcs],
             "unread": unread, "empty": text == "", "witness": srcs == ["witness"],
             "label": None, "segments": [[text, False]], "notes": []}
        if not unread:
            c["label"] = chr(ord("A") + label)
            label += 1
        cands.append(c)
    choosable = [c for c in cands if c["label"]]
    if dec["kind"] != "unread" and len(choosable) >= 2:
        first = choosable[0]
        flagged_first: set[int] = set()
        for other in choosable[1:]:
            fa, fb, notes = compare(first["text"], other["text"], marks=not other["witness"])
            flagged_first |= fa
            other["segments"] = _segments(other["text"], fb)
            other["notes"] = notes
        first["segments"] = _segments(first["text"], flagged_first)
    dec["candidates"] = cands
    dec["first_text"] = choosable[0]["text"] if choosable else ""
    return dec

