"""Command line: ``knowflake-convert {inspect,analyze} FILE [--json]``."""

import argparse
import json
import sys

from .analysis import analyze_pdf
from .inspection import REMEDIES, InspectionError, inspect_pdf


def main(argv=None):
    parser = argparse.ArgumentParser(prog="knowflake-convert", description="Inspect local PDFs offline.")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="report physical pages and observations of one local PDF")
    inspect.add_argument("file", help="local PDF file")
    inspect.add_argument("--json", action="store_true", help="print the report as one JSON object")
    analyze = commands.add_parser("analyze", help="add measured page regions and heading evidence to the inspection")
    analyze.add_argument("file", help="local PDF file")
    analyze.add_argument("--json", action="store_true", help="print the report as one JSON object")
    args = parser.parse_args(argv)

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
