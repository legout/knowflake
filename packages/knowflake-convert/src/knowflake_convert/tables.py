"""Reliable simple tables from positioned native text (Spec 0006 C3-C4, Plan step 4).

LiteParse table blocks (including borderless ones) and pdfplumber's ruled tables only propose a grid. A
table is kept only when every native PDFium span inside it lies within exactly one cell of a rectangular
grid with one header row, every cell holds one contiguous native run, and the proposing parsers' cell
texts agree with those runs. Anything less stays text with a notice, never a guessed row.
"""

import contextlib
import copy
import io
import itertools
import logging
import re
import threading

from .geometry import _union
from .inspection import InspectionError, _words

FRAME_SLACK = 0.01  # points two engines' page boxes may differ per edge, e.g. by rounding
_SLACK = 1.0  # points a native glyph box may extend past a cell edge
_ALIGN = 0.5  # points two grid edges may differ and still be one line
_STRIP = 0.8  # blank points between two drawn lines that end one table and open the next (Spec 0006 R5, C4d 5)
_JOINT = 2.0  # points a drawn line may stop short of the table's edge or of its next piece
_NUMBER = re.compile(r"[+\-\u2212\u00b1]?\d+(?:[.,\s]\d+)*%?")  # a signed number in any script's digits


@contextlib.contextmanager
def _unlogged():
    """pdfminer's log records quote what it parses, attachment names among it: drop those of this thread while
    pdfplumber works. A filter per engine logger, removed again; the caller's levels and handlers stay."""
    thread = threading.get_ident()

    def drop(record):
        return threading.get_ident() != thread

    loggers = [logger for name, logger in list(logging.Logger.manager.loggerDict.items())
               if name.split(".")[0] in ("pdfminer", "pdfplumber") and isinstance(logger, logging.Logger)]
    try:
        for logger in loggers:
            logger.addFilter(drop)
        yield
    finally:
        for logger in loggers:
            logger.removeFilter(drop)


class RuledTables:
    """pdfplumber's ruled-table candidates, opened lazily once per conversion over the same snapshot bytes."""

    def __init__(self, data):
        self.data, self.pdf, self.last, self.kept = data, None, (None, None), (None, None)

    @property
    def engine(self):
        if self.pdf is None:
            return None
        from importlib.metadata import version
        return {"name": "pdfplumber", "version": version("pdfplumber")}

    def candidates(self, index, page_box):
        """[(rows of PDF cell boxes or None, rows of cell texts, PDF table box)] for physical page ``index``, or None
        without detection where its page box is not usable. The last page's answer is kept, not read again."""
        if self.last[0] == index:
            return self.last[1]
        self.last = index, None  # a page that cannot be read is not tried again
        if self.pdf is None:
            try:
                import pdfplumber
            except ImportError:
                raise InspectionError("cpu_unavailable") from None
            with _unlogged():  # after the import, which creates the engine's loggers
                self.pdf = pdfplumber.open(io.BytesIO(self.data))
            _decode_copies(self.pdf.doc)
        with _unlogged():
            return self._detect(self.pdf, index, page_box)

    def _detect(self, pdf, index, page_box):
        page = pdf.pages[index]
        contents = page.page_obj.contents
        page.page_obj.contents = [copy.copy(c) for c in contents]  # decoded here, dropped below
        try:
            if (any(abs(a - b) > FRAME_SLACK for a, b in zip(page.bbox, page_box, strict=True))
                    or page_box[0] != 0 or page_box[1] != 0):
                return None  # another page frame: no checkable ruled evidence, not a veto
            height = page_box[3]

            def box(cell):
                return None if cell is None else [cell[0], height - cell[3], cell[2], height - cell[1]]

            self.last = index, [([[box(c) for c in row.cells] for row in table.rows], table.extract(), box(table.bbox))
                                for table in page.find_tables()]
            return self.last[1]
        finally:
            page.page_obj.contents = contents
            page.close()  # release the page's decoded objects

    def grids(self, index, found, spans):
        """[(box, cell boxes)] of the ``found`` candidates of page ``index`` that hold text, built once per page."""
        if self.kept[0] != index:
            self.kept = index, [(c[-1], [x for r in c[0] for x in r if x]) for c in found if _tabular(c, spans)]
        return self.kept[1]

    def close(self):
        if self.pdf is not None:
            with _unlogged():
                self.pdf.close()


