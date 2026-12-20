"""Opt-in native page text with compact provenance (Spec 0005 N3-N5, page level)."""

import ctypes
import math
import struct
from types import SimpleNamespace

import pypdfium2.raw as pdfium_c

from .analysis import _clip, _page_box


def extract_page(document, index, *, characters=False):
    """Native text of physical page ``index`` (zero-based) of an open ``pypdfium2.PdfDocument``."""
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


def _aligned_slots(textpage, page_box, text):
    """PDFium character slot behind each code point of the bounded text, or None where none is known.

    Replays PDFium's own bounded-text selection (CPDF_TextPage::GetTextByPredicate: tight box intersecting the
    float rectangle) slot by slot. If the replay does not reproduce the returned text exactly, no position is
    claimed rather than guessing an offset.
    """
    left, bottom, right, top = (struct.unpack("f", struct.pack("f", v))[0] for v in page_box)
    lo_x, hi_x, lo_y, hi_y = ctypes.c_double(), ctypes.c_double(), ctypes.c_double(), ctypes.c_double()
    x, y = ctypes.c_double(), ctypes.c_double()
    out, slots = [], []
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
                contains_pre, add_line_feed = False, False
        else:
            contains_pre, add_line_feed = False, True
    if "".join(out) != text:
        return [None] * len(text)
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
