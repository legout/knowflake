"""Digital reading copy of one PDF snapshot in private staging (Spec 0006 C1-C6, Plan step 2).

PDFium supplies the page inventory and the native text of record; LiteParse (OCR off) supplies layout
blocks. Its blocks are used only after their page identity, text and order are checked against PDFium;
anything that does not check out keeps native order and becomes a visible, intake-visible gap.
"""

import contextlib
import csv
import hashlib
import io
import json
import re
from collections import Counter
from importlib.metadata import version
from pathlib import Path

import pypdfium2
import pypdfium2.raw as pdfium_c

from .analysis import (
    _candidates,
    _clip,
    _eligible,
    _HeadingEvidence,
    _native_chars,
    _page_box,
)
from .extraction import extract_page
from .inspection import (
    _FORM_DEPTH,
    InspectionError,
    _inspect_bytes,
    _open_document,
    _read_snapshot,
    _words,
)
from .review import Reviewer
from .tables import DISPUTE, RuledTables, find_tables

_KNOWN_ANNOT, _LAST_ANNOT = pdfium_c.FPDF_ANNOT_TEXT, pdfium_c.FPDF_ANNOT_REDACT  # PDFium's named subtypes
_BATCH = 16  # pages LiteParse materializes at once
_ORDER_SLACK = 0.5  # points a following block's top may sit above the previous one
_INLINE = re.compile(r"([\\`*_\[\]<>&|~])")
_LINE_START = re.compile(r"[#>+=-]")
_ORDERED = re.compile(r"\d+(?=[.)](?:\s|$))")  # digits of an ordered-list marker, not of a decimal value


def stage_pdf(source, staging_directory, *, artifacts_path=None):
    """Write document.md, mapping.json and report.json for ``source`` into an existing private directory.

    ``artifacts_path`` is the local directory of staged Docling layout and table models; it is read only
    when a page needs a second opinion (internal, not a public setting)."""
    data = _read_snapshot(source)
    staging = Path(staging_directory)
    created = []
    ruled = RuledTables(data)
    try:
        return _stage(data, staging, created, Reviewer(data, artifacts_path), ruled)
    except BaseException as error:
        for path in reversed(created):  # files before the directories this conversion created
            with contextlib.suppress(OSError):
                path.rmdir() if path.is_dir() else path.unlink(missing_ok=True)
        if isinstance(error, (InspectionError, KeyboardInterrupt, SystemExit)):
            raise
        raise InspectionError("conversion_failed") from None
    finally:
        ruled.close()


def _stage(data, staging, created, reviewer, ruled):
    document = _open_document(data)
    try:
        page_count = len(document)
        inventory = _inventory(document, page_count)  # refuses attachments before any external parser
        try:
            from liteparse.parser import LiteParse
            from liteparse.types import ParseError
        except ImportError:
            raise InspectionError("cpu_unavailable") from None
        bookmarks = _bookmarks(data, document, page_count)
        parser = LiteParse(ocr_enabled=False, quiet=True, extract_blocks=True, normalize_punctuation=False,
                           keep_headers_footers=True, preserve_very_small_text=True)
        target = staging / "document.md"
        with target.open("xb") as out:
            created.append(target)
            writer = _Writer(out, staging, created)
            pages = []
            try:
                for start, results in _batches(parser, data, page_count):
                    for offset, parsed in enumerate(results):
                        index = start - 1 + offset
                        pages.append(_convert_page(document, index, parsed, inventory[index],
                                                   [b for b in bookmarks if b["page"] == index], writer,
                                                   reviewer, ruled))
            except ParseError:
                raise InspectionError("conversion_failed") from None
    finally:
        document.close()
    if not any(block["method"] == "native" for page in pages for block in page["blocks"]):
        raise InspectionError("no_usable_content")
    engines = [e for e in (ruled.engine, reviewer.engine) if e]
    return _finish(data, staging, created, pages, writer.items, engines, writer.assets)


