"""Opt-in layout analysis: measured regions per physical page and supplementary heading evidence
beside the unchanged strict inspection (Spec 0004)."""

import contextlib
import ctypes
import math
import re
from collections import Counter

import pypdfium2
import pypdfium2.raw as pdfium_c

from .inspection import (
    _FORM_DEPTH,
    _SAME_LINE,
    InspectionError,
    _inspect_bytes,
    _read_snapshot,
    _words,
)

_RULE_THICKNESS = 2  # thin path bounds of the probe, in PDF units
_RULE_WIDTH = 0.08  # minimum horizontal rule length, fraction of page width
_RULE_HEIGHT = 0.03  # minimum vertical rule length, fraction of page height
_MARGIN = 0.10  # top and bottom page fraction checked for repeated running lines
_NUMBERED = re.compile(r"(\d+(?:\.\d+)*)\.?(?:\s|$)")  # leading decimal section number
_PREFIXED = re.compile(r"(\d+(?:\.\d+)*)\.?\s+(.*)")  # printed number before a title


def analyze_pdf(path):
    """Analyse a local PDF; return a JSON-compatible report with the nested strict inspection."""
    data = _read_snapshot(path)
    try:
        evidence = {}
        inspection = _inspect_bytes(data, evidence)
        eligible = _eligible(inspection["outline"], evidence["bookmarks"])
        # compact heading evidence, only when a heading comparison needs it
        headings = _HeadingEvidence(inspection["outline"], evidence["bookmarks"], eligible) if eligible else None
        document = pypdfium2.PdfDocument(data)  # same snapshot; _inspect_bytes already rejected unusable input
        try:
            pages = [_analyze_page(document, index, headings) for index in range(inspection["page_count"])]
        finally:
            document.close()
        issues = set(inspection["issues"])
        candidates = _candidates(inspection["outline"], evidence["bookmarks"], eligible, headings,
                                 inspection["page_count"], issues)
    except InspectionError:
        raise
    except Exception:
        raise InspectionError("inspection_failed") from None
    if any(page["status"] != "analyzed" for page in pages):
        issues.add("layout_incomplete")
    if "outline_incomplete" in issues:
        issues.add("heading_analysis_incomplete")
    return {
        "schema_version": 1,
        "kind": "pdf_analysis",
        "status": "partial" if issues else "ok",
        "inspection": inspection,
        "pages": pages,
        "heading_candidates": candidates,
        "issues": sorted(issues),
    }


def _eligible(outline, bookmarks):
    """Indexes of unresolved bookmarks with a unique, positioned local target (L4)."""
    targets = [(b["page"], b["y"]) for b in bookmarks]
    return {i for i, (entry, b) in enumerate(zip(outline, bookmarks, strict=True))
            if entry["reason"] in ("text_mismatch", "ambiguous") and b["page"] is not None and b["y"] is not None
            and targets.count((b["page"], b["y"])) == 1}


class _HeadingEvidence:
    """Compact heading evidence gathered one page at a time; decoded characters are never kept past ``add``.

    Holds only the page boxes of read pages, which (text, margin zone) lines occur on how many pages, and the
    band match of each eligible bookmark on its target page."""

    def __init__(self, outline, bookmarks, eligible):
        self.wanted = {}  # target page index -> [(bookmark index, title, y)]
        for i in sorted(eligible):
            self.wanted.setdefault(bookmarks[i]["page"], []).append((i, outline[i]["title"], bookmarks[i]["y"]))
        self.boxes, self.margins, self.matches, self.own = {}, Counter(), {}, {}

    def add(self, index, page_box, chars):
        margins = {(line["text"], zone) for line in _group(chars) if (zone := _zone(line, page_box))}
        matches = {i: _match(title, y, page_box, chars) for i, title, y in self.wanted.get(index, ())}
        self.boxes[index] = page_box  # committed only once the whole page was evaluated
        self.margins.update(margins)
        self.matches.update(matches)
        if index in self.wanted:
            self.own[index] = margins


