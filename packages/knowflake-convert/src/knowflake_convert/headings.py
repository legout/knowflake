"""Bookmarks confirmed as headings by the native lines of their page (Spec 0006 R4).

Each bookmark is decided once, before any page is written and independently of any layout parser. Extracted
pages live one at a time; per bookmark only the byte ranges of its lines persist, and per document the texts
of the lines in the page margins.
"""

import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from typing import NamedTuple

from .analysis import _MARGIN, _NUMBERED, _PREFIXED, _union
from .extraction import extract_page
from .inspection import _read_outline, _words
from .review import LINE_HYPHEN

_LINE = re.compile(rb"[^\r\n\x02]*\x02|[^\r\n\x02]+")  # a line-end hyphen belongs to the line it ends


class Line(NamedTuple):
    range: tuple  # UTF-8 byte range in the native page text, without outer whitespace
    text: str  # whitespace-normalized, a line-end hyphen read as "-"
    hyphen: bool  # ends in a line-end hyphen
    box: tuple | None  # None when any part has no position of its own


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
        self.unplaced = set()  # texts of lines without a position: they may stand in a margin
        if all(b["page"] is None or b["y"] is None for b in self.bookmarks):
            return
        found, complete = {}, True
        for index in range(page_count):
            page = extract_page(document, index)
            if page.status == "failed":
                complete = False
                continue
            lines = native_lines(page)
            self.margins.update({(line.text, zone) for line in lines if (zone := _zone(line, page.page_box))})
            self.unplaced.update(line.text for line in lines if line.box is None)
            if page.rotation == 0:
                found.update(_match(self.by_page.get(index, ()), lines, page.page_box))
        self._confirm(found, complete)

    def _confirm(self, found, complete):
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
                    zone and (not complete or line.text in self.unplaced or self.margins[line.text, zone] > 1)
                    for line, zone in zip(lines, zones, strict=True)) and (
                    None in (number, parent) or number.rpartition(".")[0] == parent):
                b["place"] = [line.range for line in lines]
            if own or b["place"]:
                numbers[i] = number

    def placed(self, index):
        """The page's confirmed bookmarks, by position in the text."""
        return sorted((b for b in self.by_page.get(index, ()) if b["place"]), key=lambda b: b["place"])

    def in_native_order(self, index, native):
        """The ``placed`` bookmarks where all text printed above the heading comes before it and all text printed
        below it after it. Repeated margin lines and bare page numbers are ignored."""
        placed = self.placed(index)
        if not placed:
            return []
        lines = native_lines(native)
        heights = []
        for line in lines:
            zone = _zone(line, native.page_box)
            ignored = zone and (self.margins[line.text, zone] > 1 or line.text.isdecimal())
            heights.append(None if ignored else _middle(line.box) if line.box else float("nan"))
        lowest = _running(heights, min, float("inf"))  # of the lines before each position
        highest = _running(heights[::-1], max, float("-inf"))[::-1]  # of the lines from each position on
        at = {line.range: k for k, line in enumerate(lines)}
        safe = []
        for b in placed:
            first, last = at[b["place"][0]], at[b["place"][-1]]
            box = _union([line.box for line in lines[first:last + 1]])
            if lowest[first] >= box[3] and highest[last + 1] <= box[1]:  # false for any unknown position
                safe.append(b)
        return safe

    def unwritten(self, index, native_text, recognized):
        """True when the page shows the title of a bookmark not ``written``, or its words after another number."""
        titles = {b["title"] for b in self.by_page.get(index, ()) if not b["written"]} - {""}
        if not titles:
            return False
        text = "\n".join([_words(native_text.replace(LINE_HYPHEN, joint)) for joint in ("-", "- ")]
                         + [_words(line) for line in recognized])
        for title in titles:
            numbered = _PREFIXED.fullmatch(title)
            words = numbered.group(2) if numbered else title
            before = r"(?<![\w.])\d+(?:\.\d+)*\.? " if numbered else r"(?<!\w)"
            if words in text and re.search(before + re.escape(words) + r"(?!\w)", text):
                return True
        return False


