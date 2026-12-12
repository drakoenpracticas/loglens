"""Summarize JSON Lines application logs without copying message bodies."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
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
    selected_service: str | None = None
    timeline_enabled: bool = False
    timeline: Counter[str] = field(default_factory=Counter)
    undated_failures: int = 0
    levels: Counter[str] = field(default_factory=Counter)
    services: Counter[str] = field(default_factory=Counter)
    failures: Counter[str] = field(default_factory=Counter)


def parse_minimum(value: str) -> str:
    level = value.strip().upper()
    level = ALIASES.get(level, level)
    if level not in SEVERITY:
        raise argparse.ArgumentTypeError("choose a severity from TRACE to CRITICAL")
    return level


def parse_service(value: str) -> str:
    service = value.strip()
    if not service:
        raise argparse.ArgumentTypeError("service name must not be empty")
    return service


def utc_hour(timestamp: object) -> str | None:
    if not isinstance(timestamp, str) or not re.match(r"^\d{4}-\d{2}-\d{2}[Tt ]", timestamp):
        return None
    if timestamp.endswith("Z"):
        timestamp = timestamp[:-1] + "+00:00"
    try:
        instant = datetime.fromisoformat(timestamp)
        if instant.utcoffset() is None:
            return None
        hour = instant.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
        return hour.isoformat(timespec="minutes").removesuffix("+00:00") + "Z"
    except (ValueError, OverflowError):
        return None


def summarize(
    lines: Iterable[str], minimum: str | None = None, timeline: bool = False,
    *, selected_service: str | None = None,
) -> Summary:
    report = Summary(minimum=minimum, selected_service=selected_service, timeline_enabled=timeline)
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
        raw_service = event.get("service")
        service = (raw_service.strip() if isinstance(raw_service, str) else "") or "(unspecified)"
        if (
            (minimum is not None and SEVERITY.get(level, -1) < SEVERITY[minimum])
            or (selected_service is not None and service != selected_service)
        ):
            report.excluded += 1
            continue
        report.levels[level] += 1
        report.services[service] += 1
        if level in {"ERROR", "CRITICAL"}:
            report.failures[service] += 1
            if timeline:
                hour = utc_hour(event.get("timestamp"))
                if hour is None:
                    report.undated_failures += 1
                else:
                    report.timeline[hour] += 1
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
    filters = []
    if report.minimum is not None:
        filters.append(f"- Minimum level: {report.minimum}")
        shown_levels = LEVELS[SEVERITY[report.minimum]:-1]
    if report.selected_service is not None:
        filters.append(f"- Service filter: {safe_cell(report.selected_service)}")
    if filters:
        rows[5:5] = [*filters, f"- Filtered records: {report.excluded}"]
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
    if report.timeline_enabled:
        rows.extend(["", "## Failures by UTC hour", "", "| UTC hour | Errors and critical events |",
                     "| --- | ---: |"])
        rows.extend(f"| {hour} | {report.timeline[hour]} |" for hour in sorted(report.timeline))
        if not report.timeline:
            rows.append("| (no dated failures) | 0 |")
        rows.append(f"| (missing or invalid timestamp) | {report.undated_failures} |")
    return "\n".join(rows) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="UTF-8 JSONL file, or - for standard input")
    parser.add_argument("-o", "--output", type=Path, help="write the report to this file (default: stdout)")
    parser.add_argument("--strict", action="store_true", help="write a report but exit 1 if any lines are invalid")
    parser.add_argument("--min-level", type=parse_minimum, metavar="LEVEL",
                        help="include only known levels at or above LEVEL")
    parser.add_argument("--service", type=parse_service, metavar="NAME",
                        help="include only the selected service (exact, case-sensitive match)")
    parser.add_argument("--timeline", action="store_true", help="group included errors and critical events by UTC hour")
    args = parser.parse_args(argv)
    try:
        if args.input == "-":
            report = summarize(sys.stdin, minimum=args.min_level, timeline=args.timeline,
                               selected_service=args.service)
        else:
            source = Path(args.input)
            if args.output is not None and (
                source.resolve() == args.output.resolve()
                or (source.exists() and args.output.exists() and source.samefile(args.output))
            ):
                parser.error("input and output must be different files")
            with source.open(encoding="utf-8-sig") as file:
                report = summarize(file, minimum=args.min_level, timeline=args.timeline,
                               selected_service=args.service)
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