def _candidates(outline, bookmarks, eligible, evidence, page_count, issues):
    """At most one candidate per eligible bookmark, in traversal order; never rewrites the strict result."""
    numbers = {}  # outline position -> known section number (strict numbered heading or candidate)
    parents, result = [], []
    for i, (entry, b) in enumerate(zip(outline, bookmarks, strict=True)):
        del parents[b["depth"] - 1:]
        parent = parents[-1] if parents else None
        parents.append(i)
        if entry["support"] == "corroborated":
            if found := _NUMBERED.match(_words(entry["title"])):
                numbers[i] = found.group(1)
            continue
        if i not in eligible:
            continue
        if b["page"] not in evidence.boxes:  # the target itself cannot be checked: omit, never guess
            issues.add("heading_analysis_incomplete")
            continue
        page_box = evidence.boxes[b["page"]]
        found = evidence.matches[i]
        if found is None:
            continue
        span, kind, number, others = found
        conflicts = set()
        if others:
            conflicts.add("additional_lines")
        check = "unknown"
        if number is not None and parent in numbers:
            check = "agrees" if number.rpartition(".")[0] == numbers[parent] else "conflicts"
            if check == "conflicts":
                conflicts.add("parent_conflict")
        margin = _margin_check(span[0], b["page"], evidence, page_count)
        if margin:
            conflicts.add(margin)
            if margin == "margin_unchecked":
                issues.add("heading_analysis_incomplete")
        box = _clip(_union([line["box"] for line in span]), page_box)
        if box is None:
            issues.add("heading_analysis_incomplete")
            continue
        if number is not None:
            numbers[i] = number
        result.append({"outline_index": i + 1, "pdf_page": b["page"] + 1, "box": list(box),
                       "line_count": len(span), "match": kind, "section_number": number,
                       "parent_check": check, "conflicts": sorted(conflicts)})
    return result


def _match(title, y, page_box, chars):
    """The unique whole match of the first one or two lines of the I4 band, or None to abstain."""
    low, high = max(page_box[1], y - 33), min(page_box[3], y + 8)
    band = _group(chars, lambda base: low <= base <= high)  # I4 bounds on character origins, before grouping
    if any(line["uncertain"] for line in band) or any(a["base"] <= b["base"] for a, b in zip(band, band[1:], strict=False)):
        return None  # native order disagrees with top-down order: the first line is not known
    spans = [band[i:i + n] for n in (1, 2) for i in range(len(band) - n + 1)]
    matches = [(span, found) for span in spans if (found := _compare(title, " ".join(line["text"] for line in span)))]
    if len(matches) != 1 or matches[0][0][0] is not band[0]:
        return None  # nothing, a later-only match or competing spans
    span, (kind, number) = matches[0]
    return span, kind, number, len(band) > len(span)


def _compare(title, text):
    title = _words(title)
    if text == title:
        found = _NUMBERED.match(text)
        return "exact", found.group(1) if found else None
    found = _PREFIXED.fullmatch(text)
    if found and found.group(2) == title and not _NUMBERED.match(title):
        return "printed_prefix", found.group(1)
    return None


def _margin_check(line, index, evidence, page_count):
    """'repeated_margin', 'margin_unchecked' or None for the first matched line (L4 step 4)."""
    zone = _zone(line, evidence.boxes[index])
    if zone is None:
        return None
    key = (line["text"], zone)
    if evidence.margins[key] - (key in evidence.own[index]) > 0:  # on another page
        return "repeated_margin"
    return None if len(evidence.boxes) == page_count else "margin_unchecked"


def _zone(line, page_box):
    band = _MARGIN * (page_box[3] - page_box[1])
    if line["base"] >= page_box[3] - band:
        return "top"
    if line["base"] <= page_box[1] + band:
        return "bottom"
    return None


