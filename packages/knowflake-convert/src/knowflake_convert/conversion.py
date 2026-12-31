"""Reading copy of one PDF snapshot, staged privately and published as one folder (Spec 0006 C1-C6).

PDFium supplies the page inventory and the native text of record; LiteParse (OCR off) supplies layout
blocks. Its blocks are used only after their page identity, text and order are checked against PDFium;
anything that does not check out keeps native order and becomes a visible, intake-visible gap. Text in visible
images is recognized locally and kept apart from native text; crops are written only on request.
"""

import contextlib
import copy
import csv
import ctypes
import errno
import hashlib
import io
import itertools
import json
import logging
import os
import re
import sys
import tempfile
from bisect import bisect_left, bisect_right
from collections import Counter
from importlib.metadata import version
from pathlib import Path

import pypdfium2
import pypdfium2.raw as pdfium_c

from . import raised
from .extraction import LINE_HYPHEN, _aligned_slots, extract_page
from .geometry import _clip, _union, drawn_lines
from .headings import Headings
from .inspection import (
    _FORM_DEPTH,
    InspectionError,
    _checkpoint,
    _log_failure,
    _open_document,
    _read_snapshot,
    _words,
)
from .tables import FRAME_SLACK, RuledTables, find_tables
from .visual import Recognizer, no_visuals, read_visuals

_KNOWN_ANNOT, _LAST_ANNOT = pdfium_c.FPDF_ANNOT_TEXT, pdfium_c.FPDF_ANNOT_REDACT  # PDFium's named subtypes
_BATCH = 16  # pages LiteParse materializes at once
_ORDER_SLACK = 0.5  # points a following block's top may sit above the previous one
_INLINE = re.compile(r"([\\`*_\[\]<>&|~])")
_LINE_START = re.compile(r"[#>+=-]")
_ORDERED = re.compile(r"\d+(?=[.)](?:\s|$))")  # digits of an ordered-list marker, not of a decimal value
_ENGINE_LOGGERS = ("pdfminer", "pdfplumber")
_SILENT = logging.NullHandler()


def convert_pdf(source, *, output, images=False):
    """Convert a local PDF into the new folder ``output`` and return its report dictionary.

    The folder appears only when it is complete; an existing target is never replaced. ``images`` also keeps
    PNG renderings of the visible image regions."""
    if not isinstance(images, bool):
        raise ValueError("images must be a boolean")
    try:
        os.fspath(source)
        target = Path(output)
    except TypeError:
        raise ValueError("source and output must be paths") from None
    for name in _ENGINE_LOGGERS:  # without logging set up, Python would print their records (text, paths) to stderr
        logging.getLogger(name).addHandler(_SILENT)
    try:
        _require_free(target)
        with tempfile.TemporaryDirectory(prefix=".knowflake-convert-", dir=target.parent,
                                         ignore_cleanup_errors=True) as private:
            staging = Path(private) / "output"  # its own folder: published with ordinary permissions
            # Fail before the long run where the file system or libc cannot publish: rename a probe into place.
            probe = Path(private) / "probe"
            probe.mkdir()
            _publish(probe, staging)
            stage_pdf(source, staging, images=images)
            report = _validated(staging)
            _publish(staging, target)
        return report
    except InspectionError:
        raise
    except OSError:
        raise InspectionError("output_unavailable") from None
    except Exception:
        _log_failure()
        raise InspectionError("conversion_failed") from None


def _require_free(target):
    try:
        target.lstat()  # a dangling link is an existing target too
    except FileNotFoundError:
        return
    except ValueError:  # a name the OS cannot represent, e.g. with NUL
        pass
    raise InspectionError("output_unavailable")


def _validated(staging):
    """The report as written, once all staged files, byte ranges, pages and references agree."""
    document = (staging / "document.md").read_bytes()
    mapping, report = (json.loads((staging / name).read_bytes()) for name in ("mapping.json", "report.json"))
    items, coverage, assets = mapping["items"], mapping["coverage"], report["assets"]
    numbers = list(range(1, report["page_count"] + 1))
    paths = [asset["path"] for asset in assets]
    files = sorted(p.relative_to(staging).as_posix() for p in staging.rglob("*") if not p.is_dir())
    located = [(item["byte_range"], item["locations"][0]["pdf_page"]) for item in items if "byte_range" in item]
    if (files != sorted(["document.md", "mapping.json", "report.json", *paths])
            or [item["path"] for item in items if "path" in item] != paths
            or any(hashlib.sha256((staging / a["path"]).read_bytes()).hexdigest() != a["sha256"] for a in assets)
            or mapping["original_sha256"] != report["source_sha256"]
            or coverage["page_count"] != report["page_count"]
            or any([p["pdf_page"] for p in pages] != numbers for pages in (coverage["pages"], report["pages"]))
            or located != [(b["byte_range"], p["pdf_page"]) for p in report["pages"] for b in p["blocks"]]):
        raise ValueError("inconsistent conversion output")
    previous = 0
    for (start, end), _ in located:
        if not previous <= start < end <= len(document):
            raise ValueError("invalid byte range")
        document[start:end].decode("utf-8")
        previous = end
    for item in items:
        if item["kind"] == "figure" and f"]({item['path']})".encode() not in document[slice(*item["byte_range"])]:
            raise ValueError("figure without its embed")
        if item["kind"] == "table":
            with (staging / item["path"]).open(encoding="utf-8", newline="") as table:
                if [row["row"] for row in item["rows"]] != list(range(1, sum(1 for _ in csv.reader(table)))):
                    raise ValueError("table rows do not match its file")
    return report


