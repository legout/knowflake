"""Visible image content of a page: local CPU OCR and requested PNG crops (Spec 0006 C3-C5, Plan step 5).

Everything here works on one PDFium rendering of the page, so OCR and crops see what a reader sees, never
hidden source image data. RapidOCR loads lazily, only when the first visible region needs it, from the models
in its installed wheel; the loaded engine serves the whole conversion. A line recognized over native text is
dropped only when it reads the same; any difference is kept and reported. A letter or digit read into a flat
solid shape that cannot be one is no text; the shape itself stays a figure or a reported omission.
"""

import ctypes
import io
import logging
import math
import os
import unicodedata
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace

import pypdfium2
import pypdfium2.raw as pdfium_c

from .geometry import _clip, _enclose, _to_page, _transform, _union
from .inspection import _FORM_DEPTH, InspectionError, _checkpoint
from .tables import _centre, _inside, _overlaps

_SCALE = 4  # pixels per PDF unit (288 dpi)
_MAX_SIDE = 5000  # pixels; larger pages render at a lower scale so one page raster stays bounded
_MIN_TEXT = 3  # PDF units; a thinner region cannot hold readable text
_MIN_SCORE = 0.5  # RapidOCR's own default text score
_FLAT = 8  # of 255 per channel; pixels this close count as one shade, but only equal ones prove nothing is there
_CONVEX = 0.95  # filled share of the convex hull; letters and digits other than a plain I or l stay below 0.8
_BAR = 3  # length to thickness; a plain I or l is slimmer even in bold type (3.8 and up)
_DASH = 2  # length to thickness; even a bold hyphen is slimmer (2.1 and up)
_MODELS = {"Det": "PP-OCRv6_det_small.onnx", "Cls": "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
           "Rec": "PP-OCRv6_rec_small.onnx"}
_DASHES = str.maketrans("\u2010\u2011\u2012\u2013\u2212", "-----")


class Recognizer:
    def __init__(self):
        self.ocr = None

    @property
    def engine(self):
        """Report entry once RapidOCR has been used, else None."""
        if self.ocr is None:
            return None
        return {"name": "rapidocr", "version": version("rapidocr"), "backend": "onnxruntime",
                "backend_version": version("onnxruntime"), "models": list(_MODELS.values())}

    def _load(self):
        os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")  # importing onnxruntime would try the network
        try:
            import rapidocr
        except ImportError:
            raise InspectionError("cpu_unavailable") from None
        models = {part: Path(rapidocr.__file__).parent / "models" / name for part, name in _MODELS.items()}
        if not all(path.is_file() for path in models.values()):
            raise InspectionError("ocr_unavailable")
        try:
            # Explicit paths: with its defaults RapidOCR downloads a missing or altered model.
            ocr = rapidocr.RapidOCR(params={
                "Global.log_level": "critical", "Global.text_score": 0.0,
                **{f"{part}.model_path": str(path) for part, path in models.items()}})
        except Exception:
            raise InspectionError("ocr_unavailable") from None
        self.ocr = ocr
        return ocr

    def read(self, pixels):
        """([(text, score, pixel box)], unread) for a BGR array; ``unread`` when text was found but not read."""
        _checkpoint()
        ocr = self.ocr or self._load()
        from rapidocr.inference_engine.onnxruntime import ONNXRuntimeError
        try:
            result = ocr(pixels)
        except ONNXRuntimeError:
            logging.getLogger("knowflake_convert").debug("conversion_failed", exc_info=True)
            raise InspectionError("conversion_failed") from None
        except Exception:  # its models load on first use
            raise InspectionError("ocr_unavailable") from None
        boxes, texts, scores = (getattr(result, name, None) for name in ("boxes", "txts", "scores"))
        if boxes is None or texts is None or scores is None:
            return [], boxes is not None
        return [(" ".join(text.split()), score, _enclose([(float(x), float(y)) for x, y in box]))
                for box, text, score in zip(boxes, texts, scores, strict=True)], False


def no_visuals():
    return SimpleNamespace(figures=[], texts=[], issues=set(), ran=False)