def _union(boxes):
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def _native_chars(textpage, page_box):
    """Native-order (baseline, character, loose box) inside the page box; whitespace keeps its origin, no box."""
    x, y, rect = ctypes.c_double(), ctypes.c_double(), pdfium_c.FS_RECTF()
    chars = []
    for i in range(pdfium_c.FPDFText_CountChars(textpage)):
        char = chr(pdfium_c.FPDFText_GetUnicode(textpage, i))
        space = char.isspace()
        if not (pdfium_c.FPDFText_GetCharOrigin(textpage, i, x, y)
                and (space or pdfium_c.FPDFText_GetLooseCharBox(textpage, i, rect))):
            raise pypdfium2.PdfiumError("Failed to get character position.")
        if not (page_box[0] <= x.value <= page_box[2] and page_box[1] <= y.value <= page_box[3]):
            continue
        if space:
            chars.append((y.value, " ", None))
            continue
        box = (rect.left, rect.bottom, rect.right, rect.top)
        if not all(math.isfinite(v) for v in box):
            raise ValueError("non-finite character box")
        chars.append((y.value, char, box))
    return chars


def _group(chars, keep=lambda base: True):
    """Whitespace-normalized native lines of the kept characters in native order: text, baseline, loose box
    and order certainty."""
    segments = []  # [baseline, characters, boxes]
    for base, char, box in chars:
        if not keep(base):
            continue
        if box is None:  # whitespace only separates kept characters
            if segments:
                segments[-1][1].append(" ")
        elif segments and abs(base - segments[-1][0]) <= _SAME_LINE:
            segments[-1][1].append(char)
            segments[-1][2].append(box)
        else:
            segments.append([base, [char], [box]])
    lines = []
    for base, chars, boxes in segments:
        same = [line for line in lines if abs(line["base"] - base) <= _SAME_LINE]
        if same:  # one baseline split by other text in native order: its line order is uncertain
            same[0]["uncertain"] = True
            same[0]["text"] = _words(same[0]["text"] + " " + "".join(chars))
            same[0]["box"] = _union([same[0]["box"], *boxes])
        else:
            lines.append({"base": base, "text": _words("".join(chars)), "box": _union(boxes), "uncertain": False})
    return lines


def _analyze_page(document, index, headings=None):
    slot = {"pdf_page": index + 1, "status": "failed", "page_box": None, "regions": [], "rule_hints": [],
            "coverage": dict.fromkeys(("image", "text", "overlap")), "issues": ["page_failed"]}
    try:
        page = document.get_page(index)
    except Exception:
        return slot
    try:
        issues = set()
        page_box = _page_box(page)
        if page_box is None:
            issues.add("geometry_unavailable")
        else:
            slot["page_box"] = list(page_box)
            texts, images, widgets = [], [], []
            try:
                textpage = page.get_textpage()
                for i in range(pdfium_c.FPDFText_CountRects(textpage, 0, -1)):
                    _keep(texts, _clip(textpage.get_rect(i), page_box))
            except Exception:
                issues.add("text_incomplete")
            else:
                if headings is not None:
                    # heading evidence only: a missing page leaves comparisons incomplete, not the layout partial
                    with contextlib.suppress(Exception):
                        headings.add(index, page_box, _native_chars(textpage, page_box))
            rules = _objects(page, page_box, images, issues)
            _widgets(page, page_box, widgets, issues)
            regions = ([("text", box, {"source": "native_text"}) for box in texts]
                       + [("image", box, {"source": "image_object"}) for box in images]
                       + [("widget", box, {"source": "form_widget"}) for box in widgets])
            regions.sort(key=lambda r: (-r[1][3], r[1][0], -r[1][1], r[1][2], r[0]))  # stable: ties keep discovery order
            slot["regions"] = [{"kind": kind, "box": list(box), "evidence": evidence} for kind, box, evidence in regions]
            rules.sort(key=lambda r: (r[0] != "horizontal", r[1], r[2], r[3]))
            slot["rule_hints"] = [{"axis": axis, "position": position, "start": start, "end": end}
                                  for axis, position, start, end in rules]
            slot["coverage"] = _coverage(images, texts, page_box,
                                         "image_incomplete" not in issues, "text_incomplete" not in issues)
    finally:
        page.close()
    slot["issues"] = sorted(issues)
    slot["status"] = "partial" if issues else "analyzed"
    return slot