def _publish(staging, target):
    """Move the folder in one step that fails if ``target`` exists; POSIX rename would replace an empty directory."""
    if os.name == "nt":
        _checkpoint()
        os.rename(staging, target)  # never replaces on Windows
        return
    libc = ctypes.CDLL(None, use_errno=True)
    old, new = os.fsencode(staging), os.fsencode(target)
    if sys.platform == "darwin":
        name, args = "renamex_np", (old, new, 4)  # RENAME_EXCL
    else:
        name, args = "renameat2", (-100, old, -100, new, 1)  # AT_FDCWD, RENAME_NOREPLACE
    rename = getattr(libc, name, None)
    if rename is None:  # e.g. glibc before 2.28
        raise OSError(errno.ENOSYS, "not published")
    _checkpoint()  # the last point at which nothing is published
    failed = rename(*args)
    if failed:  # also where the filesystem has no exclusive rename: refuse rather than risk replacing
        raise OSError(ctypes.get_errno(), "not published")


def stage_pdf(source, staging_directory, *, images=False):
    """Write document.md, mapping.json and report.json for ``source`` into an existing private directory.

    ``images`` also writes and embeds PNG renderings of the visible image regions."""
    if not isinstance(images, bool):
        raise ValueError("images must be a boolean")
    data = _read_snapshot(source)
    staging = Path(staging_directory)
    created = []
    ruled = RuledTables(data)
    try:
        return _stage(data, staging, created, ruled, Recognizer(), images)
    except BaseException as error:
        for path in reversed(created):  # files before the directories this conversion created
            with contextlib.suppress(OSError):
                path.rmdir() if path.is_dir() else path.unlink(missing_ok=True)
        if isinstance(error, (InspectionError, KeyboardInterrupt, SystemExit)):
            raise
        _log_failure()
        raise InspectionError("conversion_failed") from None
    finally:
        with contextlib.suppress(Exception):  # it reads the pages again; what was needed of them is already read
            ruled.close()


def _stage(data, staging, created, ruled, recognizer, images):
    document = _open_document(data)
    try:
        page_count = len(document)
        inventory, attached = _inventory(document, page_count)  # checked before any external parser
        try:
            from liteparse.parser import LiteParse
            from liteparse.types import ParseError
        except ImportError:
            raise InspectionError("cpu_unavailable") from None
        headings = Headings(document, page_count)
        parser = LiteParse(ocr_enabled=False, quiet=True, extract_blocks=True, normalize_punctuation=False,
                           keep_headers_footers=True, preserve_very_small_text=True,
                           max_pages=page_count)  # its own default stops at 1,000
        target = staging / "document.md"
        with target.open("xb") as out:
            created.append(target)
            writer = _Writer(out, staging, created)
            pages = []
            try:
                for start, results in _batches(parser, data, page_count):
                    for offset, parsed in enumerate(results):
                        index = start - 1 + offset
                        page = _convert_page(document, index, parsed, inventory[index],
                                             headings, writer, ruled, recognizer, images)
                        if attached[index]:
                            _attachment_gap(page, attached[index], writer)
                        pages.append(page)
            except ParseError:
                _log_failure()
                raise InspectionError("conversion_failed") from None
    finally:
        document.close()
    if all(block["method"] == "generated" for page in pages for block in page["blocks"]):
        raise InspectionError("no_usable_content")
    used = {name for page in pages for name in page["engines"]}
    first_pass = {"name": "liteparse", "version": version("liteparse")} if "liteparse" in used else None
    drawn = ruled.engine if "pdfplumber" in used else None  # it may be open without having answered
    engines = [e for e in (first_pass, drawn, recognizer.engine) if e]
    return _finish(data, staging, created, pages, writer.items, engines, writer.assets)


