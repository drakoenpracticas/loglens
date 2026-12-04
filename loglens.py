"""Summarize JSON Lines application logs without copying message bodies."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
import html
import json
from pathlib import Path
import re
import sys
from typing import Iterable


LEVELS = ("TRACE", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL", "UNKNOWN")
SEVERITY = {level: i for i, level in enumerate(LEVELS[:-1])}
ALIASES = {"WARN": "WARNING", "FATAL": "CRITICAL"}


@dataclass
class Summary:
    valid: int = 0
    invalid: int = 0
    blank: int = 0
    excluded: int = 0
    minimum: str | None = None
    levels: Counter[str] = field(default_factory=Counter)
    services: Counter[str] = field(default_factory=Counter)
    failures: Counter[str] = field(default_factory=Counter)


def parse_minimum(value: str) -> str:
    level = value.strip().upper()
    level = ALIASES.get(level, level)
    if level not in SEVERITY:
        raise argparse.ArgumentTypeError("choose a severity from TRACE to CRITICAL")
    return level


def summarize(lines: Iterable[str], minimum: str | None = None) -> Summary:
    report = Summary(minimum=minimum)
    for line in lines:
        if not line.strip():
            report.blank += 1
            continue
        try:
            event = json.loads(line, parse_constant=reject_non_json_constant)
        except (RecursionError, ValueError):
            report.invalid += 1
            continue
        if not isinstance(event, dict):
            report.invalid += 1
            continue
        report.valid += 1
        level = event.get("level")
        level = level.strip().upper() if isinstance(level, str) else "UNKNOWN"
        level = ALIASES.get(level, level)
        if level not in LEVELS:
            level = "UNKNOWN"
        if minimum is not None and SEVERITY.get(level, -1) < SEVERITY[minimum]:
            report.excluded += 1
            continue
        service = event.get("service")
        service = service.strip() if isinstance(service, str) else ""
        service = service or "(unspecified)"
        report.levels[level] += 1
        report.services[service] += 1
        if level in {"ERROR", "CRITICAL"}:
            report.failures[service] += 1
    return report


def reject_non_json_constant(value: str) -> None:
    raise ValueError(f"{value} is not valid JSON")


def safe_cell(value: str) -> str:
    """Display labels as text, not Markdown links or HTML."""
    value = " ".join(value.encode("utf-8", errors="replace").decode("utf-8").split())
    value = html.escape(value, quote=False).replace(":", "&#58;")
    return re.sub(r"[\\|`*_{\[\]~]", lambda match: "\\" + match.group(0), value)


def render(report: Summary) -> str:
    rows = [
        "# LogLens summary",
        "",
        f"- Valid records: {report.valid}",
        f"- Invalid records: {report.invalid}",
        f"- Blank lines: {report.blank}",
        "",
        "## Log levels",
        "",
        "| Level | Events |",
        "| --- | ---: |",
    ]
    shown_levels = LEVELS
    if report.minimum is not None:
        rows[5:5] = [
            f"- Minimum level: {report.minimum}",
            f"- Filtered records: {report.excluded}",
        ]
        shown_levels = LEVELS[SEVERITY[report.minimum]:-1]
    rows.extend(f"| {level} | {report.levels[level]} |" for level in shown_levels)
    rows.extend([
        "", "## Services", "", "| Service | Events | Errors and critical events |",
        "| --- | ---: | ---: |",
    ])
    ordered = sorted(report.services, key=lambda service: (-report.services[service], service))
    rows.extend(
        f"| {safe_cell(service)} | {report.services[service]} | {report.failures[service]} |"
        for service in ordered
    )
    if not ordered:
        rows.append("| (no records) | 0 | 0 |")
    return "\n".join(rows) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="UTF-8 JSONL file, or - for standard input")
    parser.add_argument("-o", "--output", type=Path, help="write the report to this file (default: stdout)")
    parser.add_argument("--strict", action="store_true", help="write a report but exit 1 if any lines are invalid")
    parser.add_argument("--min-level", type=parse_minimum, metavar="LEVEL",
                        help="include only known levels at or above LEVEL")
    args = parser.parse_args(argv)
    try:
        if args.input == "-":
            report = summarize(sys.stdin, minimum=args.min_level)
        else:
            source = Path(args.input)
            if args.output is not None and (
                source.resolve() == args.output.resolve()
                or (source.exists() and args.output.exists() and source.samefile(args.output))
            ):
                parser.error("input and output must be different files")
            with source.open(encoding="utf-8-sig") as file:
                report = summarize(file, minimum=args.min_level)
        markdown = render(report)
        if args.output:
            args.output.write_text(markdown, encoding="utf-8")
        else:
            sys.stdout.write(markdown)
    except (OSError, UnicodeError) as error:
        print(f"loglens: {error}", file=sys.stderr)
        return 2
    return int(args.strict and report.invalid > 0)


if __name__ == "__main__":
    raise SystemExit(main())