def _page_box(page):
    """Effective crop ∩ media box in unrotated canvas units, or None when unsafe."""
    try:
        # PDFium silently swaps an empty crop for the media box and an empty media box for Letter.
        # Local declarations are validated; inherited or absent ones yield PDFium's effective box (Spec 0004 R2).
        for local in (page.get_mediabox(fallback_ok=False), page.get_cropbox(fallback_ok=False)):
            if local is not None and not _positive(local):
                return None
        left, bottom, right, top = page.get_bbox()
    except Exception:
        return None
    if not _positive((left, bottom, right, top)) or right <= left or top <= bottom:
        return None
    return (left, bottom, right, top)


def _positive(box):
    """Finite with nonzero width and height in either corner order."""
    return all(math.isfinite(v) for v in box) and box[0] != box[2] and box[1] != box[3]


def _clip(box, page_box):
    left, bottom, right, top = (max(box[0], page_box[0]), max(box[1], page_box[1]),
                                min(box[2], page_box[2]), min(box[3], page_box[3]))
    return (left, bottom, right, top) if right > left and top > bottom else None


def _keep(boxes, box):
    if box is not None:
        boxes.append(box)


def _transform(points, matrix):
    a, b, c, d, e, f = matrix
    return [(a * x + c * y + e, b * x + d * y + f) for x, y in points]


def _enclose(points):
    xs, ys = [x for x, _ in points], [y for _, y in points]
    box = (min(xs), min(ys), max(xs), max(ys))
    if not all(math.isfinite(v) for v in box):
        raise ValueError("non-finite placement")
    return box


def _to_page(points, obj):
    """Map points in obj's container space through every enclosing form transform."""
    form = obj.container
    while form is not None:
        points = _transform(points, form.get_matrix().get())
        form = form.container
    return points


def _objects(page, page_box, images, issues):
    """Collect clipped image placements into ``images`` and return one rule centre line per qualifying path placement."""
    rules = []
    try:
        for obj in page.get_objects(max_depth=_FORM_DEPTH):
            kind = obj.type
            if kind == pdfium_c.FPDF_PAGEOBJ_IMAGE:
                try:  # the unit square through the image's own matrix: the exact placement, not a bounds-of-bounds
                    corners = _transform([(0, 0), (1, 0), (0, 1), (1, 1)], obj.get_matrix().get())
                    _keep(images, _clip(_enclose(_to_page(corners, obj)), page_box))
                except Exception:
                    issues.add("image_incomplete")
            elif kind == pdfium_c.FPDF_PAGEOBJ_PATH:
                try:
                    left, bottom, right, top = obj.get_bounds()
                    points = _hairline_points(obj) or [(left, bottom), (right, bottom), (left, top), (right, top)]
                    box = _enclose(_to_page(points, obj))
                except Exception:
                    issues.add("rules_incomplete")
                else:
                    _keep(rules, _rule(box, page_box))
            elif kind == pdfium_c.FPDF_PAGEOBJ_FORM and obj.level >= _FORM_DEPTH - 1 and pdfium_c.FPDFFormObj_CountObjects(obj) != 0:
                issues.update(("image_incomplete", "rules_incomplete"))  # deeper content stays unseen; siblings still count
    except Exception:
        issues.update(("image_incomplete", "rules_incomplete"))
    return rules


