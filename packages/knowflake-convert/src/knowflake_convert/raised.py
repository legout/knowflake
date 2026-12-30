"""Digits that the page prints raised, marked where their text is written (Spec 0006 R7).

The runs are found once per page from the positions of PDFium's native characters, with the grouping and limits of
the measurement in ``project/research/2026-12-29-raised-note-digits.md``. Nothing that decides anything sees a mark:
``PageMarks.put`` adds two placeholders to a piece of text as it is written, ``markdown`` or ``plain`` spells them.
"""

import ctypes
import math
import re
from bisect import bisect_left
from itertools import accumulate

import pypdfium2.raw as pdfium_c

from .extraction import LINE_HYPHEN, _aligned_slots, _font

# Lone surrogates: decoding neither PDFium's nor LiteParse's text can produce one, so no source character is taken.
_OPEN, _CLOSE = "\ud800", "\ud801"
_UPRIGHT = 1e-3  # baseline slope that is float noise, not a turned or sloped line
_DIGITS = re.compile(r"[+\-\u2212\u00b1]?\d+(?:,\s*[+\-\u2212\u00b1]?\d+)*")  # digits, a list, a sign


def markdown(text):
    return text.replace(_OPEN, "\\[\u2191").replace(_CLOSE, "\\]")


def plain(text):
    return text.replace(_OPEN, "[\u2191").replace(_CLOSE, "]")


def unmarked(text):
    return text.replace(_OPEN, "").replace(_CLOSE, "")


def escaped(line, at):
    """``line`` with a backslash before the character at position ``at`` of the unmarked line."""
    spot = [i for i, c in enumerate(line) if c not in (_OPEN, _CLOSE)][at]
    return line[:spot] + "\\" + line[spot:]


class PageMarks:
    """The raised runs of one extracted page and which of them have been written with a mark."""

    def __init__(self, document, index, native):
        self.text = native.text or ""
        self.runs, self.glyphs = [], []
        if any(c.isdecimal() for c in self.text):
            self.glyphs = _glyphs(document, index, native)
            self.runs = _runs(self.text, self.glyphs)
        # byte offset of each code point, to read the native byte ranges
        self.at = list(accumulate((len(c.encode("utf-8")) for c in self.text), initial=0)) if self.runs else []
        self.placed = set()

    @property
    def unplaced(self):
        return len(self.placed) < len(self.runs)

    def put(self, shown, start, stop):
        """``shown``, the native bytes ``start`` to ``stop`` as written but for whitespace and line-end hyphens, with
        the placeholders around each raised run that lies wholly in them."""
        if not self.runs:
            return shown
        first, last = bisect_left(self.at, start), bisect_left(self.at, stop)
        inside = [run for run in self.runs if first <= run[0] and run[1] <= last]
        if not inside:
            return shown
        # The n-th character that is no whitespace is the same one in both texts.
        native = [i for i in range(first, last) if not self.text[i].isspace()]
        there = [i for i, c in enumerate(shown) if not c.isspace()]
        if len(native) != len(there):
            return shown  # not the same text: nothing is guessed
        # Marks hang on their own characters, so two runs side by side cannot interleave.
        marked = list(shown)
        for run in inside:
            first_at, last_at = there[bisect_left(native, run[0])], there[bisect_left(native, run[1]) - 1]
            marked[first_at] = _OPEN + marked[first_at]
            marked[last_at] += _CLOSE
            self.placed.add(run)
        return "".join(marked)

    def places(self, texts):
        """[native byte range or None] for each (text, PDF box or None) of a parser's items. A text is tied to native
        characters only when it stands exactly once in the page, or when the characters under its box read so exactly
        once; the order of equal texts is no evidence, and characters claimed twice are tied to neither."""
        if not self.runs:
            return [None] * len(texts)
        native = self.text.replace(LINE_HYPHEN, "-")
        found = []
        for text, box in texts:
            words = text.split()
            hits = [m.span(1) for m in re.finditer(
                "(?=(" + r"\s+".join(map(re.escape, words)) + "))", native)] if words else []
            if len(hits) > 1:
                hits = [hit for hit in hits if box and all(
                    self._under(i, box) for i in range(*hit) if not native[i].isspace())]
            found.append(hits[0] if len(hits) == 1 else None)
        claims = [0] * len(native)
        for hit in filter(None, found):
            for i in range(*hit):
                claims[i] += 1
        return [(self.at[hit[0]], self.at[hit[1]]) if hit and max(claims[slice(*hit)]) == 1 else None
                for hit in found]

    def _under(self, i, box):
        glyph = self.glyphs[i]
        return (glyph is not None and box[0] <= (glyph[0] + glyph[2]) / 2 <= box[2]
                and box[1] <= (glyph[1] + glyph[3]) / 2 <= box[3])


