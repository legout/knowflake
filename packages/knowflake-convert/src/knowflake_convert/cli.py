"""Command line: ``knowflake-convert {inspect,analyze} FILE [--json]``,
``knowflake-convert extract FILE [--pages LIST] [--characters] [--json | --jsonl]`` and
``knowflake-convert convert FILE --output DIR [--images] [--json]``."""

import argparse
import json
import os
import re
import sys
import warnings
from typing import NoReturn

from .analysis import analyze_pdf
from .conversion import convert_pdf
from .extraction import extract_pdf
from .inspection import REMEDIES, InspectionError, inspect_pdf

_RANGE = re.compile(r"([0-9]+)(?:-([0-9]+))?")
_HEADER = ("schema_version", "kind", "source_sha256", "page_count", "selected_pages", "characters", "extractor",
           "outline")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="knowflake-convert", description="Inspect, extract and convert local PDFs offline.")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="report physical pages and observations of one local PDF")
    inspect.add_argument("file", help="local PDF file")
    inspect.add_argument("--json", action="store_true", help="print the report as one JSON object")
    analyze = commands.add_parser("analyze", help="add measured page regions and heading evidence to the inspection")
    analyze.add_argument("file", help="local PDF file")
    analyze.add_argument("--json", action="store_true", help="print the report as one JSON object")
    extract = commands.add_parser("extract", help="stream native page text with positions of one local PDF")
    extract.add_argument("file", help="local PDF file")
    extract.error = lambda message: _usage_error(extract, message)
    extract.add_argument("--pages", type=_page_ranges, action=_Once,
                         help="physical pages to extract, e.g. 3,5-7 (default: all)")
    extract.add_argument("--characters", action="store_true", help="add one position record per code point")
    modes = extract.add_mutually_exclusive_group()
    modes.add_argument("--json", action="store_true", help="print the result as one JSON object")
    modes.add_argument("--jsonl", action="store_true", help="print header, page and summary records, one per line")
    convert = commands.add_parser("convert", help="write a portable reading copy of one local PDF to a new folder")
    convert.add_argument("file", help="local PDF file")
    convert.error = lambda message: _usage_error(convert, message)
    convert.add_argument("--output", required=True, metavar="DIR", help="new folder in an existing directory")
    convert.add_argument("--images", action="store_true", help="keep PNG renderings of visible image regions")
    convert.add_argument("--json", action="store_true", help="print the report as one JSON object")
    args, extra = parser.parse_known_args(argv)
    if args.command in ("extract", "convert"):
        command, run = (extract, _extract) if args.command == "extract" else (convert, _convert)
        if extra:  # e.g. a shell glob matching two files; never echo the strings
            command.error("unrecognized arguments")
        return run(args, command)
    if extra:
        parser.error("unrecognized arguments: " + " ".join(extra))

    run, kind, describe = ((inspect_pdf, "pdf_inspection", summary) if args.command == "inspect"
                           else (analyze_pdf, "pdf_analysis", analysis_summary))
    try:
        report = run(args.file)
    except InspectionError as error:
        if args.json:
            print(json.dumps({"schema_version": 1, "kind": kind, "status": "error", "code": error.code}))
        else:
            print(f"error: {error.code}: {REMEDIES[error.code]}", file=sys.stderr)
        return 1
    print(json.dumps(report) if args.json else describe(report))
    return 0 if report["status"] == "ok" else 1


def _usage_error(parser: argparse.ArgumentParser, message: str) -> NoReturn:
    """Usage and argparse's own wording, but never user-supplied strings (paths, option values)."""
    head, _, tail = message.partition(": ")
    if head.startswith("argument ") and ("'" in tail or '"' in tail):
        message = head + ": invalid value"
    elif not (head.startswith("argument ") or head == "the following arguments are required"):
        message = "unrecognized or invalid arguments"
    parser.print_usage(sys.stderr)
    parser.exit(2, f"{parser.prog}: error: {message}\n")


class _Once(argparse.Action):
    """The contract takes one comma-separated list; a repeated option would silently drop one."""

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"argument {option_string}: give one comma-separated list, not repeated options")
        setattr(namespace, self.dest, values)