def _inventory(document, page_count):
    """Per page (images, widgets, objects, paths) or None where unknown; any attachment, or doubt about one, refuses."""
    if pdfium_c.FPDFDoc_GetAttachmentCount(document) != 0:
        raise InspectionError("unsupported_input")
    inventory = []
    for index in range(page_count):
        try:
            page = document.get_page(index)
        except Exception:
            raise InspectionError("unsupported_input") from None  # its annotations cannot be checked
        try:
            count = pdfium_c.FPDFPage_GetAnnotCount(page)
            if count < 0:
                raise InspectionError("unsupported_input")
            widgets = 0
            for i in range(count):
                annot = pdfium_c.FPDFPage_GetAnnot(page, i)
                if not annot:
                    raise InspectionError("unsupported_input")
                try:
                    subtype = pdfium_c.FPDFAnnot_GetSubtype(annot)
                finally:
                    pdfium_c.FPDFPage_CloseAnnot(annot)
                if subtype == pdfium_c.FPDF_ANNOT_FILEATTACHMENT or not _KNOWN_ANNOT <= subtype <= _LAST_ANNOT:
                    raise InspectionError("unsupported_input")  # a file annotation, or a subtype PDFium cannot name
                widgets += subtype == pdfium_c.FPDF_ANNOT_WIDGET
            try:
                objects = list(page.get_objects(max_depth=_FORM_DEPTH))
                images = sum(obj.type == pdfium_c.FPDF_PAGEOBJ_IMAGE for obj in objects)
                paths = sum(obj.type == pdfium_c.FPDF_PAGEOBJ_PATH for obj in objects)
                inventory.append((images, widgets, len(objects), paths))
            except Exception:
                inventory.append(None)
        finally:
            page.close()
    return inventory


def _bookmarks(data, document, page_count):
    """Outline entries with ``supported``: strictly corroborated (I4), or a unique exact L4 candidate in the
    page body without repeated-margin, parent or unchecked conflicts.

    Decoded characters live one page at a time; only compact evidence (page boxes, margin-line counts and
    target-band matches) persists across pages."""
    evidence = {}
    outline = _inspect_bytes(data, evidence)["outline"]  # the same snapshot bytes
    bookmarks = evidence["bookmarks"]
    eligible = _eligible(outline, bookmarks)
    headings = _HeadingEvidence(outline, bookmarks, eligible)
    for index in range(page_count) if eligible else ():
        with contextlib.suppress(Exception):  # a missing page leaves its candidates unchecked, never accepted
            page = document.get_page(index)
            try:
                box = _page_box(page)
                textpage = page.get_textpage()
                try:
                    headings.add(index, box, _native_chars(textpage, box))
                finally:
                    textpage.close()
            finally:
                page.close()
    candidates = {c["outline_index"] - 1: c for c in _candidates(outline, bookmarks, eligible, headings, page_count, set())}
    for i, (entry, b) in enumerate(zip(outline, bookmarks, strict=True)):
        c = candidates.get(i)
        b["supported"] = entry["support"] == "corroborated" or (
            c is not None and c["match"] == "exact" and set(c["conflicts"]) <= {"additional_lines"})
    return bookmarks


def _batches(parser, data, page_count):
    """(first page, [parsed page or None per page]) in physical order; every page is accounted for once.

    A page LiteParse does not return under its own number inside its batch (missing, duplicated, out of
    range, capped) yields None; a malformed batch range is fatal rather than guessed."""
    expected = 1
    for batch in parser.parse_batches(data, batch_size=_BATCH):
        start, end = batch.start_page, batch.end_page
        if (batch.total_pages != page_count or start != expected or not start <= end <= page_count
                or end - start + 1 > _BATCH):
            raise InspectionError("conversion_failed")
        claims = Counter(page.page_num for page in batch.result.pages)
        found = {page.page_num: page for page in batch.result.pages if claims[page.page_num] == 1}
        yield start, [found.get(number) for number in range(start, end + 1)]
        expected = end + 1
    if expected <= page_count:  # a silent page cap or early stop
        yield expected, [None] * (page_count - expected + 1)