def read_visuals(document, index, native, recognizer, keep):
    """Visible image content of physical page ``index``: ``figures`` [(box, whole page?, PNG bytes or None)] top-down,
    recognized ``texts`` [(lines, box)] not already present as native text, and ``issues``. A page without native
    text, or whose images cannot be located, is read as a whole. PNGs are made only with ``keep``."""
    found = no_visuals()
    page_box = tuple(native.page_box)
    page = document.get_page(index)
    try:
        images, separable, complete = _image_boxes(page, page_box)
        blank = not native.text.strip()
        if not complete:
            found.issues.add("unknown_observation")
        whole = blank or not complete
        areas = [page_box] if whole else _clusters(images)
        if not areas:
            return found
        shown = images if images and complete and (separable or not blank) else [page_box]
        scale = min(_SCALE, _MAX_SIDE / max(page.get_size()))
        try:
            bitmap = page.render(scale=scale)
            try:
                raster, place = bitmap.to_numpy().copy(), bitmap.get_posconv(page)
            finally:
                bitmap.close()
        except ImportError:
            raise InspectionError("cpu_unavailable") from None
        for box in sorted(shown, key=lambda b: (-b[3], b[0])):
            found.figures.append((list(box), box == page_box and shown is not images,
                                  _png(_crop(raster, place, box)[0]) if keep else None))
        spans = [s for s in native.spans if s["box"] is not None]
        for area in areas:
            _read_area(area, raster, place, native.text, spans, recognizer, found)
    finally:
        page.close()
    return found


def _read_area(area, raster, place, text, spans, recognizer, found):
    if min(area[2] - area[0], area[3] - area[1]) < _MIN_TEXT:
        return
    # Whole native words at the area's edge: a cut word would misread as a conflict.
    pixels, (left, top) = _crop(raster, place, _union([area, *(s["box"] for s in spans if _overlaps(s["box"], area))]))
    lines, unread = recognizer.read(pixels)
    found.ran = True
    uncertain, kept = unread, []
    only = _solid(pixels) if lines else None  # one shape is all there is, even where a line's box cuts it
    for value, score, (x0, y0, x1, y1) in lines:
        box = _enclose([place.to_page(round(left + x), round(top + y)) for x, y in ((x0, y0), (x1, y1))])
        if not _inside(_centre(box), area) or not value:
            continue
        if any(c.isalnum() for c in value):
            solid = only or _solid(pixels[max(int(y0), 0):int(y1) + 1, max(int(x0), 0):int(x1) + 1])
            if solid and solid < (_BAR if score >= _MIN_SCORE else _DASH):
                continue  # visibly neither a letter nor a digit
            uncertain |= solid is not None  # a slim bar or faint ink may be real text: kept, but reported
        if score < _MIN_SCORE:
            uncertain = True
            continue
        under = _native_under(box, text, spans)
        if _canonical(under) == _canonical(value):
            continue  # the same content at the same place
        if under:
            found.issues.add("ocr_native_conflict")
        kept.append((value, box, (x0, y0, x1, y1)))
    if uncertain:
        found.issues.add("ocr_uncertain")
    if any(_side_by_side(a[2], b[2]) for i, a in enumerate(kept) for b in kept[i + 1:]):
        found.issues.add("ocr_layout_unresolved")  # columns or table cells: no association is claimed
    if kept:
        box = _clip(_union([b for _, b, _ in kept]), area)
        found.texts.append(([value for value, _, _ in kept], None if box is None else list(box)))