def _page(digits):
    digits = digits.lstrip("0") or "0"
    # Beyond any physical page count: avoids int()'s digit limit; the document check rejects it.
    return int(digits) if len(digits) < 19 else 10 ** 19


def _page_ranges(value):
    """Inclusive ascending ``(start, end)`` pairs; expansion is left to the consumer so huge ends stay cheap."""
    ranges = []
    for item in value.split(","):
        match = _RANGE.fullmatch(item)
        start, end = (_page(match[1]), _page(match[2] or match[1])) if match else (0, 0)
        if not match or start < 1 or end < start:
            raise argparse.ArgumentTypeError("expected positive page numbers or ascending ranges like 3,5-7")
        ranges.append((start, end))
    return ranges


def _numbers(ranges):
    """Endpoints first, so the iterator rejects an out-of-range end before any interior expands."""
    for start, end in ranges:
        yield start
        yield end
    for start, end in ranges:
        yield from range(start + 1, end)


class _OutputFailed(Exception):
    pass


def _extract(args, parser):
    stream = {"started": False}
    try:
        return _stream(args, parser, stream)
    except KeyboardInterrupt:
        _discard_stdout()  # a write blocked by the reader must not complete the document at exit
        print("error: interrupted: extraction stopped" + ("; the output is incomplete" if stream["started"] else "")
              + ", re-run the extraction", file=sys.stderr)
    except _OutputFailed as error:
        _discard_stdout()  # no second failing flush at exit
        if not isinstance(error.__cause__, BrokenPipeError):  # a consumer stopping early is not an error
            print("error: output_failed: the output could not be written and is incomplete; "
                  "re-run the extraction", file=sys.stderr)
    return 1


def _convert(args, _):
    warnings.simplefilter("ignore")  # engine warnings would print install paths
    report = None
    try:
        try:
            report = convert_pdf(args.file, output=args.output, images=args.images)
        except InspectionError as error:
            if args.json:
                _write(json.dumps({"schema_version": 1, "kind": "pdf_conversion", "status": "error",
                                   "code": error.code}) + "\n")
            else:
                print(f"error: {error.code}: {REMEDIES[error.code]}", file=sys.stderr)
            return 1
        _write((json.dumps(report) if args.json else conversion_summary(report)) + "\n")
    except KeyboardInterrupt:
        _discard_stdout()
        print("error: interrupted: conversion stopped; if the output folder exists it is complete, otherwise re-run",
              file=sys.stderr)
        return 1
    except _OutputFailed:
        _discard_stdout()
        print("error: output_failed: the result could not be printed"
              + ("; the output folder is complete" if report else ""), file=sys.stderr)
        return 1
    return 0 if report["status"] == "ok" else 1


def _discard_stdout():
    """Pending buffered bytes go to the null device when Python flushes stdout at shutdown."""
    if sys.stdout is not None:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def _stream(args, parser, stream):
    mode = "json" if args.json else "jsonl" if args.jsonl else None
    pages = None if args.pages is None else _numbers(args.pages)
    try:
        try:
            document = extract_pdf(args.file, pages=pages, characters=args.characters)
        except ValueError:  # selection outside 1..page_count, rejected before any output
            return parser.error("argument --pages: pages must lie between 1 and the physical page count")
        with document:
            header = {name: getattr(document, name) for name in _HEADER}
            if mode == "json":
                _write(json.dumps(header)[:-1] + ', "pages": [')
            elif mode == "jsonl":
                _write(json.dumps({"record": "header", "data": header}) + "\n")
            stream["started"] = mode is not None
            for i, page in enumerate(document):
                if mode == "json":
                    _write(("" if i == 0 else ", ") + json.dumps(vars(page)))
                elif mode == "jsonl":
                    _write(json.dumps({"record": "page", "data": vars(page)}) + "\n")
            result = document.summary
            assert result is not None  # exhausting the iterator sets the summary
            if mode == "json":
                _write('], "summary": ' + json.dumps(result) + "}\n")
            elif mode == "jsonl":
                _write(json.dumps({"record": "summary", "data": result}) + "\n")
            else:
                _write(extraction_summary(document, result) + "\n")
    except InspectionError as error:
        if stream["started"]:  # interrupted stream: no completion, no second document
            print(f"error: {error.code}: extraction stopped; the output is incomplete, re-run the extraction",
                  file=sys.stderr)
        elif mode is None:
            print(f"error: {error.code}: {REMEDIES[error.code]}", file=sys.stderr)
        else:
            envelope = {"schema_version": 1, "kind": "pdf_extraction", "status": "error", "code": error.code}
            _write(json.dumps(envelope if mode == "json" else {"record": "error", "data": envelope}) + "\n")
        return 1
    return 0 if result["status"] == "ok" else 1


