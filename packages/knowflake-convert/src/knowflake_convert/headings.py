"""Bookmarks confirmed as headings by the native lines of their page (Spec 0006 R4).

Each bookmark is decided once, before any page is written and independently of any layout parser. Extracted
pages live one at a time; per bookmark only the byte ranges of its lines persist, and per document the texts
of the lines in the page margins, with their boxes on pages that have bookmarks. Band and margins follow the
baselines of the characters, as in ``inspect`` and ``analyze``; boxes only relate printed text to other text.
"""

import ctypes
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from itertools import accumulate
from typing import NamedTuple

import pypdfium2.raw as pdfium_c

from .analysis import _NUMBERED, _PREFIXED, _union, _zone
from .extraction import _aligned_slots, extract_page
from .inspection import _read_outline, _words
from .review import LINE_HYPHEN

_LINE = re.compile(r"[^\r\n\x02]*\x02|[^\r\n\x02]+")  # a line-end hyphen belongs to the line it ends
_NUMBER = re.compile(r"\d+(?:\.\d+)*\.?")


class Line(NamedTuple):
    range: tuple  # UTF-8 byte range in the native page text, without outer whitespace
    text: str  # whitespace-normalized, a line-end hyphen read as "-"
    hyphen: bool  # ends in a line-end hyphen
    box: tuple | None  # None when any part has no position of its own
    base: float | None  # baseline of its first character, None when unknown
    reach: tuple | None  # bounds of the origins of all its characters, None when any is unknown
    numbered: bool  # its last word, alone or parted from the others by a gutter, is a decimal number


class Headings:
    """``bookmarks`` with the ``place`` of each confirmed one, the byte ranges of its one or two native lines, and
    whether its heading was ``written``."""

    def __init__(self, document, page_count):
        self.bookmarks, _ = _read_outline(document, page_count)
        self.by_page = defaultdict(list)
        for b in self.bookmarks:
            b["title"] = _words(b["title"].replace(LINE_HYPHEN, "-"))
            b["place"], b["written"] = None, False
            self.by_page[b["page"]].append(b)
        self.margins = Counter()  # (line text, margin) -> number of pages
        self.paged = Counter()  # (line text without its number, margin, number's end, number - page) -> number of pages
        self.unplaced = set()  # texts of lines without a position: they may stand in a margin
        self.edges = {}  # page with bookmarks -> [(line text, margin, byte range, box)] of its margin lines
        if all(b["page"] is None or b["y"] is None for b in self.bookmarks):
            return
        found, self.complete = {}, True
        for index in range(page_count):
            page = extract_page(document, index)
            if page.status == "failed":
                self.complete = False
                continue
            lines = native_lines(page, _origins(document, index, page))
            edges = [(line.text, zone, line.range, line.box) for line in lines
                     if (zone := _margin(line, page.page_box))]
            self.margins.update({(text, zone) for text, zone, *_ in edges})
            self.paged.update({key for text, zone, *_ in edges for key in _page_numbers(text, zone, index)})
            self.unplaced.update(line.text for line in lines if line.base is None)
            if index in self.by_page:
                self.edges[index] = edges
            if page.rotation == 0:
                found.update(_match(self.by_page.get(index, ()), lines, page.page_box))
        self._confirm(found)

    def _confirm(self, found):
        """Check each match against the page margins of the whole document and its parent's section number."""
        numbers, parents = {}, []  # known section numbers by outline position; the current ancestors
        for i, b in enumerate(self.bookmarks):
            del parents[b["depth"] - 1:]
            parent = numbers.get(parents[-1]) if parents else None
            parents.append(i)
            own = _NUMBERED.match(b["title"])
            lines, number, zones = found.get(id(b), (None, None, ()))
            number = own.group(1) if own else number
            if lines is not None and not any(
                    zone and (not self.complete or line.text in self.unplaced or self.margins[line.text, zone] > 1)
                    for line, zone in zip(lines, zones, strict=True)) and (
                    None in (number, parent) or number.rpartition(".")[0] == parent):
                b["place"] = [line.range for line in lines]
            if own or b["place"]:
                numbers[i] = number

    def placed(self, index):
        """The page's confirmed bookmarks, by position in the text."""
        return sorted((b for b in self.by_page.get(index, ()) if b["place"]), key=lambda b: b["place"])

    def in_order(self, index, native, pieces, written, columns=False):
        """The entries of ``written`` {piece key: bookmark} whose heading keeps its place in the emitted order of the
        page's ``pieces`` [(key, box)]: text printed above it comes before it, text printed below it after it.
        Text left of and below a heading that comes after it may continue the section of its own column, so it is
        unsafe too, unless a line reaching over both parts them or that column starts under the heading. With
        ``columns`` the order was checked by the first pass or a review: a column may also be finished before the
        heading, or start after it, but the heading may not interrupt it. Repeated margin lines, bare page numbers
        and margin lines that repeat but for a number advancing with the page are ignored; text without a position
        is never safe."""
        if not written:
            return {}
        ignored = [(place, box) for text, zone, place, box in self.edges.get(index, ())
                   if box and (self.margins[text, zone] > 1 or text.isdecimal() or self.complete and any(
                       self.paged[key] > 1 for key in _page_numbers(text, zone, index)))]

        def running(box):
            """True when the native text in ``box`` belongs to ignored lines, not only to their surroundings."""
            if not any(_holds(edge, box) for _, edge in ignored):
                return False
            starts = [s["byte_range"][0] for s in native.spans if s["box"] and _holds(box, s["box"])]
            return bool(starts) and all(any(a <= at < b for (a, b), _ in ignored) for at in starts)

        parts = _printed((box, written.get(key)) for key, box in pieces
                         if key in written or box is None or not running(box))
        if any(box is None for box, _ in parts):
            return {}
        boxes = [box for box, _ in parts]
        safe = {id(b) for n, (_, b) in enumerate(parts) if b is not None and _keeps_place(boxes, n, columns)}
        return {key: b for key, b in written.items() if id(b) in safe}

    def unwritten(self, index, native_text, recognized):
        """True when the page shows the title of a bookmark not ``written``, or its words after another number.
        ``recognized`` holds the lines read in each image region; a title may run over lines of one region."""
        titles = {b["title"] for b in self.by_page.get(index, ()) if not b["written"]} - {""}
        if not titles:
            return False
        text = "\n".join([_words(native_text.replace(LINE_HYPHEN, joint)) for joint in ("-", "- ")]
                         + [_words("".join(line if line.endswith(end) else line + " " for line in region))
                            for region in recognized for end in ("-", "\n")])
        for title in titles:
            numbered = _PREFIXED.fullmatch(title)
            words = numbered.group(2) if numbered else title
            before = r"(?<![\w.])\d+(?:\.\d+)*\.? " if numbered else r"(?<!\w)"
            if words in text and re.search(before + re.escape(words) + r"(?!\w)", text):
                return True
        return False


