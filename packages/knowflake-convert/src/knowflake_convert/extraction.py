"""Opt-in native page text with compact provenance (Spec 0005 N1-N5)."""

import ctypes
import hashlib
import math
import struct
from importlib.metadata import version
from types import SimpleNamespace

import pypdfium2
import pypdfium2.raw as pdfium_c

from .geometry import _clip, _page_box
from .inspection import (
    InspectionError,
    _checkpoint,
    _open_document,
    _read_outline,
    _read_snapshot,
)

LINE_HYPHEN = "\x02"  # PDFium's one character for a hyphen and the line break after it


def extract_pdf(path, *, pages=None, characters=False):
    """Open one snapshot of a local PDF as a forward-only context yielding selected pages in physical order."""
    if not isinstance(characters, bool):
        raise ValueError("characters must be a boolean")
    if pages is not None:
        try:
            pages = iter(pages)  # consumed once, after the page count is known
        except TypeError:
            raise ValueError("pages must be an iterable of page numbers") from None
    return PdfExtraction(_read_snapshot(path), pages, characters)


class PdfExtraction:
    """Header attributes, then pages on iteration; ``summary`` is set only once iteration is exhausted."""

    schema_version = 1
    kind = "pdf_extraction"

    def __init__(self, data, pages, characters):
        self._data = data  # PDFium reads the snapshot in place; keep it alive while the document is open
        self._document = None
        try:
            self._document = _open_document(data)
            self.page_count = len(self._document)
        except InspectionError:
            self.close()
            raise
        except Exception:
            self.close()
            raise InspectionError("inspection_failed") from None
        except BaseException:
            self.close()
            raise
        try:
            self.selected_pages = self._select(pages)
        except BaseException:
            self.close()
            raise
        try:
            self.source_sha256 = hashlib.sha256(data).hexdigest()
            self.characters = characters
            self.extractor = {"name": "knowflake-convert", "version": version("knowflake-convert"),
                              "backend": "pypdfium2", "backend_version": version("pypdfium2"),
                              "pdfium_version": str(pypdfium2.PDFIUM_INFO.version)}
            bookmarks, outline_complete = _read_outline(self._document, self.page_count)
        except Exception:
            self.close()
            raise InspectionError("inspection_failed") from None
        except BaseException:
            self.close()
            raise
        self.outline = [{"title": b["title"], "depth": b["depth"],
                         "pdf_page": None if b["page"] is None else b["page"] + 1} for b in bookmarks]
        self.summary = None
        self._issues = set() if outline_complete else {"outline_incomplete"}
        self._counts = dict.fromkeys(("extracted", "partial", "failed", "no_native_text"), 0)
        self._next = 0

    def _select(self, pages):
        if pages is None:
            return list(range(1, self.page_count + 1))
        selected = set()
        for n in pages:  # each number is checked as it arrives, so an oversized range never expands
            if type(n) is not int or not 1 <= n <= self.page_count:
                raise ValueError(f"pages must be integers between 1 and {self.page_count}")
            selected.add(n)
        if not selected:
            raise ValueError("pages must be a nonempty iterable of page numbers")
        return sorted(selected)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()

    def __iter__(self):
        return self

    def __next__(self):
        if self._document is None:
            raise StopIteration
        if self._next == len(self.selected_pages):
            self._finish()
            raise StopIteration
        index = self.selected_pages[self._next] - 1
        self._next += 1
        try:
            page = extract_page(self._document, index, characters=self.characters)
        except Exception:
            self.close()  # no completion summary after a fatal interruption
            raise InspectionError("inspection_failed") from None
        self._counts[page.status] += 1
        self._counts["no_native_text"] += "no_native_text" in page.issues
        if page.status != "extracted":
            self._issues.add("page_incomplete")
        return page

    def _finish(self):
        self.close()
        self.summary = {
            "status": "partial" if self._issues else "ok",
            "selected_count": len(self.selected_pages),
            "extracted_count": self._counts["extracted"],
            "partial_count": self._counts["partial"],
            "failed_count": self._counts["failed"],
            "no_native_text_count": self._counts["no_native_text"],
            "issues": sorted(self._issues),
        }

    def close(self):
        """Release the document and snapshot; does not process remaining pages."""
        if self._document is not None:
            self._document.close()
            self._document = None
        self._data = None