def _solid(pixels):
    """Length to thickness of the one flat, convex, hole-free shape that is all ``pixels`` show on a plain
    ground (1 when all are equal); infinite when fainter differences leave room for a label, None when anything
    else is visible or it cannot be told."""
    import cv2  # RapidOCR's own image library
    if not pixels.size:
        return None
    ground = [int(v) for v in pixels[0, 0]]
    ink = cv2.bitwise_not(cv2.inRange(pixels, tuple(v - _FLAT for v in ground), tuple(v + _FLAT for v in ground)))
    if ink[0].any() or ink[-1].any() or ink[:, 0].any() or ink[:, -1].any():
        return None  # cut off, or no plain ground
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))  # spans the smoothed edge
    faint = ((pixels != pixels[0, 0]).any(axis=2) & (cv2.dilate(ink, kernel) == 0)).any()
    if not ink.any():
        return math.inf if faint else 1
    outlines, _ = cv2.findContours(ink, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    inner = pixels[cv2.erode(ink, kernel) > 0]
    if len(outlines) != 1 or not len(inner) or (inner.max(axis=0) - inner.min(axis=0)).max() > _FLAT:
        return None
    if cv2.contourArea(outlines[0]) < _CONVEX * cv2.contourArea(cv2.convexHull(outlines[0])):
        return None
    if faint or (inner != inner[0]).any():
        return math.inf
    sides = cv2.minAreaRect(outlines[0])[1]
    return (max(sides) + 1) / (min(sides) + 1)


def _image_boxes(page, page_box):
    """(visible image placements clipped to page and clip paths, nothing but images and text is drawn?, complete?)."""
    boxes, separable, complete = [], True, True
    try:
        for obj in page.get_objects(max_depth=_FORM_DEPTH):
            if obj.type == pdfium_c.FPDF_PAGEOBJ_IMAGE:
                corners = _transform([(0, 0), (1, 0), (0, 1), (1, 1)], obj.get_matrix().get())
                box, holder = _clip(_enclose(_to_page(corners, obj)), page_box), obj
                while box is not None and holder is not None:  # its own clip, then each enclosing form's
                    for clip in _clip_boxes(holder):
                        box = box and _clip(box, clip)
                    holder = holder.container
                if box is not None:
                    boxes.append(box)
            elif obj.type == pdfium_c.FPDF_PAGEOBJ_FORM:
                if obj.level >= _FORM_DEPTH - 1 and pdfium_c.FPDFFormObj_CountObjects(obj) != 0:
                    complete = False  # deeper content stays unseen
            elif obj.type != pdfium_c.FPDF_PAGEOBJ_TEXT:
                separable = False
    except Exception:
        complete = False
    return boxes, separable, complete


def _clip_boxes(obj):
    """Page-space bounds of each clip path on ``obj``; a non-rectangular clip keeps its bounding box."""
    clip, boxes = pdfium_c.FPDFPageObj_GetClipPath(obj), []
    x, y = ctypes.c_float(), ctypes.c_float()
    for i in range(max(pdfium_c.FPDFClipPath_CountPaths(clip), 0) if clip else 0):
        points = []
        for k in range(pdfium_c.FPDFClipPath_CountPathSegments(clip, i)):
            if not pdfium_c.FPDFPathSegment_GetPoint(pdfium_c.FPDFClipPath_GetPathSegment(clip, i, k), x, y):
                raise pypdfium2.PdfiumError("Failed to read clip path.")
            points.append((x.value, y.value))
        if points:
            boxes.append(_enclose(_to_page(points, obj)))
    return boxes


def _clusters(boxes):
    """Boxes merged while they touch: a scan stored in strips is read as one area."""
    clusters = []
    for box in boxes:
        while touching := [c for c in clusters if c[0] <= box[2] and box[0] <= c[2] and c[1] <= box[3] and box[1] <= c[3]]:
            clusters = [c for c in clusters if c not in touching]
            box = _union([box, *touching])
        clusters.append(box)
    return sorted(clusters, key=lambda b: (-b[3], b[0]))


def _crop(raster, place, box):
    """(pixels of the PDF ``box``, its top-left pixel) in the displayed page orientation; at least one pixel."""
    (x0, x1), (y0, y1) = (sorted(v) for v in zip(place.to_bitmap(box[0], box[1]), place.to_bitmap(box[2], box[3]),
                                                strict=True))
    height, width = raster.shape[:2]
    x0, y0 = min(max(x0, 0), width - 1), min(max(y0, 0), height - 1)
    return raster[y0:max(y1, y0 + 1), x0:max(x1, x0 + 1)].copy(), (x0, y0)


def _png(pixels):
    try:
        from PIL import Image
    except ImportError:
        raise InspectionError("cpu_unavailable") from None
    out = io.BytesIO()
    Image.fromarray(pixels[:, :, ::-1].copy()).save(out, format="PNG")
    return out.getvalue()


def _native_under(box, text, spans):
    """Native text whose spans lie on the recognized line, left to right; empty when there is none."""
    raw, hits = text.encode("utf-8"), []
    for s in spans:
        b = s["box"]
        overlap = min(b[3], box[3]) - max(b[1], box[1])
        if box[0] <= (b[0] + b[2]) / 2 <= box[2] and overlap >= min(b[3] - b[1], box[3] - box[1]) / 2:
            hits.append((b[0], raw[slice(*s["byte_range"])].decode("utf-8")))
    return " ".join(value for _, value in sorted(hits))


def _canonical(text):
    """Text without whitespace, width, ligature and dash variants; superscripts stay distinct from digits."""
    return "".join(c if unicodedata.decomposition(c).startswith(("<super>", "<sub>", "<fraction>"))
                   else unicodedata.normalize("NFKC", c)
                   for c in unicodedata.normalize("NFC", text) if not c.isspace()).translate(_DASHES)


def _side_by_side(a, b):
    """Two pixel boxes on one line without horizontal overlap."""
    return ((a[2] <= b[0] or b[2] <= a[0])
            and min(a[3], b[3]) - max(a[1], b[1]) > min(a[3] - a[1], b[3] - b[1]) / 2)