def _decode_copies(doc):
    """Make pdfminer's ``doc`` resolve every stream to a fresh copy: a stream decodes in place and the document caches
    it for good, so each page's forms and content would stay decoded. The cached original stays undecoded."""
    from pdfminer.pdftypes import PDFStream
    getobj = doc.getobj

    def fresh(objid):
        obj = getobj(objid)
        return copy.copy(obj) if isinstance(obj, PDFStream) else obj
    doc.getobj = fresh  # public method behind every reference; were it bypassed, only the retention would return


def find_tables(parsed, frame, native, ruled, drawn):
    """(verified tables, whether any proposed table is not verified). A verified table holds ``rows``
    (header first), its PDF ``box``, the native ``spans`` byte ranges, the LiteParse ``items`` it covers and its
    ``stretch`` of the native text, None unless it can replace that text whatever the rest of the page (C4d 2-3).
    ``drawn()`` gives the page's ``drawn_lines``; it is called at most once, and only for a verified table."""
    blocks = parsed.blocks or []
    spans = native.spans
    proposed = [b for b in blocks if b.kind == "table"]
    ruled = [c for c in ruled if _tabular(c, spans)]  # a drawing or a boxed note alone is not a table
    if not proposed and not ruled:
        return [], False
    if frame is None or any(s["box"] is None for s in spans):
        return [], True  # proposed cells cannot be checked against native positions
    items = parsed.text_items
    tables = []
    for rects, texts, box in ruled:
        corroboration = [(c, t) for row_r, row_t in zip(rects, texts, strict=True)
                         for c, t in zip(row_r, row_t, strict=True)]
        header = None
        for i, block in enumerate(blocks):
            if block.kind == "table" and _overlaps(_block_box(block, frame), box):
                corroboration += [(_cell_box(cell, frame), cell.text) for row in block.rows or () for cell in row]
                body = _body(block, items, frame)
                if body is not None and len(body) == len(rects) - 1 and all(  # the same split as the ruled bands
                        len(row) == len(rects[r + 1]) and all(
                            rects[r + 1][j] and _inside(_centre(c), rects[r + 1][j]) for j, c in enumerate(row))
                        for r, row in enumerate(body)):
                    if block.header:  # LiteParse's own header: it must sit unspanned in the first ruled band
                        found = [_union([_item_box(items[k], frame) for k in c.text_item_indices])
                                 for c in block.header]
                        if (len(found) == len(rects[0]) and None not in found
                                and all(c.colspan in (None, 1) and c.rowspan in (None, 1) for c in block.header)
                                and all(rects[0][j] and _inside(_centre(b), rects[0][j])
                                        for j, b in enumerate(found))):
                            corroboration += [(b, c.text) for b, c in zip(found, block.header, strict=True)]
                            header = True
                    else:
                        line = _header_line(blocks, i, items, frame, body)
                        if line:
                            corroboration += [(b, items[k].text) for b, k in line]
                            header = [b for b, _ in line]
        tables.append(_verify(rects, box, native, corroboration, header))
    for i, block in enumerate(blocks):
        if block.kind == "table" and not any(_overlaps(_block_box(block, frame), box) for _, _, box in ruled):
            tables.append(_borderless(blocks, i, items, frame, native))
    boxes = [c[2] for c in ruled] + [t and t["box"] for t in tables[len(ruled):]]
    proposals, lines = [_block_box(b, frame) for b in proposed], None
    for n, table in enumerate(tables):
        if table is None:
            continue
        table["items"] = {k for k, item in enumerate(items) if _inside(_centre(_item_box(item, frame)), table["box"])}
        covered = sorted(c for k in table["items"] for c in items[k].text if not c.isspace())
        native_chars = sorted(c for row in table["rows"] for v in row for c in v if not c.isspace())
        if covered != native_chars:
            tables[n] = None  # LiteParse does not account for exactly the table's native text
            continue
        lines = [sorted(found, key=_level) for found in drawn()] if lines is None else lines
        left, bottom, right, top = table["box"]
        rules, columns = _rules((left, right), lines[0]), _rules((bottom, top), lines[1])
        if _ends_inside(table, rules):
            tables[n] = None  # two printed tables proposed as one: the lower rows have another header
        elif _cut_off(table, rules, columns, spans, n < len(ruled)):
            tables[n] = None  # text of its first or last printed row stands outside it
        elif not _alone(table, boxes[:n] + boxes[n + 1:], proposed, proposals, items):
            table["stretch"] = None
    return [t for t in tables if t], None in tables