def extract_page(document, index, *, characters=False):
    """Native text of physical page ``index`` (zero-based) of an open ``pypdfium2.PdfDocument``."""
    _checkpoint()  # every page loop of extraction and conversion comes through here
    page = SimpleNamespace(pdf_page=index + 1, page_label=None, page_box=None, rotation=None, status="failed",
                           text=None, spans=[], issues=[])
    if characters:
        page.characters = []
    issues = set()
    try:
        page.page_label = document.get_page_label(index) or None
    except Exception:
        issues.add("metadata_incomplete")
    try:
        pdf_page = document.get_page(index)
    except Exception:
        page.issues = sorted(issues | {"page_failed"})
        return page
    try:
        try:
            page.rotation = pdf_page.get_rotation()
        except Exception:
            issues.add("metadata_incomplete")
        page_box = _page_box(pdf_page)
        if page_box is None:
            issues.add("geometry_unavailable")
        else:
            page.page_box = list(page_box)
            _read_text(pdf_page, page_box, page, characters, issues)
    finally:
        pdf_page.close()
    page.issues = sorted(issues)
    if issues & {"page_failed", "geometry_unavailable", "text_unavailable"}:
        page.status = "failed"
    else:
        page.status = "partial" if issues - {"no_native_text"} else "extracted"
    return page


def _read_text(pdf_page, page_box, page, characters, issues):
    try:
        textpage = pdf_page.get_textpage()
    except Exception:
        issues.add("text_unavailable")
        return
    try:
        try:
            text = textpage.get_text_bounded(*page_box, errors="strict")
        except Exception:
            issues.add("text_unavailable")
            return
        page.text = text
        if text.isspace() or not text:
            issues.add("no_native_text")
        try:
            slots = _aligned_slots(textpage, page_box, text)
        except Exception:
            slots = [None] * len(text)
        records = [_measure(textpage, slot, char, page_box) for slot, char in zip(slots, text, strict=True)]
    finally:
        textpage.close()
    if any(box is None and not char.isspace() for char, (box, _) in zip(text, records, strict=True)):
        issues.add("position_incomplete")
    page.spans = _spans(text, records)
    if characters:
        page.characters = [{"byte_range": byte_range, "box": None if box is None else list(box)}
                           for byte_range, (box, _) in zip(_byte_ranges(text), records, strict=True)]


def _aligned_slots(textpage, page_box, text, spaces=None):
    """PDFium character slot behind each code point of the bounded text, or None where none is known.

    Replays PDFium's own bounded-text selection (CPDF_TextPage::GetTextByPredicate: tight box intersecting the
    float rectangle) slot by slot. If the replay does not reproduce the returned text exactly, no position is
    claimed rather than guessing an offset. ``spaces``, if given, receives the slots of the kept spaces that lie
    outside the rectangle: they are in the text but have no position.
    """
    left, bottom, right, top = (struct.unpack("f", struct.pack("f", v))[0] for v in page_box)
    lo_x, hi_x, lo_y, hi_y = ctypes.c_double(), ctypes.c_double(), ctypes.c_double(), ctypes.c_double()
    x, y = ctypes.c_double(), ctypes.c_double()
    out, slots, kept = [], [], []
    posy, contains_pre, add_line_feed = 0.0, False, False
    for i in range(pdfium_c.FPDFText_CountChars(textpage)):
        unicode = pdfium_c.FPDFText_GetUnicode(textpage, i)
        if not (pdfium_c.FPDFText_GetCharBox(textpage, i, lo_x, hi_x, lo_y, hi_y)
                and pdfium_c.FPDFText_GetCharOrigin(textpage, i, x, y)):
            raise ValueError("unreadable character slot")
        box_l, box_r = sorted((lo_x.value, hi_x.value))
        box_b, box_t = sorted((lo_y.value, hi_y.value))
        if max(box_l, left) < min(box_r, right) and max(box_b, bottom) < min(box_t, top):
            if abs(posy - y.value) > 0 and not contains_pre and add_line_feed:
                posy = y.value
                if out:
                    out += "\r\n"
                    slots += [None, None]
            contains_pre, add_line_feed = True, False
            if 0xDC00 <= unicode <= 0xDFFF and slots and slots[-1] == i - 1 and 0xD800 <= ord(out[-1]) <= 0xDBFF:
                # PDFium stores a supplementary code point as two UTF-16 slots; keep both for one code point.
                out[-1] = chr(0x10000 + ((ord(out[-1]) - 0xD800) << 10) + (unicode - 0xDC00))
                slots[-1] = (i - 1, i)
            elif unicode:
                out.append(chr(unicode))
                slots.append(i)
        elif unicode == 0x20:
            if contains_pre:
                out.append(" ")
                slots.append(None)
                kept.append(i)
                contains_pre, add_line_feed = False, False
        else:
            contains_pre, add_line_feed = False, True
    if "".join(out) != text:
        return [None] * len(text)
    if spaces is not None:
        spaces += kept
    return slots