def _hairline_points(obj):
    """Container-space segment and control points of a zero-width stroked path, else None.

    PDFium pads hairline bounds by 0.5 in float32, so they are rebuilt from the unpadded points,
    Bézier control points included as in PDFium's own path bounds.
    """
    fill, stroke, width = ctypes.c_int(), ctypes.c_int(), ctypes.c_float()
    if not (pdfium_c.FPDFPath_GetDrawMode(obj, fill, stroke) and pdfium_c.FPDFPageObj_GetStrokeWidth(obj, width)):
        raise pypdfium2.PdfiumError("Failed to read path stroke.")
    if not stroke.value or width.value != 0:
        return None
    count = pdfium_c.FPDFPath_CountSegments(obj)
    if count <= 0:
        raise pypdfium2.PdfiumError("Failed to read path segments.")
    points, x, y = [], ctypes.c_float(), ctypes.c_float()
    for i in range(count):
        segment = pdfium_c.FPDFPath_GetPathSegment(obj, i)
        kind = pdfium_c.FPDFPathSegment_GetType(segment) if segment else pdfium_c.FPDF_SEGMENT_UNKNOWN
        if kind not in (pdfium_c.FPDF_SEGMENT_LINETO, pdfium_c.FPDF_SEGMENT_MOVETO, pdfium_c.FPDF_SEGMENT_BEZIERTO) or not pdfium_c.FPDFPathSegment_GetPoint(segment, x, y):
            raise pypdfium2.PdfiumError("Failed to read path segment.")
        points.append((x.value, y.value))
    return _transform(points, obj.get_matrix().get())


def drawn_lines(page):
    """The ink of every drawn horizontal line as (left, right, bottom, top) and of every vertical one as (bottom, top,
    left, right): stroked segments, and filled shapes no thicker than a rule. Raises when a path cannot be read."""
    lines = [], []
    fill, stroke, width = ctypes.c_int(), ctypes.c_int(), ctypes.c_float()
    x, y = ctypes.c_float(), ctypes.c_float()
    for obj in page.get_objects(filter=(pdfium_c.FPDF_PAGEOBJ_PATH,), max_depth=_FORM_DEPTH):
        if not (pdfium_c.FPDFPath_GetDrawMode(obj, fill, stroke) and pdfium_c.FPDFPageObj_GetStrokeWidth(obj, width)):
            raise pypdfium2.PdfiumError("Failed to read path style.")
        shapes = []  # points of each subpath, closed ones ending where they start
        for i in range(pdfium_c.FPDFPath_CountSegments(obj)):
            segment = pdfium_c.FPDFPath_GetPathSegment(obj, i)
            if not segment or not pdfium_c.FPDFPathSegment_GetPoint(segment, x, y):
                raise pypdfium2.PdfiumError("Failed to read path segment.")
            if not shapes or pdfium_c.FPDFPathSegment_GetType(segment) == pdfium_c.FPDF_SEGMENT_MOVETO:
                shapes.append([])
            shapes[-1].append((x.value, y.value))
            if pdfium_c.FPDFPathSegment_GetClose(segment):
                shapes[-1].append(shapes[-1][0])
        matrix = obj.get_matrix().get()
        origin, *pen = _to_page(_transform([(0, 0), (width.value, 0), (0, width.value)], matrix), obj)
        shapes = [_to_page(_transform(shape, matrix), obj) for shape in shapes]
        for along, across in ((0, 1), (1, 0)):
            half = max(abs(point[across] - origin[across]) for point in pen) / 2
            for points in shapes:
                if fill.value:
                    box = _enclose(points)
                    if box[across + 2] - box[across] <= min(_RULE_THICKNESS, box[along + 2] - box[along]):
                        lines[along].append((box[along], box[along + 2], box[across], box[across + 2]))
                if stroke.value:
                    lines[along].extend(
                        (min(a[along], b[along]), max(a[along], b[along]),
                         min(a[across], b[across]) - half, max(a[across], b[across]) + half)
                        for a, b in zip(points, points[1:], strict=False)
                        if abs(a[across] - b[across]) <= _SAME_LINE < abs(a[along] - b[along]))
    return lines


