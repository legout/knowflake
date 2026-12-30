"""Offline inspection of one local PDF: page observations without guessed content."""

import ctypes
import hashlib
import logging
import math
import os
import stat
import sys
import traceback

import pypdfium2
import pypdfium2.raw as pdfium_c

REMEDIES = {
    "input_unavailable": "pass the path of a readable local PDF file",
    "password_required": "the PDF needs a password; supply an unencrypted copy",
    "invalid_pdf": "the file is not a readable PDF with at least one page",
    "source_changed": "the file changed while it was read; re-run on the intended original",
    "inspection_failed": "the inspection could not complete; re-run on the intended original",
    "unsupported_input": "PDFium could not complete its check for attachments and file annotations",
    "cpu_unavailable": "conversion needs the CPU extra; install knowflake-convert[cpu]",
    "conversion_failed": "the conversion could not complete; re-run on the intended original",
    "no_usable_content": "no page holds usable text or requested visual evidence; nothing could be converted",
    "ocr_unavailable": "a page needs OCR; reinstall knowflake-convert[cpu] with the local RapidOCR models and re-run",
    "output_unavailable": "name a new folder in an existing, writable directory on a local filesystem; existing targets are never replaced",
}

_OBSERVATIONS = ("native_chars", "images", "paths", "widgets", "rotation", "page_label")
_SAME_LINE = 0.1  # points of baseline float noise still read as one line
_FORM_DEPTH = 15  # nesting levels of Form XObjects traversed; deeper content makes the counts unknown


_ctrl_c = []  # filled by the CLI's signal handler only; library callers keep Python's own KeyboardInterrupt


def _checkpoint():
    """Stop here for a recorded Ctrl-C. Raised wherever the signal lands, it would leave a ctypes argument
    conversion as ``ArgumentError`` (a page or inspection failure) or be dropped by a finalizer."""
    if _ctrl_c:
        raise KeyboardInterrupt


class InspectionError(Exception):
    """No trustworthy report could be produced; ``code`` is stable."""

    def __init__(self, code):
        super().__init__(f"{code}: {REMEDIES[code]}")
        self.code = code


def _log_failure():
    """One DEBUG record for the exception being handled: the types along its chain and the code locations. Never
    a message, note or value: a parser's can quote the file, attachment names among it."""
    error, seen, lines = sys.exc_info()[1], set(), []
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        lines.append(f"{type(error).__module__}.{type(error).__qualname__}")
        lines += [f"  {os.path.basename(frame.f_code.co_filename)}:{number} in {frame.f_code.co_name}"
                  for frame, number in traceback.walk_tb(error.__traceback__)]
        error = error.__cause__ or error.__context__
    logging.getLogger("knowflake_convert").debug("conversion_failed\n%s", "\n".join(lines), stacklevel=2)


def inspect_pdf(path):
    """Inspect a local PDF and return a JSON-compatible report dictionary."""
    data = _read_snapshot(path)
    try:
        return _inspect_bytes(data)
    except InspectionError:
        raise
    except Exception:
        raise InspectionError("inspection_failed") from None


def _read_snapshot(path):
    """Read the file once; digest and observations both use these bytes."""
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(os.fspath(path), flags)
    except (OSError, ValueError):  # ValueError: a path the OS cannot represent, e.g. with NUL
        raise InspectionError("input_unavailable") from None
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            raise InspectionError("input_unavailable")
        chunks = []
        while chunk := os.read(fd, 1 << 20):
            chunks.append(chunk)
        after = os.fstat(fd)
    except OSError:
        raise InspectionError("input_unavailable") from None
    finally:
        os.close(fd)
    data = b"".join(chunks)
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns) or len(data) != after.st_size:
        raise InspectionError("source_changed")
    return data


def _open_document(data):
    """Open snapshot bytes (kept alive by the caller) as a ``PdfDocument`` with at least one page."""
    # Open the raw handle ourselves: the binding rejects zero pages with a stale, history-dependent error code.
    raw = pdfium_c.FPDF_LoadMemDocument64(data, len(data), None)
    if not raw:
        code = pdfium_c.FPDF_GetLastError()
        if code == pdfium_c.FPDF_ERR_PASSWORD:
            raise InspectionError("password_required")
        if code in (pdfium_c.FPDF_ERR_FORMAT, pdfium_c.FPDF_ERR_FILE):
            raise InspectionError("invalid_pdf")
        raise InspectionError("inspection_failed")
    try:
        document = pypdfium2.PdfDocument(raw)
    except BaseException:
        pdfium_c.FPDF_CloseDocument(raw)
        raise
    try:
        if len(document) <= 0:
            raise InspectionError("invalid_pdf")
    except BaseException:
        document.close()
        raise
    return document