def _measure(textpage, slot, char, page_box):
    """(clipped loose box or None, run key) for one code point."""
    if slot is None:
        return None, (None, (None, None, None))
    if isinstance(slot, tuple):
        # Surrogate pair: claim object/font and box only where both slots agree.
        (box, key), (low_box, low_key) = (_measure(textpage, part, char, page_box) for part in slot)
        if key != low_key:
            return None, (None, (None, None, None))
        return (box if box == low_box else None), key
    obj = pdfium_c.FPDFText_GetTextObject(textpage, slot)
    obj = ctypes.cast(obj, ctypes.c_void_p).value if obj else None
    font = _font(textpage, slot, obj)
    box = None
    if not char.isspace() and pdfium_c.FPDFText_IsGenerated(textpage, slot) == 0:
        try:
            loose = textpage.get_charbox(slot, loose=True)
        except Exception:
            loose = None
        if loose is not None and all(math.isfinite(v) for v in loose):
            box = _clip((min(loose[0], loose[2]), min(loose[1], loose[3]),
                         max(loose[0], loose[2]), max(loose[1], loose[3])), page_box)
    return box, (obj, font)


def _font(textpage, slot, obj):
    if obj is None:
        return (None, None, None)
    name = None
    length = pdfium_c.FPDFText_GetFontInfo(textpage, slot, None, 0, None)
    if length > 0:
        buffer = ctypes.create_string_buffer(length)
        if pdfium_c.FPDFText_GetFontInfo(textpage, slot, buffer, length, None) == length:
            try:
                name = buffer.raw[:length - 1].decode("utf-8") or None
            except UnicodeDecodeError:
                name = None
    # The text object call reports failure separately from the value, so a signed native size is kept.
    native = ctypes.c_float()
    ok = pdfium_c.FPDFTextObj_GetFontSize(pdfium_c.FPDFText_GetTextObject(textpage, slot), native)
    size = native.value if ok and math.isfinite(native.value) else None
    weight = pdfium_c.FPDFText_GetFontWeight(textpage, slot)
    return (name, size, weight if weight > 0 else None)


def _byte_ranges(text):
    ranges, offset = [], 0
    for char in text:
        end = offset + len(char.encode("utf-8"))
        ranges.append([offset, end])
        offset = end
    return ranges


def _spans(text, records):
    """Runs of non-whitespace code points sharing text object, font and position availability."""
    spans, current = [], None
    for char, byte_range, (box, key) in zip(text, _byte_ranges(text), records, strict=True):
        if char.isspace():
            current = None
            continue
        run = (key, box is not None)
        if current is not None and current[0] == run:
            span = current[1]
            span["byte_range"][1] = byte_range[1]
            if box is not None:
                span["box"] = [min(span["box"][0], box[0]), min(span["box"][1], box[1]),
                               max(span["box"][2], box[2]), max(span["box"][3], box[3])]
            continue
        font = key[1]
        span = {"byte_range": list(byte_range), "box": None if box is None else list(box),
                "font": {"name": font[0], "size": font[1], "weight": font[2]}}
        spans.append(span)
        current = (run, span)
    return spans