def _alone(table, others, blocks, boxes, items):
    """True when the verified ``table`` overlaps none of the ``others`` and just one LiteParse table block, with
    box in ``boxes``, that proposes this table only: all its text lies in it and it overlaps no further block."""
    if None in boxes or any(_overlaps(box, table["box"]) for box in others):
        return False
    own = [k for k, box in enumerate(boxes) if _overlaps(box, table["box"])]
    return (len(own) == 1
            and all(k in table["items"] for k in blocks[own[0]].text_item_indices if items[k].text.strip())
            and not any(_overlaps(box, boxes[own[0]]) for k, box in enumerate(boxes) if k != own[0]))


def _rules(reach, lines):
    """[(level, start, end)] of the drawn separators over the whole ``reach`` of a table: its row separators from
    ``lines[0]`` with their height, left and right end, or its column separators from ``lines[1]`` with their x, lower
    and upper end. ``lines`` are sorted by level; blanks up to ``_STRIP`` belong to one separator, such as a thick line
    or the doubled borders of adjacent cells."""
    separators = []  # [low edge, high edge]
    for start, end, low, high in lines:
        if start >= reach[1] or end <= reach[0]:
            continue  # beside the table: it can only prolong a separator
        if not separators or low - separators[-1][1] > _STRIP:
            separators.append([low, high])
        separators[-1][1] = max(separators[-1][1], high)
    rules = []
    for low, high in separators:
        pieces = []
        for start, end, *_ in sorted(line for line in lines if line[2] <= high and low <= line[3]):
            if pieces and start <= pieces[-1][1] + _JOINT:
                pieces[-1][1] = max(pieces[-1][1], end)
            else:
                pieces.append([start, end])
        rules += [((low + high) / 2, start, end) for start, end in pieces
                  if start <= reach[0] + 2 * _JOINT and end >= reach[1] - _JOINT]
    return rules


def _ends_inside(table, rules):
    """True when a blank strip parts two rows: between their texts one drawn line over the whole width closes the
    upper row and another opens the lower one."""
    return any(sum(lower < y < upper for y, *_ in rules) > 1
               for (upper, _), (_, lower) in itertools.pairwise(table["middles"]))


def _cut_off(table, rules, columns, spans, grid):
    """True when text outside the table may belong to its first or last row. Where column lines run on past the table,
    the row between them is open. A drawn ``grid`` else ends at its own lines. A table from LiteParse alone ends at
    the next line over its width if lines part its rows; otherwise text no farther away than its own rows stand apart
    may belong to it."""
    rows = table["middles"]
    (low, last), (first, high) = rows[-1], rows[0]
    left, bottom, right, top = table["box"]
    columns = [(bottom, top), *((start, end) for x, start, end in columns if left - _JOINT <= x <= right + _JOINT)]
    regions = [(min(start for start, _ in columns), last, left, right),
               (first, max(end for _, end in columns), left, right)]
    if not grid:
        apart = max(upper - lower for (upper, _), (_, lower) in itertools.pairwise(rows))
        below, above = (low - apart, left, right), (high + apart, left, right)
        if any(low < y < high for y, *_ in rules):
            below = next((rule for rule in reversed(rules) if rule[0] < low), below)
            above = next((rule for rule in rules if rule[0] > high), above)
        regions += [(below[0], last, *below[1:]), (first, *above)]
    return any(start < box[2] and box[0] < end and bottom <= _centre(box)[1] <= top and not _overlaps(box, table["box"])
               for bottom, top, start, end in regions for box in (span["box"] for span in spans))


def _level(line):
    return (line[2] + line[3]) / 2


def _tabular(candidate, spans):
    rects = candidate[0]
    filled = sum(any(s["box"] is not None and _inside(_centre(s["box"]), c) for s in spans)
                 for row in rects for c in row if c is not None)
    return len(rects) >= 2 and max(len(row) for row in rects) >= 2 and filled >= 2