def _origins(document, index, page):
    """(x, baseline) of each code point of the extracted page's text, None where unknown."""
    x, y = ctypes.c_double(), ctypes.c_double()
    origins = []
    try:
        pdf_page = document.get_page(index)
        try:
            textpage = pdf_page.get_textpage()
            try:
                for slot in _aligned_slots(textpage, page.page_box, page.text):
                    slot = slot[0] if isinstance(slot, tuple) else slot  # a surrogate pair
                    known = slot is not None and pdfium_c.FPDFText_GetCharOrigin(textpage, slot, x, y)
                    origins.append((x.value, y.value) if known else None)
            finally:
                textpage.close()
        finally:
            pdf_page.close()
    except Exception:
        return [None] * len(page.text)
    return origins


def native_lines(native, origins):
    """The nonblank lines of an extracted page in native order; ``origins`` as from ``_origins``."""
    starts = [span["byte_range"][0] for span in native.spans]  # spans hold every character but whitespace
    lines, at, stop = [], 0, 0
    for match in _LINE.finditer(native.text):
        value = match.group()
        begin = stop + len(native.text[at:match.start()].encode("utf-8"))
        at, stop = match.end(), begin + len(value.encode("utf-8"))
        spans = native.spans[max(bisect_right(starts, begin) - 1, 0):bisect_left(starts, stop)]
        spans = [s for s in spans if s["byte_range"][1] > begin]
        if not spans:
            continue
        start, end = spans[0]["byte_range"][0], spans[-1]["byte_range"][1]
        whole = begin <= start and end <= stop  # a run across two lines has one box for both
        box = _union([s["box"] for s in spans]) if whole and all(s["box"] for s in spans) else None
        points = [origins[i] for i in range(*match.span()) if not native.text[i].isspace()]
        *others, last = value.split()
        numbered = bool(_NUMBER.fullmatch(last))
        if numbered and others and box:
            word = begin + len(value.rstrip().encode("utf-8")) - len(last.encode("utf-8"))
            before = [s["box"] for s in spans if s["byte_range"][0] < word]
            tail = [s["box"] for s in spans if s["byte_range"][0] >= word]
            numbered = bool(before and tail) and tail[0][0] - _union(before)[2] > box[3] - box[1]
        lines.append(Line(
            (max(start, begin), min(end, stop)), _words(value.replace(LINE_HYPHEN, "-")), value.endswith(LINE_HYPHEN),
            box, points[0][1] if points[0] else None,
            None if None in points else (*map(min, zip(*points, strict=True)), *map(max, zip(*points, strict=True))),
            numbered))
    return lines