def _rule(box, page_box):
    """A thin path as a clipped centre line: ('horizontal', y, x0, x1) or ('vertical', x, y0, y1).

    Plain comparisons on the measured values: no rounding, no tolerance (Spec 0004 R3).
    """
    left, bottom, right, top = box
    width, height = right - left, top - bottom
    if min(width, height) > _RULE_THICKNESS:
        return None
    if width >= height:
        y = (bottom + top) / 2
        x0, x1 = max(left, page_box[0]), min(right, page_box[2])
        if page_box[1] <= y <= page_box[3] and x1 - x0 >= _RULE_WIDTH * (page_box[2] - page_box[0]):
            return ("horizontal", y, x0, x1)
    else:
        x = (left + right) / 2
        y0, y1 = max(bottom, page_box[1]), min(top, page_box[3])
        if page_box[0] <= x <= page_box[2] and y1 - y0 >= _RULE_HEIGHT * (page_box[3] - page_box[1]):
            return ("vertical", x, y0, y1)
    return None


def _widgets(page, page_box, widgets, issues):
    try:
        count = pdfium_c.FPDFPage_GetAnnotCount(page)
        if count < 0:
            raise pypdfium2.PdfiumError("Failed to count annotations.")
    except Exception:
        issues.add("widgets_incomplete")
        return
    for i in range(count):
        annot = pdfium_c.FPDFPage_GetAnnot(page, i)
        if not annot:
            issues.add("widgets_incomplete")
            continue
        try:
            if pdfium_c.FPDFAnnot_GetSubtype(annot) != pdfium_c.FPDF_ANNOT_WIDGET:
                continue
            rect = pdfium_c.FS_RECTF()
            # PDFium reports success with an empty rectangle when /Rect is missing or null
            if (pdfium_c.FPDFAnnot_GetValueType(annot, b"Rect") in (pdfium_c.FPDF_OBJECT_UNKNOWN, pdfium_c.FPDF_OBJECT_NULLOBJ)
                    or not pdfium_c.FPDFAnnot_GetRect(annot, rect)):
                issues.add("widgets_incomplete")
                continue
            box = (min(rect.left, rect.right), min(rect.bottom, rect.top), max(rect.left, rect.right), max(rect.bottom, rect.top))
            if not all(math.isfinite(v) for v in box):
                issues.add("widgets_incomplete")
                continue
            _keep(widgets, _clip(box, page_box))
        finally:
            pdfium_c.FPDFPage_CloseAnnot(annot)


def _coverage(images, texts, page_box, images_known, texts_known):
    """Union areas of image and text boxes and of their intersection, as fractions of the page."""
    xs = sorted({x for box in images + texts for x in (box[0], box[2])})
    image = text = overlap = 0.0
    for x0, x1 in zip(xs, xs[1:], strict=False):
        a = _merge([(b[1], b[3]) for b in images if b[0] <= x0 and b[2] >= x1])
        t = _merge([(b[1], b[3]) for b in texts if b[0] <= x0 and b[2] >= x1])
        width = x1 - x0
        image += width * sum(hi - lo for lo, hi in a)
        text += width * sum(hi - lo for lo, hi in t)
        overlap += width * _intersection(a, t)
    area = (page_box[2] - page_box[0]) * (page_box[3] - page_box[1])
    image, text, overlap = (min(1.0, value / area) for value in (image, text, overlap))
    return {
        "image": image if images_known else None,
        "text": text if texts_known else None,
        "overlap": overlap if images_known and texts_known else None,
    }


def _intersection(a, b):
    """Total length shared by two sorted lists of disjoint intervals, in one linear walk."""
    total, i, j = 0.0, 0, 0
    while i < len(a) and j < len(b):
        total += max(0.0, min(a[i][1], b[j][1]) - max(a[i][0], b[j][0]))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return total


def _merge(intervals):
    merged = []
    for lo, hi in sorted(intervals):
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return merged