def _inspect_bytes(data):
    """Inspect snapshot bytes."""
    document = _open_document(data)
    try:
        page_count = len(document)
        bookmarks, outline_complete = _read_outline(document, page_count)
        by_page = {}
        for i, b in enumerate(bookmarks):
            if b["page"] is not None:
                by_page.setdefault(b["page"], []).append(i)
        targets = [(b["page"], b["y"]) for b in bookmarks if b["page"] is not None and b["y"] is not None]
        reasons, pages = {}, []
        for index in range(page_count):
            # positioned characters of a target page live only while its bookmarks are checked
            texts = {} if index in by_page else None
            page = _inspect_page(document, index, texts)
            text = texts.get(index) if texts is not None else None
            for i in by_page.get(index, ()):
                b = bookmarks[i]
                reasons[i] = _unsupported(b, page, text, targets.count((b["page"], b["y"])))
            pages.append(page)
            texts = text = None
    finally:
        document.close()

    issues = []
    if not outline_complete:
        issues.append("outline_incomplete")
    if any(page["status"] != "inspected" for page in pages):
        issues.append("page_incomplete")
    return {
        "schema_version": 1,
        "kind": "pdf_inspection",
        "status": "partial" if issues else "ok",
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "page_count": page_count,
        "pages": pages,
        "outline": _support(bookmarks, reasons),
        "issues": issues,
    }


def _read_outline(document, page_count):
    """Walk bookmarks in document order; return (entries, complete). Actions are only read, never followed."""
    entries, seen = [], set()
    stack = []  # (bookmark, depth) still to visit, in reverse order
    try:
        first = pdfium_c.FPDFBookmark_GetFirstChild(document, None)
        if first:
            stack.append((first, 1))
        while stack:
            bookmark, depth = stack.pop()
            address = ctypes.addressof(bookmark.contents)
            if address in seen:  # circular bookmark structure: the rest cannot be trusted
                return entries, False
            seen.add(address)
            page, y = _destination(document, bookmark, page_count)
            entries.append({"title": _title(bookmark), "depth": depth, "page": page, "y": y})
            sibling = pdfium_c.FPDFBookmark_GetNextSibling(document, bookmark)
            if sibling:
                stack.append((sibling, depth))
            child = pdfium_c.FPDFBookmark_GetFirstChild(document, bookmark)
            if child:
                stack.append((child, depth + 1))
    except Exception:
        return entries, False
    return entries, True


def _title(bookmark):
    size = pdfium_c.FPDFBookmark_GetTitle(bookmark, None, 0)
    buffer = ctypes.create_string_buffer(size)
    pdfium_c.FPDFBookmark_GetTitle(bookmark, buffer, size)
    return buffer.raw[: max(size - 2, 0)].decode("utf-16-le", errors="replace")


def _destination(document, bookmark, page_count):
    """Return (local page index or None, destination y or None) without resolving anything external."""
    action = pdfium_c.FPDFBookmark_GetAction(bookmark)
    # PDFium also hands out the /D of a remote (GoToR) action as a destination: only local jumps count
    if action and pdfium_c.FPDFAction_GetType(action) != pdfium_c.PDFACTION_GOTO:
        return None, None
    dest = pdfium_c.FPDFBookmark_GetDest(document, bookmark)
    if not dest and action:
        dest = pdfium_c.FPDFAction_GetDest(document, action)
    if not dest:
        return None, None
    page = pdfium_c.FPDFDest_GetDestPageIndex(document, dest)
    if not 0 <= page < page_count:
        return None, None
    has_x, has_y, has_zoom = ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
    x, y, zoom = ctypes.c_float(), ctypes.c_float(), ctypes.c_float()
    if pdfium_c.FPDFDest_GetLocationInPage(dest, has_x, has_y, has_zoom, x, y, zoom):  # XYZ only
        top = y.value if has_y.value else None
    else:
        count, params = ctypes.c_ulong(), (ctypes.c_float * 4)()
        mode = pdfium_c.FPDFDest_GetView(dest, count, params)
        # PDFium reads a null top as 0, so an explicit 0 is indistinguishable from "unchanged": abstain
        explicit = mode in (pdfium_c.PDFDEST_VIEW_FITH, pdfium_c.PDFDEST_VIEW_FITBH) and count.value >= 1 and params[0] != 0
        top = params[0] if explicit else None
    return page, (top if top is not None and math.isfinite(top) else None)


def _support(bookmarks, reasons):
    """Outline entries from the per-page destination-band results (``reasons`` by bookmark index)."""
    outline = []
    for i, b in enumerate(bookmarks):
        reason = reasons.get(i, "no_local_page")
        outline.append({
            "title": b["title"],
            "depth": b["depth"],
            "pdf_page": None if b["page"] is None else b["page"] + 1,
            "support": "unresolved" if reason else "corroborated",
            "reason": reason,
        })
    return outline


