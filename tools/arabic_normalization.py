#!/usr/bin/env python3
"""Conservative Arabic search normalization for OpenLexicon (Python 3.8+)."""

from __future__ import print_function

import re
import unicodedata


_ARABIC_DIACRITICS = (
    (0x0610, 0x061A),  # Arabic sign marks
    (0x064B, 0x0653),  # Short vowels, tanwin, shadda, sukun, maddah
    (0x0670, 0x0670),  # Superscript alef
    (0x06D6, 0x06ED),  # Quranic annotation marks
)

_ARABIC_TRANSLATION = str.maketrans({
    # Common alef spellings are treated as one search form.
    "\u0622": "\u0627",  # alef with madda
    "\u0623": "\u0627",  # alef with hamza above
    "\u0625": "\u0627",  # alef with hamza below
    "\u0671": "\u0627",  # alef wasla
    # Alef maqsura and Persian keyboard variants.
    "\u0649": "\u064a",  # alef maqsura -> yeh
    "\u06cc": "\u064a",  # Persian yeh -> Arabic yeh
    "\u06a9": "\u0643",  # Persian keheh -> Arabic kaf
})


def contains_arabic(value):
    """Return true when a value contains a character from an Arabic script block."""
    for character in str(value or ""):
        codepoint = ord(character)
        if (0x0600 <= codepoint <= 0x06FF or
                0x0750 <= codepoint <= 0x077F or
                0x08A0 <= codepoint <= 0x08FF or
                0xFB50 <= codepoint <= 0xFDFF or
                0xFE70 <= codepoint <= 0xFEFF):
            return True
    return False


def normalize_arabic(value):
    """Normalize Arabic spelling for lookup without changing the displayed text.

    Diacritics and tatweel are ignored; alef variants, alef maqsura, and
    Persian keyboard variants are mapped to common Arabic search forms.
    Ta marbuta (ة), hamza-bearing waw/yeh (ؤ/ئ), and ordinary letters remain
    distinct to avoid broad, misleading matches.
    """
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    text = text.translate(_ARABIC_TRANSLATION)
    output = []
    for character in text:
        codepoint = ord(character)
        if codepoint == 0x0640:  # tatweel
            continue
        if any(start <= codepoint <= end for start, end in _ARABIC_DIACRITICS):
            continue
        # Ignore direction/zero-width formatting controls, not lexical letters.
        if codepoint in (0x200E, 0x200F, 0x200C, 0x200D, 0xFEFF):
            continue
        output.append(character)
    return " ".join("".join(output).split())


def normalize_search_text(value, language_code):
    """Return the indexed lookup key for a text field and its language."""
    language = str(language_code or "").casefold()
    if language == "ar" or language.startswith("ar-") or language.startswith("ar_"):
        return normalize_arabic(value)
    return " ".join(str(value or "").casefold().split())