def _inventory(document, page_count):
    """Per page (images, widgets, objects and annotations, paths) or None where unknown, and per page the number of
    reported attachments, the document's on page 1. Only counted, never requested; a check that fails refuses."""
    in_document = pdfium_c.FPDFDoc_GetAttachmentCount(document)
    if in_document < 0:
        raise InspectionError("unsupported_input")
    inventory, attached = [], [in_document] + [0] * (page_count - 1)
    for index in range(page_count):
        _checkpoint()
        try:
            page = document.get_page(index)
        except Exception:
            raise InspectionError("unsupported_input") from None  # its annotations cannot be checked
        try:
            count = pdfium_c.FPDFPage_GetAnnotCount(page)
            if count < 0:
                raise InspectionError("unsupported_input")
            widgets = files = 0
            for i in range(count):
                annot = pdfium_c.FPDFPage_GetAnnot(page, i)
                if not annot:
                    raise InspectionError("unsupported_input")
                try:
                    subtype = pdfium_c.FPDFAnnot_GetSubtype(annot)
                    # A file icon is not page content: hidden in this in-memory copy, so no rendering shows it.
                    if (subtype == pdfium_c.FPDF_ANNOT_FILEATTACHMENT
                            and not pdfium_c.FPDFAnnot_SetFlags(annot, pdfium_c.FPDF_ANNOT_FLAG_HIDDEN)):
                        raise InspectionError("unsupported_input")
                finally:
                    pdfium_c.FPDFPage_CloseAnnot(annot)
                if not _KNOWN_ANNOT <= subtype <= _LAST_ANNOT:
                    raise InspectionError("unsupported_input")  # a subtype PDFium cannot name
                files += subtype == pdfium_c.FPDF_ANNOT_FILEATTACHMENT
                widgets += subtype == pdfium_c.FPDF_ANNOT_WIDGET
            attached[index] += files
            try:
                objects = list(page.get_objects(max_depth=_FORM_DEPTH))
                images = sum(obj.type == pdfium_c.FPDF_PAGEOBJ_IMAGE for obj in objects)
                paths = sum(obj.type == pdfium_c.FPDF_PAGEOBJ_PATH for obj in objects)
                inventory.append((images, widgets, len(objects) + count - files, paths))  # a file annotation fills no page
            except Exception:
                inventory.append(None)
        finally:
            page.close()
    return inventory, attached


def _attachment_gap(page, count, writer):
    number = page["pdf_page"]
    what = ("1 attached file; it was not opened and its content is not in this copy" if count == 1 else
            f"{count} attached files; they were not opened and their content is not in this copy")
    page["issues"] = sorted({*page["issues"], "attachment_omitted"})
    page["blocks"].append(writer.block(_notice(number, f"the PDF carries {what}"), number, "notice", "generated"))
    if page["status"] != "failed":
        page["status"] = "partial"


def _batches(parser, data, page_count):
    """(first page, [parsed page or None per page]) in physical order; every page is accounted for once.

    A page LiteParse does not return under its own number inside its batch (missing, duplicated, out of
    range, capped) yields None; a malformed batch range is fatal rather than guessed."""
    expected = 1
    batches = parser.parse_batches(data, batch_size=_BATCH)
    _checkpoint()  # advancing the iterator parses a whole batch
    for batch in batches:
        start, end = batch.start_page, batch.end_page
        if (batch.total_pages != page_count or start != expected or not start <= end <= page_count
                or end - start + 1 > _BATCH):
            raise InspectionError("conversion_failed")
        claims = Counter(page.page_num for page in batch.result.pages)
        found = {page.page_num: page for page in batch.result.pages if claims[page.page_num] == 1}
        yield start, [found.get(number) for number in range(start, end + 1)]
        expected = end + 1
        _checkpoint()
    if expected <= page_count:  # a silent page cap or early stop
        yield expected, [None] * (page_count - expected + 1)


class _Writer:
    """Appends blocks to the reading copy and records their final UTF-8 byte ranges."""

    def __init__(self, out, staging, created):
        self.out, self.offset, self.items = out, 0, []
        self.staging, self.created, self.assets = staging, created, []

    def block(self, text, pdf_page, kind, method, box=None, native=None, item=None):
        encoded = raised.markdown(text).encode("utf-8")
        start, end = self.offset, self.offset + len(encoded)
        self.out.write(encoded + b"\n\n")
        self.offset = end + 2
        self.items.append({"kind": "text", "byte_range": [start, end], "locations": [{"pdf_page": pdf_page}],
                           **(item or {})})
        return {"kind": kind, "method": method, "byte_range": [start, end], "box": box, "native_byte_ranges": native}

    def table(self, table, pdf_page, marks):
        """A verified table as a Markdown table and tables/NNNN.csv (reading-order ordinal) with its rows."""
        spans = iter(table["spans"])  # one per cell, row by row
        rows = [[marks.put(value, *next(spans)) for value in row] for row in table["rows"]]
        cells = ["| " + " | ".join(_INLINE.sub(r"\\\1", v) for v in row) + " |" for row in rows]
        cells.insert(1, "|" + " --- |" * len(rows[0]))
        block = self.block("\n".join(cells), pdf_page, "table", "native", table["box"], table["spans"])
        buffer = io.StringIO()
        csv.writer(buffer, lineterminator="\n").writerows([raised.plain(v) for v in row] for row in rows)
        path = self._asset("tables", "csv", "table", buffer.getvalue().encode("utf-8"))
        self.items.append({"kind": "table", "path": path, "locations": [{"pdf_page": pdf_page}],
                           "rows": [{"row": r, "locations": [{"pdf_page": pdf_page}]} for r in range(1, len(rows))]})
        return block

    def figure(self, png, pdf_page, box, whole):
        """A PNG crop as images/NNNN.png (reading-copy ordinal) with its embed and page box."""
        path = self._asset("images", "png", "image", png)
        what = "page rendering" if whole else "image region"
        return self.block(f"![PDF page {pdf_page}, {what}]({path})", pdf_page, "figure", "rendered", box,
                          item={"kind": "figure", "path": path, "crop": {"pdf_page": pdf_page, "box": box}})

    def _asset(self, folder, suffix, kind, data):
        number = sum(asset["type"] == kind for asset in self.assets) + 1
        if number == 1:
            (self.staging / folder).mkdir()
            self.created.append(self.staging / folder)
        path = f"{folder}/{number:04d}.{suffix}"
        with (self.staging / path).open("xb") as out:
            self.created.append(self.staging / path)
            out.write(data)
        self.assets.append({"path": path, "type": kind, "sha256": hashlib.sha256(data).hexdigest()})
        return path


