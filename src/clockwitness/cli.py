"""clockwitness: find out which log has a wrong clock, and why.

    clockwitness logs firewall.log app.log --zone Asia/Almaty
    clockwitness scan /
    docker export my-container | clockwitness scan -

exit codes of `logs`: 0 all clocks agree; 1 at least one does not; 2 something could not be read; 3 cannot tell
exit codes of `scan`: 0 all copies are right today; 1 at least one is not; 2 something could not be read
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import re
import sys
import tarfile
import tempfile
import time
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from . import __version__
from .explain import QUARTER, Verdict, clock, explain, length, localize, when
from .match import Match, match
from .times import Log, LogError, middle, read
from .zones import Copy, names, newest, offset, scan, unpack


def _pattern(text: str) -> re.Pattern[str]:
    try:
        pattern = re.compile(text)
    except re.error as error:
        raise argparse.ArgumentTypeError(f"{text!r}: {error}") from None
    if pattern.groups != 1:
        raise argparse.ArgumentTypeError(f"{text!r} needs one group (...) around the time")
    return pattern


def _zone(text: str) -> str:
    try:
        offset(text, 0)
    except (KeyError, FileNotFoundError):
        raise argparse.ArgumentTypeError(f"unknown time zone {text!r}, expected a name like Asia/Almaty") from None
    return text


def _moment(text: str) -> float:
    try:
        return datetime.fromisoformat(text + "T12:00:00+00:00").timestamp()
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is no date like 2026-12-31") from None


def _positive(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = 0.0
    if not 0 < value < 1e6:
        raise argparse.ArgumentTypeError(f"{text!r} is no positive number")
    return value


def _load(path: Path, args: argparse.Namespace, pattern: re.Pattern[str] | None, near: float | None) -> Log:
    try:
        opened = gzip.open(path, "rb") if path.suffix == ".gz" else open(path, "rb")
        with opened as file:
            data = file.read()
    except (OSError, EOFError) as error:
        raise LogError(f"{path}: {error}") from error
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    lines = data.decode(encoding, "replace").splitlines()
    return read(path.name, lines, pattern=pattern, day_first=args.day_first, near=near)


def _logs(args: argparse.Namespace) -> int:
    first = _load(args.reference, args, args.reference_time, None)
    if args.reference_zone:
        first = localize(first, args.reference_zone)
    found = []
    for path in args.log:
        second = _load(path, args, args.time, middle(first))
        result = match(first, second, tolerance=args.tolerance, largest=args.largest * 3600)
        verdict = explain(result, first, second, zone=args.zone, tolerance=args.tolerance)
        found.append((second, result, verdict))
    if args.format == "json":
        print(json.dumps([_as_json(*item) for item in found], indent=2))
    else:
        print("\n\n".join(_as_text(first, *item) for item in found))
    kinds = {verdict.kind for *_, verdict in found}
    return 1 if kinds - {"same", "unknown"} else 3 if "unknown" in kinds else 0


def _as_text(first: Log, second: Log, result: Match, verdict: Verdict) -> str:
    lines = [f"{second.name}: {verdict.title}"]
    lines += [f"  - {detail}" for detail in verdict.details]
    if verdict.advice:
        lines.append(f"  -> {verdict.advice}")
    if result.segments:
        lines += ["", f"  Distance from {first.name}:"]
    for segment in result.segments:
        whole = round(segment.offset / QUARTER) * QUARTER
        # Programs cut off parts of a second, which would turn 6 h into 5 h 59 min 59 s.
        size = whole if whole and not segment.drift and abs(segment.offset - whole) < 1.5 else segment.offset
        shown = f"{'+' if size >= 0 else '-'}{length(size)}"
        if segment.drift:
            shown += f" to {'+' if segment.last >= 0 else '-'}{length(segment.last)}"
        lines.append(f"    {when(segment.start)} to {when(segment.end)} UTC   {shown}   from {segment.lines} events")
    notes = [f"{log.skipped} lines of {log.name} have no time" for log in (first, second) if log.skipped]
    notes += [f"{log.name} writes no year, read as {log.guessed_year}" for log in (first, second) if log.guessed_year]
    return "\n".join([*lines, *(["", *(f"  ({note})" for note in notes)] if notes else [])])


def _iso(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).isoformat(timespec="milliseconds")


def _as_json(second: Log, result: Match, verdict: Verdict) -> dict[str, object]:
    return {
        "log": second.name,
        "verdict": verdict.kind,
        "title": verdict.title,
        "details": verdict.details,
        "advice": verdict.advice,
        "segments": [
            {
                "from": _iso(s.start),
                "to": _iso(s.end),
                "seconds_ahead": round(s.offset, 3),
                "seconds_per_day": round(s.drift, 3),
                "spread": round(s.spread, 3),
                "events": s.lines,
            }
            for s in result.segments
        ],
    }


def _scan(args: argparse.Namespace) -> int:
    copies: list[Copy] = []
    for place in args.place:
        if Path(place).is_dir():
            copies += scan(Path(place), args.at)
        else:
            copies += _scan_archive(place, args.at)
    if args.format == "json":
        print(json.dumps([_copy_as_json(copy) for copy in copies], indent=2))
        return int(any(copy.wrong for copy in copies))
    if not copies:
        print("No copy of the time zone database found.")
    for copy in copies:
        print(_copy_as_text(copy, args.all, args.at))
    if copies:
        wrong = sum(bool(copy.wrong) for copy in copies)
        print(f"\n{len(copies)} copies, {wrong} wrong on {when(args.at)[:10]}. Compared with release {newest()}.")
    return int(any(copy.wrong for copy in copies))


def _scan_archive(place: str, moment: float) -> list[Copy]:
    with tempfile.TemporaryDirectory() as folder:
        # The temporary folder of Windows has a short name too, which `scan` would write in full.
        target = Path(folder).resolve()
        try:
            with sys.stdin.buffer if place == "-" else open(place, "rb") as file:
                unpack(file, target)
        except (OSError, tarfile.TarError, EOFError) as error:
            raise LogError(f"{place}: no folder and no readable tar archive: {error}") from error
        return [
            replace(copy, path="/" + Path(copy.path).relative_to(target).as_posix()) for copy in scan(target, moment)
        ]


def _copy_as_text(copy: Copy, every: bool, moment: float) -> str:
    age = f"release {copy.release}" if copy.release else f"before {copy.older_than}" if copy.older_than else "new"
    lines = [f"{copy.path} ({copy.kind}, {age})"]
    if not copy.stale:
        return lines[0] + ": up to date"
    shown = sorted(copy.wrong, key=lambda zone: (zone.zone not in names(), zone.zone))
    for zone in shown if every else shown[:8]:
        times = f"shows UTC{clock(zone.shows)}, right is UTC{clock(zone.right)}"
        lines.append(f"  {zone.zone}: {times} (repaired in {zone.fixed_in})")
    if len(shown) > 8 and not every:
        lines.append(f"  and {len(shown) - 8} more zones, see --all")
    later = sorted((zone.next_wrong, zone.zone) for zone in copy.stale if zone.shows == zone.right and zone.next_wrong)
    if later:
        first = when(later[0][0] or 0)[:10]
        lines.append(f"  right today, but not for ever: {len(later)} zones, the first is {later[0][1]} on {first}")
    if not shown and not later:
        lines.append("  right today, wrong only for times in the past")
    return "\n".join(lines)


def _copy_as_json(copy: Copy) -> dict[str, object]:
    return {
        "path": copy.path,
        "kind": copy.kind,
        "release": copy.release or None,
        "older_than": copy.older_than or None,
        "wrong": [{"zone": z.zone, "shows": z.shows, "right": z.right, "repaired_in": z.fixed_in} for z in copy.wrong],
        "wrong_later": [
            {"zone": z.zone, "from": _iso(z.next_wrong), "repaired_in": z.fixed_in}
            for z in copy.stale
            if z.shows == z.right and z.next_wrong
        ],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="clockwitness", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--version", action="version", version=f"clockwitness {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    logs = commands.add_parser("logs", help="compare the clocks of logs that saw the same events")
    logs.add_argument("reference", type=Path, help="the log whose clock you trust")
    logs.add_argument("log", type=Path, nargs="+", help="logs to check")
    logs.add_argument("--zone", type=_zone, help="where the checked logs come from, such as Asia/Almaty")
    logs.add_argument("--reference-zone", type=_zone, help="the zone of the reference, if its lines do not say it")
    logs.add_argument("--time", type=_pattern, help="where the time is, as a regular expression with one group")
    logs.add_argument("--reference-time", type=_pattern, help="the same for the reference")
    order = logs.add_mutually_exclusive_group()
    order.add_argument("--day-first", action="store_true", default=None, help="02/03/2026 is in March")
    order.add_argument("--month-first", action="store_false", dest="day_first", help="02/03/2026 is in February")
    logs.add_argument("--tolerance", type=_positive, default=2.0, help="seconds that count as the same time (2)")
    logs.add_argument("--largest", type=_positive, default=36.0, help="largest distance to look for, in hours (36)")
    logs.add_argument("--format", choices=("text", "json"), default="text")
    logs.set_defaults(run=_logs)

    search = commands.add_parser("scan", help="find old copies of the time zone database")
    search.add_argument("place", nargs="+", help="a folder, a tar archive, or - for an archive from standard input")
    search.add_argument("--at", type=_moment, default=time.time(), help="check this day instead of today")
    search.add_argument("--all", action="store_true", help="name every wrong zone")
    search.add_argument("--format", choices=("text", "json"), default="text")
    search.set_defaults(run=_scan)

    args = parser.parse_args(argv)
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        return int(args.run(args))
    except LogError as error:
        print(f"clockwitness: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