def _borderless(blocks, i, items, frame, native):
    """A LiteParse table block with its header: LiteParse's own positioned ``header`` cells, else the line
    directly above when it puts exactly one item over each column. Otherwise the header is ambiguous."""
    block = blocks[i]
    grid = _body(block, items, frame)
    if grid is None:
        return None
    corroboration = [(_cell_box(c, frame), c.text) for r in block.rows for c in r]
    if block.header:  # LiteParse's simple-table header, kept apart from the body rows
        if len(block.header) != len(grid[0]) or any(c.colspan not in (None, 1) or c.rowspan not in (None, 1)
                                                    for c in block.header):
            return None
        found = [_union([_item_box(items[k], frame) for k in c.text_item_indices]) for c in block.header]
        header = [c for c in found if c is not None]
        if len(header) != len(found):
            return None  # a header cell without positioned text
        corroboration += [(_cell_box(c, frame), c.text) for c in block.header]
        evidence = True
    else:
        line = _header_line(blocks, i, items, frame, grid)
        if line is None:
            return None
        header = evidence = [b for b, _ in line]
        corroboration += [(b, items[k].text) for b, k in line]
    grid.insert(0, header)
    columns = [[min(r[j][0] for r in grid), max(r[j][2] for r in grid)] for j in range(len(grid[0]))]
    bands = [[min(c[1] for c in r), max(c[3] for c in r)] for r in grid]
    if (any(a[1] >= b[0] for a, b in itertools.pairwise(columns))
            or any(a[0] <= b[1] for a, b in itertools.pairwise(bands))):
        return None  # columns or rows overlap: no unambiguous association
    rects = [[[col[0], band[0], col[1], band[1]] for col in columns] for band in bands]
    box = [columns[0][0], bands[-1][0], columns[-1][1], bands[0][1]]
    return _verify(rects, box, native, corroboration, evidence)


def _body(block, items, frame):
    """Positioned boxes of a LiteParse table block's rectangular, unspanned, fully filled body rows, or None."""
    rows = block.rows or []
    if (not rows or len({len(r) for r in rows}) != 1 or len(rows[0]) < 2
            or any(c.colspan not in (None, 1) or c.rowspan not in (None, 1) for r in rows for c in r)):
        return None
    found = [[_union([_item_box(items[k], frame) for k in c.text_item_indices]) for c in r] for r in rows]
    grid = [[c for c in r if c is not None] for r in found]
    if any(len(r) != len(rows[0]) for r in grid):
        return None  # an empty cell: no inferred key or fill-down
    return grid


def _header_line(blocks, i, items, frame, grid):
    """[(box, item index)] of the separate positioned line directly above body ``grid``, one item over each
    column, or None. Rules between them carry no text and are skipped."""
    previous = next((b for b in reversed(blocks[:i]) if b.text_item_indices or b.kind != "rule"), None)
    if previous is None or not previous.text_item_indices:
        return None
    line = sorted(((_item_box(items[k], frame), k) for k in previous.text_item_indices), key=lambda e: e[0][0])
    boxes = [b for b, _ in line]
    if len(boxes) != len(grid[0]) or max(b[1] for b in boxes) - min(b[1] for b in boxes) > _ALIGN:
        return None
    columns = [(min(r[j][0] for r in grid), max(r[j][2] for r in grid)) for j in range(len(grid[0]))]
    for j, b in enumerate(boxes):
        if [k for k, col in enumerate(columns) if b[0] < col[1] and col[0] < b[2]] != [j]:
            return None  # an item over no column or several columns
    pitch = grid[0][0][1] - grid[1][0][1] if len(grid) > 1 else 2 * (grid[0][0][3] - grid[0][0][1])
    if boxes[0][1] - grid[0][0][1] > pitch + _SLACK:
        return None  # not directly above the first row
    return line


