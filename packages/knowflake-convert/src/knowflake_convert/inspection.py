"""Offline inspection of one local PDF: page observations without guessed content."""

import hashlib
import os
import stat

import pypdfium2
import pypdfium2.raw as pdfium_c

REMEDIES = {
    "input_unavailable": "pass the path of a readable local PDF file",
    "password_required": "the PDF needs a password; supply an unencrypted copy",
    "invalid_pdf": "the file is not a readable PDF with at least one page",
    "source_changed": "the file changed while it was read; re-run on the intended original",
    "inspection_failed": "the inspection could not complete; re-run on the intended original",
}

_OBSERVATIONS = ("native_chars", "images", "paths", "widgets", "rotation", "page_label")
_FORM_DEPTH = 15  # nesting levels of Form XObjects traversed; deeper content makes the counts unknown


class InspectionError(Exception):
    """No trustworthy report could be produced; ``code`` is stable."""

    def __init__(self, code):
        super().__init__(f"{code}: {REMEDIES[code]}")
        self.code = code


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


def _inspect_bytes(data):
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
        page_count = len(document)
        if page_count <= 0:
            raise InspectionError("invalid_pdf")
        pages = [_inspect_page(document, index) for index in range(page_count)]
        outline_complete = _outline_is_empty(document)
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
        "outline": [],
        "issues": issues,
    }


def _outline_is_empty(document):
    # shortcut: bookmark corroboration is not implemented yet (#20), so any outline is reported incomplete.
    try:
        return not pdfium_c.FPDFBookmark_GetFirstChild(document, None)
    except Exception:
        return False


def _inspect_page(document, index):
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
            text = page.get_textpage().get_text_range()
            slot["native_chars"] = len(text)
            blank_text = not text.strip()
        except Exception:
            failed = True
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
