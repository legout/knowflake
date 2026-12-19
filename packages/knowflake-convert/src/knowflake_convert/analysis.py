"""Opt-in layout analysis: measured regions per physical page beside the unchanged strict inspection.

Plan 0004 step 1: physical page layout only. Heading candidates, the package export and the CLI arrive in step 2.
"""

import ctypes
import math

import pypdfium2
import pypdfium2.raw as pdfium_c

from .inspection import _FORM_DEPTH, InspectionError, _inspect_bytes, _read_snapshot

_RULE_THICKNESS = 2  # thin path bounds of the probe, in PDF units
_RULE_WIDTH = 0.08  # minimum horizontal rule length, fraction of page width
_RULE_HEIGHT = 0.03  # minimum vertical rule length, fraction of page height


def analyze_pdf(path):
    """Analyse a local PDF; return a JSON-compatible report with the nested strict inspection."""
    data = _read_snapshot(path)
    try:
        inspection = _inspect_bytes(data)
        document = pypdfium2.PdfDocument(data)  # same snapshot; _inspect_bytes already rejected unusable input
        try:
            pages = [_analyze_page(document, index) for index in range(inspection["page_count"])]
        finally:
            document.close()
    except InspectionError:
        raise
    except Exception:
        raise InspectionError("inspection_failed") from None
    issues = set(inspection["issues"])
    if any(page["status"] != "analyzed" for page in pages):
        issues.add("layout_incomplete")
    return {
        "schema_version": 1,
        "kind": "pdf_analysis",
        "status": "partial" if inspection["status"] != "ok" or "layout_incomplete" in issues else "ok",
        "inspection": inspection,
        "pages": pages,
        "issues": sorted(issues),
    }


def _analyze_page(document, index):
    slot = {"pdf_page": index + 1, "status": "failed", "page_box": None, "regions": [],
            "coverage": dict.fromkeys(("image", "text", "overlap")), "issues": ["page_failed"]}
    try:
        page = document.get_page(index)
    except Exception:
        return slot
    try:
        issues = set()
        page_box = _page_box(document, index, page)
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
            rules = _objects(page, page_box, images, issues)
            tables = _tables(rules, page_box)
            _widgets(page, page_box, widgets, issues)
            regions = ([("text", box, {"source": "native_text"}) for box in texts]
                       + [("image", box, {"source": "image_object"}) for box in images]
                       + [("widget", box, {"source": "form_widget"}) for box in widgets]
                       + tables)
            regions.sort(key=lambda r: (-r[1][3], r[1][0], -r[1][1], r[1][2], r[0]))  # stable: ties keep discovery order
            slot["regions"] = [{"kind": kind, "box": list(box), "evidence": evidence} for kind, box, evidence in regions]
            slot["coverage"] = _coverage(images, texts, page_box,
                                         "image_incomplete" not in issues, "text_incomplete" not in issues)
    finally:
        page.close()
    slot["issues"] = sorted(issues)
    slot["status"] = "partial" if issues else "analyzed"
    return slot


def _page_box(document, index, page):
    """Effective crop ∩ media box in unrotated canvas units, or None when unsafe."""
    try:
        # PDFium silently swaps an empty crop for the media box and an empty media box for Letter.
        for explicit in _declared_boxes(document, index, page):
            if explicit is not None and not _positive(explicit):
                return None
        left, bottom, right, top = page.get_bbox()
    except Exception:
        return None
    if not _positive((left, bottom, right, top)) or right <= left or top <= bottom:
        return None
    return (left, bottom, right, top)


def _declared_boxes(document, index, page):
    """Media and crop boxes as declared, including ones inherited from the page tree.

    PDFium's box getters read only the page dictionary; page import copies inherited boxes onto the
    copy, so a box missing locally is read from a disposable one-page import.
    """
    boxes = (page.get_mediabox(fallback_ok=False), page.get_cropbox(fallback_ok=False))
    if None not in boxes:
        return boxes
    scratch = pypdfium2.PdfDocument.new()
    try:
        scratch.import_pages(document, [index])
        copy = scratch.get_page(0)
        try:
            return copy.get_mediabox(fallback_ok=False), copy.get_cropbox(fallback_ok=False)
        finally:
            copy.close()
    finally:
        scratch.close()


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
    """Collect clipped image placements into ``images`` and return rule centre lines."""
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
    """Container-space endpoints of a straight zero-width stroked path, else None.

    PDFium pads hairline bounds by 0.5 in float32, so they are rebuilt from the unpadded segment points.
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
        if kind == pdfium_c.FPDF_SEGMENT_BEZIERTO:
            return None  # curves keep the padded bounds; only straight hairlines are rule evidence
        if kind not in (pdfium_c.FPDF_SEGMENT_LINETO, pdfium_c.FPDF_SEGMENT_MOVETO) or not pdfium_c.FPDFPathSegment_GetPoint(segment, x, y):
            raise pypdfium2.PdfiumError("Failed to read path segment.")
        points.append((x.value, y.value))
    return _transform(points, obj.get_matrix().get())


def _rule(box, page_box):
    """A thin path as a clipped centre line: ('h', y, x0, x1) or ('v', x, y0, y1)."""
    left, bottom, right, top = box
    width, height = right - left, top - bottom
    if min(width, height) > _RULE_THICKNESS:
        return None
    if width >= height:
        y = (bottom + top) / 2
        x0, x1 = max(left, page_box[0]), min(right, page_box[2])
        if page_box[1] <= y <= page_box[3] and x1 - x0 >= _RULE_WIDTH * (page_box[2] - page_box[0]):
            return ("h", y, x0, x1)
    else:
        x = (left + right) / 2
        y0, y1 = max(bottom, page_box[1]), min(top, page_box[3])
        if page_box[0] <= x <= page_box[2] and y1 - y0 >= _RULE_HEIGHT * (page_box[3] - page_box[1]):
            return ("v", x, y0, y1)
    return None


def _tables(rules, page_box):
    """Connected groups of intersecting rules with ≥4 distinct horizontal and ≥2 vertical positions."""
    parent = list(range(len(rules)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, h in enumerate(rules):
        if h[0] != "h":
            continue
        for j, v in enumerate(rules):
            if v[0] == "v" and v[2] <= h[1] <= v[3] and h[2] <= v[1] <= h[3]:  # endpoints count
                parent[root(i)] = root(j)
    groups = {}
    for i in range(len(rules)):
        groups.setdefault(root(i), []).append(rules[i])
    tables = []
    for group in groups.values():  # dict order follows first discovery
        horizontal = {r[1] for r in group if r[0] == "h"}
        vertical = {r[1] for r in group if r[0] == "v"}
        if len(horizontal) < 4 or len(vertical) < 2:
            continue
        xs = [x for r in group for x in ((r[2], r[3]) if r[0] == "h" else (r[1],))]
        ys = [y for r in group for y in ((r[1],) if r[0] == "h" else (r[2], r[3]))]
        box = _clip((min(xs), min(ys), max(xs), max(ys)), page_box)
        if box is not None:
            tables.append(("table_candidate", box, {"horizontal": len(horizontal), "vertical": len(vertical)}))
    return tables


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