def _convert_page(document, index, parsed, inventory, headings, writer, ruled, recognizer, keep):
    number = index + 1
    native = extract_page(document, index)
    issues = set()
    blocks = [writer.block(f"<!-- pdf_page: {number} -->", number, "page_marker", "generated")]
    if native.status == "failed":
        issues.add("native_text_unavailable")
        blocks.append(writer.block(_notice(number, "native text could not be read; no text is given"),
                                   number, "notice", "generated"))
        return _page(number, "failed", "unknown", issues, blocks)
    text = native.text or ""
    plain = copy.copy(native)  # as the other engines read it; same length, so its offsets address the native text
    plain.text = text.replace(LINE_HYPHEN, "-")
    issues.update(i for i in native.issues if i != "no_native_text")
    unmapped = _unmapped_characters(document, index, native)
    if unmapped != 0:
        issues.add("unmapped_characters")
    if inventory is None:
        issues.add("unknown_observation")
    else:
        if inventory[1]:
            issues.add("form_fields_unconverted")
        if not text.strip() and inventory[2] == 0 and not issues:
            return _page(number, "blank", "native", issues, blocks)
    visuals = no_visuals()
    if inventory is None or inventory[0] or not text.strip():
        visuals = read_visuals(document, index, plain, recognizer, keep)
        issues.update(visuals.issues)
        if visuals.figures and not keep:
            issues.add("visual_content_omitted")
    recognized = [lines for lines, _ in visuals.texts]
    if not text.strip():
        if headings.unwritten(index, text, recognized):
            issues.add("heading_unresolved")
        _visual_blocks(visuals, number, writer, blocks)
        if not visuals.texts:
            issues.add("no_native_text")
        gaps = issues - {"no_native_text"} if keep else issues  # the page rendering accounts for it
        _gap_notices(gaps, number, writer, blocks, unmapped=unmapped)
        return _page(number, "partial" if gaps else "text" if visuals.texts else "visual_only",
                     "ocr" if visuals.texts else "unknown", issues, blocks,
                     extra=["rapidocr"] if visuals.ran else [])

    marks = raised.PageMarks(document, index, native)
    frame = _frame(native, parsed)
    tables, unclear, extra = [], False, []
    if parsed is not None:
        extra.append("liteparse")
        candidates = None
        if inventory is None or inventory[3]:  # pdfplumber only where drawn paths could form a ruled grid
            candidates = ruled.candidates(index, native.page_box)
        if candidates is not None:
            extra.append("pdfplumber")
        tables, unclear = find_tables(parsed, frame, plain, candidates or [], lambda: _drawn_lines(document, index))
    extra += ["rapidocr"] if visuals.ran else []

    def grids():
        """[(box, cell boxes)] of the page's drawn tables, only to place a heading; none when they cannot be read."""
        try:
            found = ruled.candidates(index, native.page_box) if inventory is None or inventory[3] else None
        except Exception:
            return []
        if found is None:
            return []
        if "pdfplumber" not in extra:
            extra.insert(0, "pdfplumber")
        return ruled.grids(index, found, native.spans)

    places = _native_places(parsed, native, frame) if parsed is not None else {}
    structure = None
    if parsed is not None and not unclear:
        structure, unclear = _structure(parsed, text, places, tables)
    if unclear:
        issues.add("table_unresolved")
    if "ocr_native_conflict" in issues:
        structure = None  # which reading is right is unknown: such a page is written in native order
    if structure is None:
        issues.add("structure_unresolved")
        blocks.append(writer.block(_notice(number, "the reading order could not be verified; text outside verified "
                                           "tables follows the order stored in the PDF, which can differ from the "
                                           "printed order"),
                                   number, "notice", "generated"))
        kept = [t for t in tables if t["stretch"]]  # each replaces its own text and is one piece in the order check
        inside = {s["byte_range"][0]: t for t in kept for s in _native_spans(native, *t["stretch"])}
        pieces = []
        for s in native.spans:
            start = s["byte_range"][0]
            if start not in inside:
                pieces.append((start, s["box"]))
            elif start == inside[start]["stretch"][0]:
                pieces.append((None, inside[start]["box"]))
        written = headings.in_order(index, native, pieces, _placed_as(
            (b, starts) for b, starts in _title_starts(headings.placed(index), native)
            if inside.keys().isdisjoint(starts)), grids)
        cuts = [(b["place"][0][0], b["place"][-1][1], b, None) for b in {id(b): b for b in written.values()}.values()]
        cuts = sorted(cuts + [(*t["stretch"], None, t) for t in kept], key=lambda cut: cut[0])
        raw, end = text.encode("utf-8"), 0
        for start, stop, b, table in (*cuts, (len(raw), None, None, None)) if cuts else ():
            if spans := _native_spans(native, end, start):  # the text up to the next heading or table
                span = [spans[0]["byte_range"][0], spans[-1]["byte_range"][1]]
                body = marks.put(raw[slice(*span)].decode("utf-8"), *span)
                blocks.append(writer.block(_native_lines(body), number, "text", "native",
                                           _native_box(native, *span), [span]))
            if b:
                blocks.append(_heading(b, native, number, writer, marks))
            elif table:
                blocks.append(writer.table(table, number, marks))
            end = stop
        if not cuts:
            body = _native_lines(marks.put(text, 0, len(text.encode("utf-8"))))
            blocks.append(writer.block(body, number, "text", "native", list(native.page_box), None))
    else:
        pieces = [piece for block, groups in structure for piece in (
            [(id(block), block["box"])] if isinstance(block, dict) else
            [(id(item), _pdf_box(item, frame)) for group in groups for item in group if item.text.strip()])]
        written = headings.in_order(index, native, pieces, _in_structure(
            headings.placed(index), structure, parsed.text_items, native, frame), grids)
        items = parsed.text_items
        tied = {id(item): place for item, place in zip(items, marks.places(
            [(item.text, _pdf_box(item, frame)) for item in items]), strict=True) if place}

        def shown(item):
            value = _native_text(item, text, places)
            return marks.put(value, *tied[id(item)]) if id(item) in tied else value

        for block, groups in structure:
            if isinstance(block, dict):
                blocks.append(writer.table(block, number, marks))
                continue
            for b, items in _runs(groups, lambda item: written.get(id(item))):
                if b is not None:
                    blocks.append(_heading(b, native, number, writer, marks))
                    continue
                body = "\n".join(_native_lines(shown(item)) for item in items if item.text.strip())
                if body:
                    spans = [_native_range(plain.text, item.text) for item in items]
                    blocks.append(writer.block(body, number, "text", "native",
                                               _union([_pdf_box(item, frame) for item in items]),
                                               None if None in spans else spans))
    if headings.unwritten(index, text, recognized):
        issues.add("heading_unresolved")
    # Basic Multilingual Plane private use: only the document's own font says what these show.
    private = sum("\ue000" <= char <= "\uf8ff" for char in text)
    if private:
        issues.add("private_use_characters")
    if marks.unplaced:
        issues.add("raised_digits_unmarked")
    _visual_blocks(visuals, number, writer, blocks)
    _gap_notices(issues, number, writer, blocks, private, unmapped)
    method = "mixed" if visuals.texts else "native"
    return _page(number, "partial" if issues else "text", method, issues, blocks, extra)


