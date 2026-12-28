"""Page geometry and heading-number helpers shared by extraction and conversion."""

import ctypes
import math
import re

import pypdfium2
import pypdfium2.raw as pdfium_c

from .inspection import _FORM_DEPTH, _SAME_LINE

_RULE_THICKNESS = 2  # thin path bounds of the probe, in PDF units
_MARGIN = 0.10  # top and bottom page fraction checked for repeated running lines
_NUMBERED = re.compile(r"(\d+(?:\.\d+)*)\.?(?:\s|$)")  # leading decimal section number
_PREFIXED = re.compile(r"(\d+(?:\.\d+)*)\.?\s+(.*)")  # printed number before a title


def _zone(line, page_box):
    band = _MARGIN * (page_box[3] - page_box[1])
    if line["base"] >= page_box[3] - band:
        return "top"
    if line["base"] <= page_box[1] + band:
        return "bottom"
    return None


def _union(boxes):
    """The box around all ``boxes``; None when there is none or one of them is unknown."""
    if not boxes or None in boxes:
        return None
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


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
