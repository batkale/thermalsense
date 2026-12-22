"""
The landing page's two dictionaries must carry the same keys, in both
languages, with list values of the same length.

`frontend/src/landing/strings.js` warns about a missing key only in a dev
build's console, which nobody reads. On 1 Dec 2026 a scripted edit removed
221 English keys in one go, everything from the "how it works" steps to the
2018 chronology entry, and the page went on rendering: the lookup falls back
to Turkish, so the English page silently turned half Turkish. This test reads
the file as text, so it runs without Node.
"""

import re
from pathlib import Path

STRINGS = Path(__file__).resolve().parents[2] / "frontend" / "src" / "landing" / "strings.js"
KEY = re.compile(r"^    (\w+)\s*:", re.M)


def _blocks():
    text = STRINGS.read_text(encoding="utf-8")
    tr_at, en_at = text.index("\n  tr: {"), text.index("\n  en: {")
    end = text.index("\n};", en_at)
    return text[tr_at:en_at], text[en_at:end]


def _list_lengths(block):
    """Top-level array values: key -> number of top-level items."""
    out = {}
    for m in re.finditer(r"^    (\w+)\s*:\s*\[\n(.*?)^    \],", block, re.M | re.S):
        items = [ln for ln in m.group(2).splitlines() if re.match(r"^      [\['A-Za-z]", ln)]
        out[m.group(1)] = len(items)
    return out


def test_both_languages_have_the_same_keys_in_the_same_order():
    tr, en = _blocks()
    tr_keys, en_keys = KEY.findall(tr), KEY.findall(en)
    assert len(tr_keys) > 200, "the dictionary looks truncated"
    assert sorted(set(tr_keys) - set(en_keys)) == [], "missing in en"
    assert sorted(set(en_keys) - set(tr_keys)) == [], "missing in tr"
    assert tr_keys == en_keys


def test_list_values_have_the_same_length_in_both_languages():
    tr, en = _blocks()
    tr_lists, en_lists = _list_lengths(tr), _list_lengths(en)
    assert tr_lists, "no list values found"
    assert tr_lists == en_lists
