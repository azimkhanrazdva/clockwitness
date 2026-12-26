"""Find the time in each line of a log."""

from __future__ import annotations

import re
from bisect import bisect_left
from calendar import timegm
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime

MONTHS = {name: n for n, name in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
DAY = 86400
YEAR = 365.2425 * DAY


class LogError(Exception):
    pass


@dataclass(frozen=True)
class Stamp:
    moment: float
    """Seconds since 1970. Without a written zone: as if the text were UTC."""
    zone: int | None
    """The written distance from UTC in seconds, None if the line does not say it."""
    span: tuple[int, int]


@dataclass
class Log:
    name: str
    lines: list[str] = field(default_factory=list)
    """Only the lines with a time, without this time."""
    moments: list[float] = field(default_factory=list)
    zones: set[int | None] = field(default_factory=set)
    zone_runs: list[tuple[float, int | None]] = field(default_factory=list)
    """Each change of the written zone, with the moment of the first line that has it."""
    kind: str = ""
    skipped: int = 0
    guessed_year: int | None = None

    @property
    def says_zone(self) -> bool:
        return None not in self.zones


_CLOCK = r"(\d\d):(\d\d):(\d\d)(?:[.,](\d{1,9}))?"
_ISO = re.compile(
    rf"(?<!\d)(\d{{4}})([-/])(\d\d)\2(\d\d)[T_ ]{_CLOCK}"
    r"(?: ?(Z\b|UTC\b|GMT\b|[+-]\d\d:?\d\d(?!\d)|[+-]\d\d(?![\d:-])))?"
)
_WEB = re.compile(rf"(?<!\d)(\d\d)/([A-Z][a-z]{{2}})/(\d{{4}}):{_CLOCK}(?: ([+-]\d{{4}}))?")
_SYSLOG = re.compile(rf"\b([A-Z][a-z]{{2}}) +(\d\d?)(?: (\d{{4}}))? {_CLOCK}(?: (\d{{4}})\b)?")
_NUMBERS = re.compile(
    r"(?<!\d)(\d\d?)([./-])(\d\d?)\2(\d{4}|\d\d)[, ]+(\d\d?):(\d\d):(\d\d)(?:[.,](\d{1,9}))?(?: ?([AaPp])\.?[Mm]\b)?"
)
_UNIX = re.compile(r"(?<![\w.-])(1[4-9]\d{8}|20\d{8})(?:\.(\d{1,9})|(\d{3}|\d{6}|\d{9}))?(?![\w.-]*\d)")


def _fraction(digits: str | None) -> float:
    return float(f"0.{digits}") if digits else 0.0


def _zone(text: str | None) -> int | None:
    if not text:
        return None
    if text[0] not in "+-":
        return 0
    digits = text[1:].replace(":", "")
    return (1 if text[0] == "+" else -1) * (int(digits[:2]) * 3600 + int(digits[2:] or 0) * 60)


def _seconds(year: int, month: int, day: int, hour: int, minute: int, second: int) -> int | None:
    if not (1 <= month <= 12 and 1 <= day <= 31 and hour < 24 and minute < 60 and second < 61):
        return None
    try:
        datetime(year, month, day, tzinfo=UTC)
    except ValueError:
        return None
    return timegm((year, month, day, hour, minute, second))


def _stamp(match: re.Match[str], seconds: int | None, fraction: str | None, zone: int | None) -> Stamp | None:
    return None if seconds is None else Stamp(seconds + _fraction(fraction) - (zone or 0), zone, match.span())


def _iso(line: str) -> Stamp | None:
    if not (m := _ISO.search(line)):
        return None
    year, _, month, day, hour, minute, second, fraction, zone = m.groups()
    seconds = _seconds(int(year), int(month), int(day), int(hour), int(minute), int(second))
    return _stamp(m, seconds, fraction, _zone(zone))


def _web(line: str) -> Stamp | None:
    if not (m := _WEB.search(line)):
        return None
    day, month, year, hour, minute, second, fraction, zone = m.groups()
    seconds = _seconds(int(year), MONTHS.get(month.lower(), 0), int(day), int(hour), int(minute), int(second))
    return _stamp(m, seconds, fraction, _zone(zone))


def _syslog(line: str) -> Stamp | None:
    """Without a year the moment is in the year 2000, see `_add_years`."""
    if not (m := _SYSLOG.search(line)):
        return None
    month, day, year, hour, minute, second, fraction, late_year = m.groups()
    number = int(year or late_year or 2000)
    seconds = _seconds(number, MONTHS.get(month.lower(), 0), int(day), int(hour), int(minute), int(second))
    return _stamp(m, seconds, fraction, None)


def _unix(line: str) -> Stamp | None:
    if not (m := _UNIX.search(line)):
        return None
    seconds, fraction, more = m.groups()
    return Stamp(int(seconds) + _fraction(fraction or more), 0, m.span())


def _numbers(day_first: bool) -> Callable[[str], Stamp | None]:
    def read(line: str) -> Stamp | None:
        if not (m := _NUMBERS.search(line)):
            return None
        first, mark, second, year, hour, minute, sec, fraction, half = m.groups()
        day, month = (first, second) if day_first or mark == "." else (second, first)
        hours = int(hour) % 12 + (12 if half in "Pp" else 0) if half else int(hour)
        number = int(year) + (2000 if len(year) == 2 else 0)
        return _stamp(m, _seconds(number, int(month), int(day), hours, int(minute), int(sec)), fraction, None)

    return read


def _day_first(sample: list[str], choice: bool | None, name: str) -> bool:
    """02/03/2026 is a day in March or in February. A number above 12 anywhere in the log decides it."""
    found = [m.groups() for line in sample if (m := _NUMBERS.search(line))]
    if any(mark == "." or int(first) > 12 for first, mark, *_ in found):
        return True
    if any(int(second) > 12 for _, _, second, *_ in found):
        return False
    if choice is None:
        raise LogError(f"{name}: is the day or the month first in these dates? Add --day-first or --month-first")
    return choice


def _add_years(log: Log, near: float) -> None:
    """Syslog writes no year. Take the one that brings the first line closest to `near`, and count on from there."""
    first = datetime.fromtimestamp(log.moments[0], UTC)
    middle = datetime.fromtimestamp(near, UTC).year
    years = [y for y in (middle - 1, middle, middle + 1) if _valid(first, y)]
    year = min(years or [middle], key=lambda y: abs(_moved(log.moments[0], y) - near))
    log.guessed_year = year
    previous = None
    result = []
    for moment in log.moments:
        if previous is not None and previous - moment > YEAR / 2:
            year += 1
        elif previous is not None and moment - previous > YEAR / 2:
            year -= 1
        previous = moment
        result.append(_moved(moment, year))
    log.moments = result


def _valid(moment: datetime, year: int) -> bool:
    return not (moment.month == 2 and moment.day == 29) or (year % 4 == 0 and year % 100 != 0) or year % 400 == 0


def _moved(moment: float, year: int) -> float:
    whole = datetime.fromtimestamp(int(moment), UTC)
    if not _valid(whole, year):
        whole = whole.replace(day=28)
    return timegm(whole.replace(year=year).timetuple()) + moment % 1


def read(
    name: str,
    lines: Iterable[str],
    *,
    pattern: re.Pattern[str] | None = None,
    day_first: bool | None = None,
    near: float | None = None,
) -> Log:
    """`pattern` has a group with the time, for lines with several of them. `near` helps if there is no year."""
    texts = [line.rstrip("\r\n") for line in lines]
    texts = [line for line in texts if line.strip()]
    if not texts:
        raise LogError(f"{name}: empty")

    def part(line: str) -> tuple[str, int]:
        if pattern is None:
            return line, 0
        found = pattern.search(line)
        return (found[1] or "", found.start(1)) if found else ("", 0)

    step = max(1, len(texts) // 2000)
    sample = [part(line)[0] for line in texts[::step]]
    simple = {"date": _iso, "web": _web, "syslog": _syslog, "unix": _unix}
    hits = {kind: sum(reader(line) is not None for line in sample) for kind, reader in simple.items()}
    hits["numbers"] = sum(_NUMBERS.search(line) is not None for line in sample)
    kind = max(hits, key=lambda key: hits[key])
    if hits[kind] < max(1, len(sample) // 10):
        raise LogError(f"{name}: no times found. Describe them with --time")
    if kind == "numbers":
        reader = _numbers(_day_first([part(line)[0] for line in texts], day_first, name))
    else:
        reader = simple[kind]

    log = Log(name, kind=kind)
    for line in texts:
        text, start = part(line)
        stamp = reader(text)
        if stamp is None:
            log.skipped += 1
            continue
        log.lines.append(line[: start + stamp.span[0]] + " " + line[start + stamp.span[1] :])
        log.moments.append(stamp.moment)
        if not log.zone_runs or log.zone_runs[-1][1] != stamp.zone:
            log.zone_runs.append((stamp.moment, stamp.zone))
        log.zones.add(stamp.zone)
    if kind == "syslog" and max(log.moments) < _END_2000:
        _add_years(log, datetime.now(UTC).timestamp() if near is None else near)
    return log


_END_2000 = timegm((2001, 1, 1, 0, 0, 0))


def middle(log: Log) -> float:
    ordered = sorted(log.moments)
    return ordered[len(ordered) // 2]


def closest(ordered: list[float], moment: float) -> float:
    place = bisect_left(ordered, moment)
    return min(ordered[max(0, place - 1) : place + 1], key=lambda other: abs(other - moment))