def _glyphs(document, index, native):
    """(left, bottom, right, top of the loose box, baseline, font name) per code point; None for whitespace, for
    a character without a position of its own and for one that does not stand upright on a horizontal baseline."""
    glyphs, fonts = [], {}
    page = document.get_page(index)
    try:
        textpage = page.get_textpage()
        try:
            for char, slot in zip(native.text, _aligned_slots(textpage, native.page_box, native.text), strict=True):
                # A supplementary character has two slots: as in extraction, they count only where both agree.
                parts = () if char.isspace() or slot is None else slot if isinstance(slot, tuple) else (slot,)
                found = {_glyph(textpage, part, fonts) for part in parts}
                glyphs.append(found.pop() if len(found) == 1 else None)
        except ValueError:  # a character slot PDFium cannot read: no position is claimed
            glyphs = [None] * len(native.text)
        finally:
            textpage.close()
    finally:
        page.close()
    return glyphs


def _glyph(textpage, slot, fonts):
    x, y, matrix = ctypes.c_double(), ctypes.c_double(), pdfium_c.FS_MATRIX()
    if not (pdfium_c.FPDFText_IsGenerated(textpage, slot) == 0
            and pdfium_c.FPDFText_GetCharOrigin(textpage, slot, x, y)
            and pdfium_c.FPDFText_GetMatrix(textpage, slot, matrix)):
        return None
    obj = ctypes.cast(pdfium_c.FPDFText_GetTextObject(textpage, slot), ctypes.c_void_p).value
    if obj not in fonts:
        fonts[obj] = _font(textpage, slot, obj)[:2]
    name, size = fonts[obj]
    if not size:  # unknown or zero: the direction of the axes is unknown, no position is claimed
        return None
    # The limits compare page heights of axis-parallel boxes: on a turned line, advance would read as a raise.
    # The matrix lacks the sign of the font size; with it the baseline is (a, b). A slanted font (c) is judged.
    sign = math.copysign(1, size)
    if not (sign * matrix.d > 0 and abs(matrix.b) <= _UPRIGHT * sign * matrix.a):
        return None
    try:
        box = textpage.get_charbox(slot, loose=True)
    except Exception:
        return None
    return (*box, y.value, name) if all(math.isfinite(v) for v in box) else None


def _runs(text, glyphs):
    """[(start, end)] of the raised digit runs that touch a letter or digit before them or a digit after them."""
    groups = []
    for i, g in enumerate(glyphs):
        if g is None:
            continue
        if groups:
            j = groups[-1][-1]
            a = glyphs[j]
            if (not text[j + 1:i].strip() and abs(a[4] - g[4]) <= .5 and abs(_height(g) - _height(a)) <= .1 * _height(a)
                    and -.3 * _height(a) <= g[0] - a[2] <= .45 * _height(a)):
                groups[-1].append(i)
                continue
        groups.append([i])
    runs = []
    for k, group in enumerate(groups):
        i, j = group[0], group[-1]
        if not _DIGITS.fullmatch(text[i:j + 1]):
            continue
        if not (i and text[i - 1].isalnum() or text[j + 1:j + 2].isdecimal()):
            continue  # it touches nothing it could be read as part of
        before = groups[k - 1][-1] if k else None
        after = groups[k + 1][0] if k + 1 < len(groups) else None
        if (before is not None and not text[before + 1:i].strip()
                and _raised(glyphs[i], glyphs[before], glyphs[i][0] - glyphs[before][2])
                or after is not None and not text[j + 1:after].strip()
                and _raised(glyphs[j], glyphs[after], glyphs[after][0] - glyphs[j][2])):
            runs.append((i, j + 1))
    return runs


def _raised(glyph, neighbor, gap):
    height = _height(neighbor)
    return (height > 0 and .35 * height <= _height(glyph) <= .85 * height
            and .15 * height <= glyph[4] - neighbor[4] <= .70 * height
            and -.18 * height <= gap <= .5 * height and bool(glyph[5] and neighbor[5]))


def _height(glyph):
    return glyph[3] - glyph[1]