def native_lines(native):
    """The nonblank lines of an extracted page in native order."""
    starts = [span["byte_range"][0] for span in native.spans]  # spans hold every character but whitespace
    lines = []
    for match in _LINE.finditer(native.text.encode("utf-8")):
        spans = native.spans[max(bisect_right(starts, match.start()) - 1, 0):bisect_left(starts, match.end())]
        spans = [s for s in spans if s["byte_range"][1] > match.start()]
        if not spans:
            continue
        start, end = spans[0]["byte_range"][0], spans[-1]["byte_range"][1]
        whole = match.start() <= start and end <= match.end()  # a run across two lines has one box for both
        value = match.group().decode("utf-8")
        lines.append(Line((max(start, match.start()), min(end, match.end())),
                          _words(value.replace(LINE_HYPHEN, "-")), value.endswith(LINE_HYPHEN),
                          _union([s["box"] for s in spans]) if whole and all(s["box"] for s in spans) else None))
    return lines


def _match(bookmarks, lines, page_box):
    """{id(bookmark): (lines, printed number or None, margin of each line)} for the bookmarks of one page with
    exactly one place near their position that reads as the title and that no other bookmark claims."""
    wanted = {b["title"] for b in bookmarks if b["title"]}
    if not wanted:
        return {}
    exact, numbered = defaultdict(list), defaultdict(list)  # title -> [(line numbers, printed number, box)]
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
                    boxes = [lines[n].box for n in place]
                    index[title].append((place, number, None if None in boxes else boxes))
    places = {}  # title -> (places without a position, the others by the first line's lower edge, tallest first line)
    for title in wanted:
        found = exact[title] + (numbered[title] if not _NUMBERED.match(title) else [])
        known = sorted((p for p in found if p[2]), key=lambda p: p[2][0][1])
        places[title] = ([p for p in found if not p[2]], known,
                         max((boxes[0][3] - boxes[0][1] for _, _, boxes in known), default=0))
    claims, matches = Counter(), {}
    for b in bookmarks:
        unknown, known, tallest = places.get(b["title"], ((), (), 0))
        if b["y"] is not None:  # the I4 band; a place without a position may be in it
            low, high = b["y"] - 33, b["y"] + 8
            known = [p for p in known[bisect_left(known, low - tallest, key=lambda p: p[2][0][1]):
                                      bisect_right(known, high, key=lambda p: p[2][0][1])]
                     if all(box[1] <= high and box[3] >= low for box in p[2])]
        near = [*unknown, *known]  # without a height, a bookmark may mean any of them
        claims.update(k for place, _, _ in near for k in place)
        if len(near) == 1 and b["y"] is not None and near[0][2]:
            matches[id(b)] = near[0]
    return {key: ([lines[k] for k in place], number, [_zone(lines[k], page_box) for k in place])
            for key, (place, number, _) in matches.items() if all(claims[k] == 1 for k in place)}


def _whole(place, lines, middles):
    """False when the lines do not stand together or other text continues one of them on its printed line."""
    boxes = [lines[k].box for k in place]
    if None in boxes:
        return True  # unknown: kept as a possible place, never confirmed
    if len(boxes) == 2:
        a, b = boxes
        below = _middle(b) < a[1] and a[0] < b[2] and b[0] < a[2]
        if not below and not (a[1] <= _middle(b) <= a[3] and a[2] <= b[0]):
            return False  # neither one below the other nor side by side, left to right
    for box in boxes:
        height = box[3] - box[1]
        for _, k in middles[bisect_left(middles, (box[1],)):bisect_right(middles, (box[3], len(lines)))]:
            if k not in place and lines[k].box[0] - box[2] <= height and box[0] - lines[k].box[2] <= height:
                return False  # closer than a gutter (Spec 0006 C3): one printed line in two native parts
    return True


def _zone(line, page_box):
    """The page margin a line stands in, or None."""
    if line.box is None:
        return None
    band = _MARGIN * (page_box[3] - page_box[1])
    middle = _middle(line.box)
    return "top" if middle >= page_box[3] - band else "bottom" if middle <= page_box[1] + band else None


def _middle(box):
    return (box[1] + box[3]) / 2


def _running(heights, pick, start):
    """[start, pick of the first 1, 2, ... heights]; None is skipped, an unknown height (nan) stays unknown."""
    result = [start]
    for height in heights:
        last = result[-1]
        result.append(last if height is None or last != last else height if height != height else pick(last, height))
    return result