def _unsupported(bookmark, page, text, same_target):
    """The conservative destination-band test on the bookmark's open target page; the first applicable reason."""
    y = bookmark["y"]
    if page["status"] == "failed" or page["native_chars"] is None or text is None:
        return "page_unavailable"
    chars, (left, bottom, right, top) = text
    if y is None or page["rotation"] != 0 or not bottom <= y <= top:
        return "no_usable_position"
    if same_target > 1:
        return "ambiguous"
    low, high = max(bottom, y - 33), min(top, y + 8)
    band = [(char, base) for char, x, base in chars if low <= base <= high and left <= x <= right]
    baselines = [base for char, base in band if not char.isspace()]
    if baselines and max(baselines) - min(baselines) > _SAME_LINE:
        return "ambiguous"
    if baselines and _words("".join(char for char, _ in band)) == _words(bookmark["title"]):
        return None
    return "text_mismatch"


def _words(text):
    return " ".join(text.split())


def _positioned_chars(textpage):
    """Each character with its origin (x, baseline) in PDF page coordinates."""
    x, y = ctypes.c_double(), ctypes.c_double()
    chars = []
    for i in range(pdfium_c.FPDFText_CountChars(textpage)):
        if not pdfium_c.FPDFText_GetCharOrigin(textpage, i, x, y):
            raise pypdfium2.PdfiumError("Failed to get character origin.")
        chars.append((chr(pdfium_c.FPDFText_GetUnicode(textpage, i)), x.value, y.value))
    return chars


def _inspect_page(document, index, texts=None):
    slot = {"pdf_page": index + 1, "status": "failed", **dict.fromkeys(_OBSERVATIONS), "review": ["page_failed"]}
    try:
        page = document.get_page(index)
    except Exception:
        return slot
    try:
        failed = False
        blank_text = None
        visual = widget_seen = False  # positive evidence survives a later failure of the same count

        try:
            textpage = page.get_textpage()
            text = textpage.get_text_range()
            slot["native_chars"] = len(text)
            blank_text = not text.strip()
        except Exception:
            failed = True
        else:
            if texts is not None:
                try:  # outline evidence only: a failure here leaves the target page unavailable, not the page partial
                    texts[index] = (_positioned_chars(textpage), page.get_bbox())
                except Exception:
                    texts.pop(index, None)
        try:
            images = paths = 0
            truncated = False
            for obj in page.get_objects(max_depth=_FORM_DEPTH):
                images += obj.type == pdfium_c.FPDF_PAGEOBJ_IMAGE
                paths += obj.type == pdfium_c.FPDF_PAGEOBJ_PATH
                visual = visual or bool(images or paths)
                # a non-empty form at the depth bound hides its contents: totals stay unknown, siblings still count
                if obj.type == pdfium_c.FPDF_PAGEOBJ_FORM and obj.level >= _FORM_DEPTH - 1 and pdfium_c.FPDFFormObj_CountObjects(obj) != 0:
                    truncated = True
            if truncated:
                failed = True
            else:
                slot["images"], slot["paths"] = images, paths
        except Exception:
            failed = True
        try:
            slot["widgets"] = _count_widgets(page)
        except _WidgetCountError as error:
            failed = True
            widget_seen = error.seen
        except Exception:
            failed = True
        try:
            slot["rotation"] = page.get_rotation()
        except Exception:
            failed = True
        try:  # an absent label decodes to "" and stays null; an undecodable one is a failed observation
            slot["page_label"] = document.get_page_label(index) or None
        except Exception:
            failed = True
    finally:
        page.close()

    review = set()
    if blank_text:
        review.add("no_native_text")
    widget_seen = widget_seen or bool(slot["widgets"])
    if visual or widget_seen:
        review.add("visual_content")
    if widget_seen:
        review.add("form_fields")
    if failed:
        review.add("unknown_observation")
    slot["status"] = "partial" if failed else "inspected"
    slot["review"] = sorted(review)
    return slot


class _WidgetCountError(Exception):
    def __init__(self, seen):
        super().__init__("Failed to load annotation.")
        self.seen = seen


def _count_widgets(page):
    count = pdfium_c.FPDFPage_GetAnnotCount(page)
    if count < 0:
        raise pypdfium2.PdfiumError("Failed to count annotations.")
    widgets = 0
    for i in range(count):
        annot = pdfium_c.FPDFPage_GetAnnot(page, i)
        if not annot:
            raise _WidgetCountError(seen=widgets > 0)
        try:
            widgets += pdfium_c.FPDFAnnot_GetSubtype(annot) == pdfium_c.FPDF_ANNOT_WIDGET
        finally:
            pdfium_c.FPDFPage_CloseAnnot(annot)
    return widgets