def _unmapped_characters(document, index, native):
    """Occurrences in the bounded native text of characters PDFium did not generate and cannot map to Unicode; None
    when PDFium flags one or a check fails and no exact number can be given."""
    page = document.get_page(index)
    try:
        textpage = page.get_textpage()
        try:
            unmapped, failed = set(), False
            for i in range(pdfium_c.FPDFText_CountChars(textpage)):
                error = pdfium_c.FPDFText_HasUnicodeMapError(textpage, i)
                generated = pdfium_c.FPDFText_IsGenerated(textpage, i) if error else 1
                if generated == 1:
                    continue  # mapped, or PDFium's own space or break
                if error == 1 and generated == 0:
                    unmapped.add(i)
                else:
                    failed = True
            if failed:
                return None
            if not unmapped:
                return 0
            spaces = []
            try:
                slots = _aligned_slots(textpage, native.page_box, native.text, spaces)
            except ValueError:  # a character slot PDFium cannot read
                return None
        finally:
            textpage.close()
    finally:
        page.close()
    if slots and not spaces and all(slot is None for slot in slots):  # the replay did not reproduce the text
        return None
    # A supplementary character has two slots and is one occurrence.
    found = sum(not unmapped.isdisjoint(slot if isinstance(slot, tuple) else (slot,)) for slot in slots)
    return found + len(unmapped.intersection(spaces))


def _visual_blocks(visuals, number, writer, blocks):
    """Requested crops, then recognized text under its own notice; each block keeps its place in the page frame."""
    for box, whole, png in visuals.figures:
        if png is not None:
            blocks.append(writer.figure(png, number, box, whole))
    if visuals.texts:
        blocks.append(writer.block(_notice(number, "the next text was recognized in image content (OCR); it is not "
                                                   "native text and its reading order is not verified"),
                                   number, "notice", "generated"))
    for lines, box in visuals.texts:
        blocks.append(writer.block("\n".join(_escape(line) for line in lines), number, "text", "ocr", box))