class _Writer:
    """Appends blocks to the reading copy and records their final UTF-8 byte ranges."""

    def __init__(self, out, staging, created):
        self.out, self.offset, self.items = out, 0, []
        self.staging, self.created, self.assets = staging, created, []

    def block(self, text, pdf_page, kind, method, box=None, native=None):
        encoded = text.encode("utf-8")
        start, end = self.offset, self.offset + len(encoded)
        self.out.write(encoded + b"\n\n")
        self.offset = end + 2
        self.items.append({"kind": "text", "byte_range": [start, end], "locations": [{"pdf_page": pdf_page}]})
        return {"kind": kind, "method": method, "byte_range": [start, end], "box": box, "native_byte_ranges": native}

    def table(self, table, pdf_page):
        """A verified table as a Markdown table and tables/NNNN.csv (reading-order ordinal) with its rows."""
        rows = table["rows"]
        cells = ["| " + " | ".join(_INLINE.sub(r"\\\1", v) for v in row) + " |" for row in rows]
        cells.insert(1, "|" + " --- |" * len(rows[0]))
        block = self.block("\n".join(cells), pdf_page, "table", "native", table["box"], table["spans"])
        folder = self.staging / "tables"
        if not self.assets:
            folder.mkdir()
            self.created.append(folder)
        path = f"tables/{len(self.assets) + 1:04d}.csv"
        buffer = io.StringIO()
        csv.writer(buffer, lineterminator="\n").writerows(rows)
        data = buffer.getvalue().encode("utf-8")
        with (self.staging / path).open("xb") as out:
            self.created.append(self.staging / path)
            out.write(data)
        self.assets.append({"path": path, "type": "table", "sha256": hashlib.sha256(data).hexdigest()})
        self.items.append({"kind": "table", "path": path, "locations": [{"pdf_page": pdf_page}],
                           "rows": [{"row": r, "locations": [{"pdf_page": pdf_page}]} for r in range(1, len(rows))]})
        return block


def _convert_page(document, index, parsed, inventory, bookmarks, writer, reviewer, ruled):
    number = index + 1
    native = extract_page(document, index)
    issues, reasons, outcome = set(), set(), None
    blocks = [writer.block(f"<!-- pdf_page: {number} -->", number, "page_marker", "generated")]
    if native.status == "failed":
        issues.add("native_text_unavailable")
        blocks.append(writer.block(_notice(number, "native text could not be read; no text is given"),
                                   number, "notice", "generated"))
        return _page(number, "failed", "unknown", issues, reasons, blocks)
    text = native.text or ""
    issues.update(i for i in native.issues if i != "no_native_text")
    if inventory is None:
        issues.add("unknown_observation")
    else:
        images, widgets, objects, _ = inventory
        if images:
            issues.add("visual_content_omitted")
        if widgets:
            issues.add("form_fields_unconverted")
    if not text.strip():
        if inventory is not None and inventory[2] == 0 and not inventory[1] and not issues:
            return _page(number, "blank", "native", issues, reasons, blocks)
        issues.add("no_native_text")
        blocks.append(writer.block(_notice(number, "the page has no native text; its content is not converted"),
                                   number, "notice", "generated"))
        return _page(number, "partial", "native", issues, reasons, blocks)

    frame = _frame(native, parsed)
    tables, extra = [], []
    if parsed is not None:
        candidates = []
        if inventory is None or inventory[3]:  # pdfplumber only where drawn paths could form a ruled grid
            candidates = ruled.candidates(index, native.page_box)
            extra.append("pdfplumber")
        tables, dispute = find_tables(parsed, frame, native, candidates)
        if dispute:
            reasons.add(dispute)
    structure, reason = _structure(parsed, text, tables) if parsed is not None else (None, "page_unaccounted")
    opinion = None
    if structure is None or reasons:
        if structure is None and DISPUTE not in reasons:  # an unverified table block also fails the body check
            reasons.add(reason)
        structure = None  # reviewed pages claim no table, whatever the outcome
        opinion = reviewer.review(number, native)  # one targeted second opinion for all triggers; no retry
        if DISPUTE in reasons:
            opinion = None  # a validated opinion is text only: it never evidences a cell/header association
            issues.add("table_unresolved")
        outcome = "unresolved" if opinion is None else "resolved"
    if opinion is not None:
        for value, box, spans in opinion:
            blocks.append(writer.block(_escape(" ".join(value.split())), number, "text", "native", box, spans))
    elif structure is None:
        issues.add("structure_unresolved")
        blocks.append(writer.block(_notice(number, "layout structure is unresolved; text follows native order"),
                                   number, "notice", "generated"))
        lines = [_escape(line) for line in re.split(r"\r\n|\r|\n", text) if line.strip()]
        blocks.append(writer.block("\n".join(lines), number, "text", "native", list(native.page_box), None))
    else:
        grounded, unresolved = _grounded_headings(structure, bookmarks, frame)
        if unresolved:
            issues.add("heading_unresolved")
        for block, groups in structure:
            if isinstance(block, dict):
                blocks.append(writer.table(block, number))
                continue
            heading = grounded.get(id(block))
            for group in groups:
                box = _union([_pdf_box(item, frame) for item in group])
                spans = [_native_range(text, item.text) for item in group]
                spans = None if None in spans else spans
                if heading:
                    body = "#" * min(heading, 6) + " " + _escape(" ".join(item.text.strip() for item in group))
                    blocks.append(writer.block(body, number, "heading", "native", box, spans))
                else:
                    body = "\n".join(_escape(item.text) for item in group if item.text.strip())
                    blocks.append(writer.block(body, number, "text", "native", box, spans))
    for issue in sorted(issues & set(_GAPS)):
        blocks.append(writer.block(_notice(number, _GAPS[issue]), number, "notice", "generated"))
    return _page(number, "partial" if issues else "text", "native", issues, reasons, blocks, outcome, extra)