def _write(text):
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except (OSError, AttributeError) as error:  # sys.stdout is None when the caller closed it
        raise _OutputFailed from error


def extraction_summary(document, result):
    return "\n".join([
        f"status: {result['status']}",
        f"pages: {document.page_count} physical, {result['selected_count']} selected",
        f"outcomes: {result['extracted_count']} extracted, {result['partial_count']} partial, "
        f"{result['failed_count']} failed",
        f"no native text: {result['no_native_text_count']}",
        "issues: " + (", ".join(result["issues"]) or "none"),
    ])


def conversion_summary(report):
    pages = report["pages"]
    statuses = [p["status"] for p in pages]
    lines = [
        f"status: {report['status']}",
        f"pages: {report['page_count']} physical, "
        + ", ".join(f"{statuses.count(status)} {status}" for status in dict.fromkeys(statuses)),
    ]
    issues = sorted({issue for p in pages for issue in p["issues"]})
    lines.append(f"issues: {len(issues) or 'none'}")
    for issue in issues:
        lines.append(f"  {issue}: {_ranges([p['pdf_page'] for p in pages if issue in p['issues']])}")
    if report["status"] != "ok":
        lines.append("remedy: compare the listed pages with the original; notices in document.md mark each gap")
        if "visual_content_omitted" in issues:
            lines.append("remedy: convert to a new folder with --images to keep the omitted image content")
    return "\n".join(lines)


def summary(report):
    pages = report["pages"]
    counts = {status: sum(p["status"] == status for p in pages) for status in ("inspected", "partial", "failed")}
    lines = [
        f"status: {report['status']}",
        f"pages: {report['page_count']} expected, {counts['inspected']} inspected, "
        f"{counts['partial']} partial, {counts['failed']} failed",
    ]
    reasons = sorted({reason for p in pages for reason in p["review"]})
    for reason in reasons:
        numbers = [p["pdf_page"] for p in pages if reason in p["review"]]
        lines.append(f"  {reason}: {_ranges(numbers)}")
    outline = report["outline"]
    corroborated = sum(entry["support"] == "corroborated" for entry in outline)
    lines.append(f"outline: {corroborated} corroborated, {len(outline) - corroborated} unresolved")
    lines.append("issues: " + (", ".join(report["issues"]) or "none"))
    return "\n".join(lines)


def analysis_summary(report):
    pages = report["pages"]
    incomplete = sorted({p["pdf_page"] for p in pages if p["status"] != "analyzed"}
                        | {p["pdf_page"] for p in report["inspection"]["pages"] if p["status"] != "inspected"})
    lines = [
        f"status: {report['status']}",
        f"pages: {len(pages)} physical, incomplete: {_ranges(incomplete) or 'none'}",
        "pages with regions (counts overlap):",
    ]
    for kind in ("text", "image", "widget"):
        count = sum(any(r["kind"] == kind for r in p["regions"]) for p in pages)
        lines.append(f"  {kind}: {count}")
    lines.append(f"pages with rule hints: {sum(bool(p['rule_hints']) for p in pages)}")
    candidates = report["heading_candidates"]
    conflicting = sum(bool(c["conflicts"]) for c in candidates)
    lines.append(f"heading candidates: {len(candidates) - conflicting} without conflicts, {conflicting} with conflicts")
    lines.append("issues: " + (", ".join(report["issues"]) or "none"))
    return "\n".join(lines)


def _ranges(numbers):
    parts, start = [], None
    for i, n in enumerate(numbers):
        start = n if start is None else start
        if i + 1 == len(numbers) or numbers[i + 1] != n + 1:
            parts.append(str(n) if start == n else f"{start}-{n}")
            start = None
    return ", ".join(parts)


if __name__ == "__main__":
    sys.exit(main())