def _gap_notices(issues, number, writer, blocks, private=0, unmapped: int | None = 0):
    counts = {"private_use_characters": private, "unmapped_characters": unmapped}
    for issue in sorted(issues & set(_GAPS)):
        count = counts.get(issue, 0)  # None: there are some, their number is unknown
        one = count == 1
        characters = f"{'some' if count is None else count} character{'' if one else 's'}"
        what = _GAPS[issue].format(characters=characters, stand="stands" if one else "stand",
                                   they="it" if one else "they", them="it" if one else "them")
        blocks.append(writer.block(_notice(number, what), number, "notice", "generated"))


_GAPS = {
    "no_native_text": "the page has no native text and no text was recognized; it is not known to be blank",
    "visual_content_omitted": "image content on this page is not preserved; at most text recognized in it is given",
    "ocr_native_conflict": "text recognized in an image differs from the native text at the same place; both are kept",
    "ocr_uncertain": "some text in image content could not be recognized reliably; it is missing or may be wrong",
    "ocr_layout_unresolved": "text recognized side by side may be a table or columns; no cell or row is claimed",
    "form_fields_unconverted": "form fields on this page are not converted",
    "private_use_characters": "{characters} can only be shown by the document's font",
    "unmapped_characters": "the PDF does not say reliably which text {characters} {stand} for; {they} can be wrong here, "
                           "compare {them} with the original",
    "unknown_observation": "the page content could not be fully inventoried",
    "position_incomplete": "some native text positions are unknown",
    "metadata_incomplete": "some page metadata could not be read",
    "heading_unresolved": "a bookmarked heading could not be confirmed and is kept as plain text",
    "table_unresolved": "a table's cell structure is unresolved; its text is not given as a table or rows",
    "raised_digits_unmarked": "digits printed raised could not be placed in this text with certainty; not all are marked",
}


def _notice(number, what):
    return f"*Conversion notice (PDF page {number}): {what}.*"


def _page(number, status, method, issues, blocks, extra=()):
    return {"pdf_page": number, "status": status, "method": method, "engines": ["pdfium", *extra],
            "issues": sorted(issues), "blocks": blocks}


def _native_places(parsed, native, frame):
    """{id(item): (start, end)} in the native text for each LiteParse item whose text stands exactly once inside
    the item's own box and is claimed by no other item. Empty for a page without a line-end hyphen."""
    if frame is None or LINE_HYPHEN not in native.text:
        return {}
    # LiteParse writes thin and no-break spaces as plain ones; one for one, so the offsets stay native.
    plain, places = re.sub(r"\s", " ", native.text.replace(LINE_HYPHEN, "-")), {}
    offsets = itertools.accumulate((len(char.encode("utf-8")) for char in native.text), initial=0)
    at = {byte: n for n, byte in enumerate(offsets)}
    spans = [tuple(at[byte] for byte in s["byte_range"]) for s in native.spans]  # disjoint, in text order
    starts = [start for start, _ in spans]
    centers = sorted(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, k) for k, s in enumerate(native.spans) if (b := s["box"]))
    for item in parsed.text_items:
        value, box = re.sub(r"\s", " ", item.text.strip()), _pdf_box(item, frame)
        if not value or box is None:
            continue
        across = centers[bisect_left(centers, (box[0],)):bisect_right(centers, box[2], key=lambda c: c[0])]
        inside = {k for _, y, k in across if box[1] <= y <= box[3]}
        found = []
        for k in inside:  # spans hold every character but whitespace, so the text starts in one of them
            first, stop = spans[k][0], spans[k][1] - 1 + len(value)
            while len(found) < 2 and (start := plain.find(value, first, stop)) >= 0:
                end, first = start + len(value), start + 1
                if all(n in inside for n in range(k, bisect_left(starts, end))):
                    found.append((start, end))
        if len(found) == 1:
            places[id(item)] = found[0]
    claims = Counter(n for place in places.values() for n in range(*place))
    return {i: place for i, place in places.items() if all(claims[n] == 1 for n in range(*place))}


def _native_text(item, text, places):
    """The item's text, with the native line-end hyphens where its place is known."""
    if id(item) not in places:
        return item.text
    pairs = zip(text[slice(*places[id(item)])], item.text.strip(), strict=True)
    return "".join(LINE_HYPHEN if there == LINE_HYPHEN else char for there, char in pairs)


