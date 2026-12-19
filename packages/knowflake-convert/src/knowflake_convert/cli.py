"""Command line: ``knowflake-convert inspect FILE [--json]``."""

import argparse
import json
import sys

from .inspection import REMEDIES, InspectionError, inspect_pdf


def main(argv=None):
    parser = argparse.ArgumentParser(prog="knowflake-convert", description="Inspect local PDFs offline.")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="report physical pages and observations of one local PDF")
    inspect.add_argument("file", help="local PDF file")
    inspect.add_argument("--json", action="store_true", help="print the report as one JSON object")
    args = parser.parse_args(argv)

    try:
        report = inspect_pdf(args.file)
    except InspectionError as error:
        if args.json:
            print(json.dumps({"schema_version": 1, "kind": "pdf_inspection", "status": "error", "code": error.code}))
        else:
            print(f"error: {error.code}: {REMEDIES[error.code]}", file=sys.stderr)
        return 1
    print(json.dumps(report) if args.json else summary(report))
    return 0 if report["status"] == "ok" else 1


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