def _match(bookmarks, lines, page_box):
    """{id(bookmark): (lines, printed number or None, margin of each line)} for the bookmarks of one page with
    exactly one place near their position that reads as the title and that no other bookmark claims."""
    wanted = {b["title"] for b in bookmarks if b["title"]}
    if not wanted:
        return {}
    exact, numbered = defaultdict(list), defaultdict(list)  # title -> [(line numbers, printed number, reaches)]
    middles = sorted((_middle(line.box), k) for k, line in enumerate(lines) if line.box)
    for k, line in enumerate(lines):
        readings = [((k,), line.text)]
        if k + 1 < len(lines):
            following = lines[k + 1]
            readings += [((k, k + 1), line.text + joint + following.text)
                         for joint in ((" ", "") if line.hyphen else (" ",))]
        for place, text in readings:
            prefixed = _PREFIXED.fullmatch(text)
            kinds = [(exact, text, None)] + ([(numbered, prefixed.group(2), prefixed.group(1))] if prefixed else [])
            for index, title, number in kinds:
                if title in wanted and _whole(place, lines, middles):
                    reaches = [lines[n].reach for n in place]
                    index[title].append((place, number, None if None in reaches else reaches))
    places = {}  # title -> (places without a position, the others by the first line's lowest baseline)
    for title in wanted:
        found = exact[title] + (numbered[title] if not _NUMBERED.match(title) else [])
        known = sorted((p for p in found if p[2]), key=lambda p: p[2][0][1])
        places[title] = [p for p in found if not p[2]], known
    claims, matches = Counter(), {}
    for b in bookmarks:
        unknown, known = places.get(b["title"], ((), ()))
        if b["y"] is not None:  # the I4 band; a place without a position may be in it
            if not page_box[1] <= b["y"] <= page_box[3]:
                continue  # a target off the page names no place
            low, high = max(page_box[1], b["y"] - 33), min(page_box[3], b["y"] + 8)
            known = [p for p in known[bisect_left(known, low, key=lambda p: p[2][0][1]):
                                      bisect_right(known, high, key=lambda p: p[2][0][1])]
                     if all(low <= r[1] and r[3] <= high and page_box[0] <= r[0] and r[2] <= page_box[2] for r in p[2])]
        near = [*unknown, *known]  # without a height, a bookmark may mean any of them
        claims.update(k for place, _, _ in near for k in place)
        if len(near) == 1 and b["y"] is not None and near[0][2] and all(lines[k].box for k in near[0][0]):
            matches[id(b)] = near[0]
    return {key: ([lines[k] for k in place], number, [_margin(lines[k], page_box) for k in place])
            for key, (place, number, _) in matches.items() if all(claims[k] == 1 for k in place)}


def _whole(place, lines, middles):
    """False when the lines do not stand together, other text continues one of them on its printed line, or a decimal
    number stored elsewhere stands directly before the first: a heading without it would drop it."""
    boxes = [lines[k].box for k in place]
    if None in boxes:
        return True  # unknown: kept as a possible place, never confirmed
    if len(boxes) == 2:
        a, b = boxes
        below = _middle(b) < a[1] and a[0] < b[2] and b[0] < a[2]
        if not below and not (a[1] <= _middle(b) <= a[3] and a[2] <= b[0]):
            return False  # neither one below the other nor side by side, left to right
    for n, box in enumerate(boxes):
        height = box[3] - box[1]
        row = [lines[k] for _, k in middles[bisect_left(middles, (box[1],)):bisect_right(middles, (box[3], len(lines)))]
               if k not in place]
        if any(line.box[0] - box[2] <= height and box[0] - line.box[2] <= height for line in row):
            return False  # closer than a gutter (Spec 0006 C3): one printed line in two native parts
        left = [line for line in row if line.box[0] < box[0]]
        if n == 0 and left and max(left, key=lambda line: line.box[2]).numbered:
            return False
    return True