def _structure(parsed, text, places, tables):
    """([(block, column groups)], False) when LiteParse's blocks account for exactly the native text in a checkable
    order, else (None, whether a table is the cause). A verified table replaces the blocks of its items as
    (table, None) at its first block; a block mixing table and other items is unclear. A rule or figure without
    text is none: visible image content is read separately."""
    owner = {k: t for t in tables for k in t["items"]}
    items, blocks = parsed.text_items, parsed.blocks
    if blocks is None or not items:
        return None, False
    plain = text.replace(LINE_HYPHEN, "-")
    flat = _words(plain)
    if (Counter(c for c in plain if not c.isspace()) != Counter(c for i in items for c in i.text if not c.isspace())
            or any(_words(i.text) not in flat for i in items)
            or sorted(k for b in blocks for k in b.text_item_indices) != list(range(len(items)))):
        return None, False  # dropped, invented or doubly assigned text
    result, previous = [], None
    placed = set()
    for block in blocks:
        members = [items[k] for k in block.text_item_indices]
        if block.kind in ("rule", "figure") and not members and not block.text:
            continue
        claims = {id(owner.get(k)) for k in block.text_item_indices}
        if owner and claims != {id(None)}:
            if len(claims) != 1 or id(None) in claims:
                return None, True  # a block straddling a verified table's edge
            table = owner[block.text_item_indices[0]]
            top = min(item.y for item in members)
            if previous is not None and top < previous - _ORDER_SLACK:
                return None, False
            previous = top
            if id(table) not in placed:
                placed.add(id(table))
                result.append((table, None))
            continue
        if not members or block.text is None:
            return None, False
        top = min(item.y for item in members)
        if previous is not None and top < previous - _ORDER_SLACK:
            return None, False  # e.g. separate column blocks
        previous = top
        groups = _columns(members)
        shown = [item for group in groups for item in group if item.text.strip()]
        if LINE_HYPHEN in text and any(id(i) not in places and "-" in i.text.strip()[:-1] for i in shown):
            return None, False  # that hyphen may be a line end the item does not show
        measured = _joined(shown, text, places)
        # LiteParse keeps a list item's marker apart from the block text; the emitted text comes from the items.
        if (not reads_as(measured, _words(block.text)) and not (block.kind == "list_item" and reads_as(
                measured.removeprefix(_words(block.marker or "") + " "), _words(block.text)))):
            return None, False  # LiteParse and the measured columns disagree
        result.append((block, groups))
    return result, False


def reads_as(native, other):
    """True when ``other`` is the native words; only at a native line-end hyphen may it join the line parts."""
    if native == other:
        return True
    first, *rest = native.split(LINE_HYPHEN)
    ends = {len(first)} if other.startswith(first) else set()  # where in ``other`` the parts so far can end
    for part in rest:
        starts = {end + len(joint) for end in ends for joint in ("", "-", "- ") if other.startswith(joint, end)}
        ends = {start + len(part) for start in starts if other.startswith(part, start)}
    return len(other) in ends


def _joined(items, text, places):
    """The items' words; a line-end hyphen joins two items only where they adjoin at it in the native text."""
    out = ""
    for item, following in itertools.pairwise([*items, None]):
        value = _words(_native_text(item, text, places))
        if value.endswith(LINE_HYPHEN):
            if id(following) in places and places[id(following)][0] == places[id(item)][1]:
                out += value
                continue
            value = value[:-1] + "-"
        out += value + " "
    return out.rstrip(" ")


def _columns(items):
    """Items split at vertical gutters (x ranges that no item crosses), left to right, each top-down."""
    groups = []  # [left, right, items]
    for item in sorted(items, key=lambda i: i.x):
        if groups and item.x <= groups[-1][1]:
            groups[-1][1] = max(groups[-1][1], item.x + item.width)
            groups[-1][2].append(item)
        else:
            groups.append([item.x, item.x + item.width, [item]])
    return [sorted(group, key=lambda i: (i.y, i.x)) for _, _, group in groups]


def _drawn_lines(document, index):
    """The page's drawn horizontal and vertical lines; none when they cannot be read."""
    try:
        page = document.get_page(index)
        try:
            return drawn_lines(page)
        finally:
            page.close()
    except Exception:
        return [], []


def _frame(native, parsed):
    """The unrotated effective page box when LiteParse's page frame is that box, else None."""
    box = native.page_box
    if (parsed is None or box is None or native.rotation != 0
            or abs(parsed.width - (box[2] - box[0])) > FRAME_SLACK
            or abs(parsed.height - (box[3] - box[1])) > FRAME_SLACK):
        return None
    return tuple(box)


def _pdf_box(item, frame):
    """The item's box in PDF units clipped to the page box; None when unknown or entirely off the page."""
    if frame is None:
        return None
    left, top = frame[0], frame[3]
    box = _clip((left + item.x, top - item.y - item.height, left + item.x + item.width, top - item.y), frame)
    return None if box is None else list(box)


def _heading(b, native, number, writer, marks):
    """The confirmed bookmark's own native lines as one Markdown line."""
    b["written"] = True
    raw = native.text.encode("utf-8")
    lines = (marks.put(raw[slice(*line)].decode("utf-8"), *line) for line in b["place"])
    title = _words(" ".join(lines).replace(LINE_HYPHEN, "-"))
    body = "#" * min(b["depth"], 6) + " " + _escape(title)
    boxes = [_native_box(native, *line) for line in b["place"]]
    body = re.sub(r"(?<= )(#+)$", r"\\\1", body)  # not a closing sequence
    return writer.block(body, number, "heading", "native", _union(boxes),
                        [list(line) for line in b["place"]])