_GAPS = {
    "visual_content_omitted": "image content on this page is not converted",
    "form_fields_unconverted": "form fields on this page are not converted",
    "unknown_observation": "the page content could not be fully inventoried",
    "position_incomplete": "some native text positions are unknown",
    "metadata_incomplete": "some page metadata could not be read",
    "heading_unresolved": "a bookmarked heading could not be confirmed and is kept as plain text",
    "table_unresolved": "a table's cell structure is unresolved; its text is not given as a table or rows",
}


def _notice(number, what):
    return f"*Conversion notice (PDF page {number}): {what}.*"


def _page(number, status, method, issues, reasons, blocks, outcome=None, extra=()):
    engines = ["pdfium"] if status in ("failed", "blank") or "no_native_text" in issues else ["pdfium", "liteparse"]
    engines += extra
    if outcome is not None:
        engines.append("docling")
    return {"pdf_page": number, "status": status, "method": method, "engines": engines, "issues": sorted(issues),
            "second_pass_reasons": sorted(reasons), "second_pass": outcome or "not_needed", "blocks": blocks}


def _structure(parsed, text, tables=()):
    """[(block, column groups)] when LiteParse's blocks account for exactly the native text in a checkable
    order, else (None, reason). A verified table replaces the blocks of its items as (table, None) at its
    first block; a block mixing table and other items, or a text-free rule elsewhere, stays a dispute."""
    owner = {k: t for t in tables for k in t["items"]}
    items, blocks = parsed.text_items, parsed.blocks
    if blocks is None or not items:
        return None, "page_unaccounted"
    flat = _words(text)
    if (Counter(c for c in text if not c.isspace()) != Counter(c for i in items for c in i.text if not c.isspace())
            or any(_words(i.text) not in flat for i in items)
            or sorted(k for b in blocks for k in b.text_item_indices) != list(range(len(items)))):
        return None, "page_unaccounted"  # dropped, invented or doubly assigned text
    result, previous = [], None
    placed = set()
    for block in blocks:
        members = [items[k] for k in block.text_item_indices]
        if tables and block.kind == "rule" and not members:
            continue  # a drawn rule carries no text; on a page with a verified table it is the table's grid
        claims = {id(owner.get(k)) for k in block.text_item_indices}
        if owner and claims != {id(None)}:
            if len(claims) != 1 or id(None) in claims:
                return None, DISPUTE  # a block straddling a verified table's edge
            table = owner[block.text_item_indices[0]]
            top = min(item.y for item in members)
            if previous is not None and top < previous - _ORDER_SLACK:
                return None, "reading_order_conflict"
            previous = top
            if id(table) not in placed:
                placed.add(id(table))
                result.append((table, None))
            continue
        if not members or block.text is None:
            return None, "page_unaccounted"
        top = min(item.y for item in members)
        if previous is not None and top < previous - _ORDER_SLACK:
            return None, "reading_order_conflict"  # e.g. separate column blocks: left to review
        previous = top
        groups = _columns(members)
        measured = _words(" ".join(item.text for group in groups for item in group))
        # LiteParse drops a list item's marker from the block text; the emitted text comes from the items.
        if block.kind == "list_item" and _words(block.text) != measured:
            measured = measured.partition(" ")[2]
        if _words(block.text) != measured:
            return None, "reading_order_conflict"  # LiteParse and the measured columns disagree
        result.append((block, groups))
    return result, None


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