def _verify(rects, box, native, corroboration, header=None):
    """Rows of literal cell text, or None unless the grid is rectangular, every native span touching the table
    lies in exactly one cell, each cell is one non-empty contiguous native run, parsers agree, and the first
    row is evidenced as a header: ``True`` when LiteParse detected it, else the boxes of a separate positioned
    line that falls one item per first-row cell and reads as labels over the body (``_labels``). Either way its
    first cell needs a letter and no bare number may stand in it twice. ``stretch`` is the native byte range of the
    table's text, None when other text lies in between; ``middles`` the lowest and highest text middle per row."""
    if (box is None or len(rects) < 2 or len(rects[0]) < 2
            or any(len(row) != len(rects[0]) or None in row for row in rects)):
        return None
    for row in rects:
        for j, c in enumerate(row):
            if (abs(c[0] - rects[0][j][0]) > _ALIGN or abs(c[2] - rects[0][j][2]) > _ALIGN
                    or abs(c[1] - row[0][1]) > _ALIGN or abs(c[3] - row[0][3]) > _ALIGN):
                return None  # a spanning, missing or misaligned cell
    cells = [[[] for _ in row] for row in rects]
    for index, span in enumerate(native.spans):
        if not _overlaps(span["box"], box):
            continue
        hits = [(r, j) for r, row in enumerate(rects) for j, c in enumerate(row) if _contains(c, span["box"])]
        if len(hits) != 1:
            return None  # text across a cell edge (clipped or shared), or between cells
        cells[hits[0][0]][hits[0][1]].append(index)
    text, spans = native.text, native.spans
    raw = text.encode("utf-8")
    rows, ranges = [], []
    for row in cells:
        values = []
        for members in row:
            if not members or members != list(range(members[0], members[-1] + 1)):
                return None  # an empty cell, or a cell interleaved with another in native order
            start, end = spans[members[0]]["byte_range"][0], spans[members[-1]]["byte_range"][1]
            values.append(_words(raw[start:end].decode("utf-8")))
            ranges.append([start, end])
        rows.append(values)
    for cell_box, value in corroboration:
        if cell_box is None:
            continue
        hits = [(r, j) for r, row in enumerate(rects) for j, c in enumerate(row) if _inside(_centre(cell_box), c)]
        if len(hits) != 1 or _words(value or "") != rows[hits[0][0]][hits[0][1]]:
            return None  # a proposing parser reads that cell differently
    if header is not True and not (
            header and len(header) == len(rects[0])
            and all(_inside(_centre(b), rects[0][j]) for j, b in enumerate(header)) and _labels(rows)):
        return None  # a filled first row or a type change alone is not a header: its scope is ambiguous
    numbers = [value for value in rows[0] if _NUMBER.fullmatch(value)]
    if not any(ch.isalpha() for ch in rows[0][0]) or len(set(numbers)) != len(numbers):
        return None  # a data row such as "9 | 7 | 5" or "Speed: | 0 | PWM: | 0"
    own = [index for row in cells for members in row for index in members]
    first, last = min(own), max(own)
    stretch = [spans[first]["byte_range"][0], spans[last]["byte_range"][1]] if last - first + 1 == len(own) else None
    heights = [[_centre(spans[index]["box"])[1] for members in row for index in members] for row in cells]
    return {"rows": rows, "box": list(box), "spans": ranges, "stretch": stretch,
            "middles": [(min(row), max(row)) for row in heights]}


def _labels(rows):
    """Label contrast in both the key column and a value column: a letter-bearing, non-numeric first-row cell
    over numbers in every body row. A continued key or a missing-value marker carries no letter."""
    def label(j):
        head = rows[0][j]
        return (any(ch.isalpha() for ch in head) and not _NUMBER.fullmatch(head)
                and all(_NUMBER.fullmatch(r[j]) for r in rows[1:]))
    return label(0) and any(label(j) for j in range(1, len(rows[0])))


def _item_box(item, frame):
    left, top = frame[0], frame[3]
    return [left + item.x, top - item.y - item.height, left + item.x + item.width, top - item.y]


def _cell_box(cell, frame):
    b = cell.bbox
    return None if b is None else _item_box(b, frame)


def _block_box(block, frame):
    return None if block.bbox is None else _item_box(block.bbox, frame)


def _centre(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def _inside(point, b):
    return b[0] <= point[0] <= b[2] and b[1] <= point[1] <= b[3]


def _contains(outer, inner):
    return (outer[0] - _SLACK <= inner[0] and inner[2] <= outer[2] + _SLACK
            and outer[1] - _SLACK <= inner[1] and inner[3] <= outer[3] + _SLACK)


def _overlaps(a, b):
    return a is not None and b is not None and a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