def _runs(groups, heading_of):
    """(bookmark, its parts) or (None, consecutive other parts of one group), in order."""
    parts = ((heading_of(part), n, part) for n, group in enumerate(groups) for part in group)
    for _, run in itertools.groupby(parts, key=lambda p: (id(p[0]), None if p[0] else p[1])):
        run = list(run)
        yield run[0][0], [part for _, _, part in run]


def _placed_as(found):
    """{piece key: bookmark} from (bookmark, the keys of the pieces that make up its heading)."""
    return {key: b for b, keys in found for key in keys}


def _title_starts(placed, native):
    """(bookmark, first byte of each native span of its lines)."""
    return ((b, [s["byte_range"][0] for line in b["place"] for s in _native_spans(native, *line)]) for b in placed)


def _in_structure(placed, structure, items, native, frame):
    """{id(item): bookmark} for the headings that lie whole and unbroken in the order of one LiteParse block. Their
    items are found by position, so equal text elsewhere on the page or in a verified table is never taken for them."""
    if not placed or frame is None:
        return {}
    at = {id(item): (n, k) for n, (_, groups) in enumerate(structure)
          for k, item in enumerate(itertools.chain.from_iterable(groups or ()))}
    rows = sorted(((box[1] + box[3]) / 2, k, box) for k, item in enumerate(items) if (box := _pdf_box(item, frame)))
    raw, found = native.text.encode("utf-8"), []
    for b in placed:
        members = {}
        for line in b["place"]:
            left, low, right, high = _native_box(native, *line)
            row = rows[bisect_left(rows, (low,)):bisect_right(rows, (high, len(items)))]
            members.update((k, items[k]) for _, k, box in row if left <= (box[0] + box[2]) / 2 <= right)
        members = sorted(members.values(), key=lambda item: at.get(id(item), (-1, 0)))
        title = "".join(raw[slice(*line)].decode("utf-8") for line in b["place"]).replace(LINE_HYPHEN, "-")
        if (_unbroken([at.get(id(item)) for item in members])
                and "".join("".join(item.text for item in members).split()) == "".join(title.split())):
            found.append((b, [id(item) for item in members]))
    return _placed_as(found)


def _unbroken(places):
    """True for consecutive (container, position) places in one container."""
    return bool(places) and None not in places and places == [(places[0][0], places[0][1] + k)
                                                              for k in range(len(places))]


def _native_spans(native, start, end):
    first, last = (bisect_left(native.spans, at, key=lambda s: s["byte_range"][0]) for at in (start, end))
    return native.spans[first:last]


def _native_box(native, start, end):
    return _union([s["box"] for s in _native_spans(native, start, end)])


def _native_range(text, value):
    """UTF-8 byte range of ``value`` in the native page text when it occurs exactly once, else None."""
    first = text.find(value)
    if first < 0 or text.find(value, first + 1) >= 0:
        return None
    start = len(text[:first].encode("utf-8"))
    return [start, start + len(value.encode("utf-8"))]


def _native_lines(text):
    lines = re.split(r"\r\n|\r|\n", text.replace(LINE_HYPHEN, "-\n"))
    return "\n".join(_escape(line) for line in lines if line.strip())


def _escape(line):
    """Literal source text that cannot open Markdown or HTML constructs. Raised marks move no backslash."""
    line = _INLINE.sub(r"\\\1", line.strip())
    bare = raised.unmarked(line)
    if marker := _ORDERED.match(bare):  # escape the marker punctuation; a backslash before a digit would show
        return raised.escaped(line, marker.end())
    return raised.escaped(line, 0) if _LINE_START.match(bare) else line


def _finish(data, staging, created, pages, items, engines, assets):
    digest = hashlib.sha256(data).hexdigest()
    tool = version("knowflake-convert")
    mapping = {
        "schema_version": 1,
        "original_sha256": digest,
        "capture_scope": "full",
        "extraction": {"tool": "knowflake-convert", "version": tool},
        "coverage": {"page_count": len(pages), "pages": [
            {"pdf_page": p["pdf_page"], "status": p["status"], "method": p["method"], "issues": p["issues"]}
            for p in pages]},
        "items": items,
    }
    complete = all(p["status"] in ("text", "visual_only", "blank") for p in pages)
    report = {
        "schema_version": 1,
        "kind": "pdf_conversion",
        "status": "ok" if complete else "partial",
        "source_sha256": digest,
        "page_count": len(pages),
        "engines": [{"name": "pdfium", "version": str(pypdfium2.PDFIUM_INFO.version),
                     "binding": "pypdfium2", "binding_version": version("pypdfium2")}] + engines,
        "pages": pages,
        "assets": assets,
    }
    for name, record in (("mapping.json", mapping), ("report.json", report)):
        path = staging / name
        with path.open("x", encoding="utf-8", newline="\n") as out:
            created.append(path)
            out.write(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    return report