def _frame(native, parsed):
    """The unrotated effective page box when LiteParse's page frame is that box, else None."""
    box = native.page_box
    if (parsed is None or box is None or native.rotation != 0
            or abs(parsed.width - (box[2] - box[0])) > 0.01 or abs(parsed.height - (box[3] - box[1])) > 0.01):
        return None
    return tuple(box)


def _pdf_box(item, frame):
    """The item's box in PDF units clipped to the page box; None when unknown or entirely off the page."""
    if frame is None:
        return None
    left, top = frame[0], frame[3]
    box = _clip((left + item.x, top - item.y - item.height, left + item.x + item.width, top - item.y), frame)
    return None if box is None else list(box)


def _union(boxes):
    if not boxes or None in boxes:
        return None
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _grounded_headings(structure, bookmarks, frame):
    """({id(block): depth}, unresolved) for LiteParse headings that match exactly one natively supported, positioned
    bookmark of this page inside its destination band (I4: y - 33 to y + 8); a font-size guess alone is no heading.
    ``unresolved`` is true when an unconfirmed bookmark's title appears on the page as plain text."""
    grounded, unresolved = {}, False
    structure = [(block, groups) for block, groups in structure if groups is not None]  # tables hold no headings
    for b in bookmarks:
        if b["y"] is None or not b["supported"]:
            title = _words(b["title"])
            unresolved = unresolved or any(_words(block.text) == title or any(_words(i.text) == title for g in groups
                                                                             for i in g) for block, groups in structure)
            continue
        low, high = b["y"] - 33, b["y"] + 8
        hits = []
        for block, groups in structure:
            if block.kind != "heading" or len(groups) != 1 or _words(block.text) != _words(b["title"]):
                continue
            box = _union([_pdf_box(item, frame) for item in groups[0]])
            if box is not None and box[1] <= high and box[3] >= low:
                hits.append(block)
        if len(hits) == 1 and sum(_words(o["title"]) == _words(b["title"]) for o in bookmarks) == 1:
            grounded[id(hits[0])] = b["depth"]
    return grounded, unresolved


def _native_range(text, value):
    """UTF-8 byte range of ``value`` in the native page text when it occurs exactly once, else None."""
    first = text.find(value)
    if first < 0 or text.find(value, first + 1) >= 0:
        return None
    start = len(text[:first].encode("utf-8"))
    return [start, start + len(value.encode("utf-8"))]


def _escape(line):
    """Literal source text that cannot open Markdown or HTML constructs."""
    line = _INLINE.sub(r"\\\1", line.strip())
    if marker := _ORDERED.match(line):  # escape the marker punctuation; a backslash before a digit would show
        return line[:marker.end()] + "\\" + line[marker.end():]
    return "\\" + line if _LINE_START.match(line) else line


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
    complete = all(p["status"] in ("text", "blank") for p in pages)
    report = {
        "schema_version": 1,
        "kind": "pdf_conversion",
        "status": "ok" if complete else "partial",
        "source_sha256": digest,
        "page_count": len(pages),
        "engines": [{"name": "pdfium", "version": str(pypdfium2.PDFIUM_INFO.version),
                     "binding": "pypdfium2", "binding_version": version("pypdfium2")},
                    {"name": "liteparse", "version": version("liteparse")}] + engines,
        "pages": pages,
        "assets": assets,
    }
    for name, record in (("mapping.json", mapping), ("report.json", report)):
        path = staging / name
        with path.open("x", encoding="utf-8", newline="\n") as out:
            created.append(path)
            out.write(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    return report