def _margin(line, page_box):
    """The page margin the line's baseline stands in ("top" or "bottom"), or None."""
    return None if line.base is None else _zone({"base": line.base}, page_box)


def _page_numbers(text, zone, index):
    """The keys of ``Headings.paged`` for a margin line that starts or ends with a number of its page."""
    start, end = re.match(r"(\d{1,9}) (.+)", text), re.fullmatch(r"(.+) (\d{1,9})", text)
    return ([(start.group(2), zone, "start", int(start.group(1)) - index)] if start else []) + (
        [(end.group(1), zone, "end", int(end.group(2)) - index)] if end else [])


def _middle(box):
    return (box[1] + box[3]) / 2


def _holds(outer, box):
    """True when the centre of ``box`` lies in ``outer``."""
    return outer[0] <= (box[0] + box[2]) / 2 <= outer[2] and outer[1] <= _middle(box) <= outer[3]


def _printed(pieces):
    """[(box, bookmark)] with consecutive pieces of one heading, or of one printed line without a gutter, joined."""
    parts = []
    for box, b in pieces:
        if parts and parts[-1][1] is b and None not in (box, last := parts[-1][0]) and (b is not None or (
                last[1] <= _middle(box) <= last[3] and last[0] <= box[0] <= last[2] + last[3] - last[1])):
            parts[-1] = (_union([last, box]), b)
        else:
            parts.append((box, b))
    return parts


def _keeps_place(boxes, n, columns):
    """The rule of ``Headings.in_order`` for the heading ``boxes[n]`` among all boxes in emitted order."""
    box = boxes[n]
    above, below, beside = [], [], []  # [(other box, stands before the heading)]
    for k, other in enumerate(boxes):
        if k != n:
            middle = _middle(other)
            (above if middle >= box[3] else below if middle <= box[1] else beside).append((other, k < n))
    if any(not columns or _overlap(other, box) or before != (other[0] < box[0]) for other, before in beside):
        return False  # text at the heading's own height, unless read from left to right in a checked order
    under = _sides(box, [other for other, _ in below])
    over = _sides(_flip(box), [_flip(other) for other, _ in above])
    if all(before for _, before in above) and all(
            not before and (side >= 0 or _opens(other, box, boxes[:n], below))
            for (other, before), side in zip(below, under, strict=True)):
        if not columns:
            return True
        # Read by rows; a column right of the heading must not stand on both sides of it.
        right = [other for (other, before), side in zip(above, over, strict=True) if before and side > 0]
        if not any(later[0] >= box[2] and _overlap(later, other) for other in right for later in boxes[n + 1:]):
            return True
    if not columns:
        return False
    return (all(before == (side <= 0) for (_, before), side in zip(above, over, strict=True))
            and all(before == (side < 0) for (_, before), side in zip(below, under, strict=True)))


def _opens(other, box, earlier, below):
    """True when the column of ``other``, left of and below the heading ``box``, starts under that heading: it reaches
    under it, as below a centred title, and no ``earlier`` text stands in it left of the heading."""
    return (any(_overlap(line, box) and _overlap(line, other) for line, _ in below)
            and not any(line[2] <= box[0] and _overlap(line, other) for line in earlier))


def _sides(box, below):
    """Per box below ``box``: -1 or 1 when it stands left or right of it, 0 when it stands under it or a line
    between them reaches over both."""
    under = sorted((other for other in below if _overlap(other, box)), key=lambda other: -other[1])
    ends = [-other[1] for other in under]
    left = list(accumulate((other[0] for other in under), min))
    right = list(accumulate((other[2] for other in under), max))
    sides = []
    for other in below:
        between = bisect_right(ends, -_middle(other))
        if _overlap(other, box) or between and (
                left[between - 1] < other[2] if other[0] < box[0] else right[between - 1] > other[0]):
            sides.append(0)
        else:
            sides.append(-1 if other[0] < box[0] else 1)
    return sides


def _overlap(a, b):
    return a[0] < b[2] and b[0] < a[2]


def _flip(box):
    return (box[0], -box[3], box[2], -box[1])
