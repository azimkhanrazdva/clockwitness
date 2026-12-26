"""Say what a distance between two clocks means: local time, old time zone data, a clock set by hand, a drift."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from .match import Match, Segment
from .times import DAY, Log
from .zones import OldRule, names, offset, old_rules

QUARTER = 900
"""Every offset from UTC in use is a multiple of 15 minutes."""
NEAR = 90
"""A clock this many seconds beside such a multiple is in another zone and a little wrong, not simply wrong."""


@dataclass(frozen=True)
class Verdict:
    kind: str
    """same, local, zone, old-rules, clock, unknown"""
    title: str
    details: list[str]
    advice: str = ""


def clock(seconds: float) -> str:
    """+06:00, for a distance from UTC."""
    minutes = round(abs(seconds) / 60)
    return f"{'-' if seconds < 0 else '+'}{minutes // 60:02d}:{minutes % 60:02d}"


def length(seconds: float) -> str:
    size = abs(seconds)
    if size < 60:
        return f"{size:.1f} s"
    whole = round(size)
    days, hours, minutes, rest = whole // DAY, whole % DAY // 3600, whole % 3600 // 60, whole % 60
    return " ".join(f"{n} {unit}" for n, unit in ((days, "d"), (hours, "h"), (minutes, "min"), (rest, "s")) if n)


def when(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).strftime("%Y-%m-%d %H:%M")


def localize(log: Log, zone: str) -> Log:
    """Turn times without a zone into UTC, by the present rules of `zone`."""
    if log.says_zone:
        return log
    moments = [moment - offset(zone, moment - offset(zone, moment)) for moment in log.moments]
    return replace(log, moments=moments, zones={0}, zone_runs=[(moments[0], 0)])


@dataclass(frozen=True)
class _Point:
    moment: float
    wall: int
    """What the clock on the wall showed, as a distance from UTC, to the quarter of an hour."""


def _written(log: Log, moment: float) -> int:
    """The zone that the log writes at this moment."""
    runs = sorted(log.zone_runs, key=lambda run: run[0])
    return runs[max(0, bisect_right(runs, moment, key=lambda run: run[0]) - 1)][1] or 0


def _points(segments: Sequence[Segment], second: Log) -> list[_Point] | None:
    """None if the distance is no whole number of quarters."""
    found = []
    for segment in segments:
        for n in range(21):
            moment = segment.start + (segment.end - segment.start) * n / 20
            total = segment.at(moment) + (0 if not second.says_zone else _written(second, moment + segment.at(moment)))
            whole = round(total / QUARTER) * QUARTER
            if abs(total - whole) > NEAR:
                return None
            found.append(_Point(moment, whole))
    return found


def _follow_now(points: Sequence[_Point]) -> list[str]:
    return [name for name in names() if all(offset(name, p.moment) == p.wall for p in points)]


def _follow_old(points: Sequence[_Point], zones: Sequence[str] | None = None) -> list[OldRule]:
    """Replaced rules that give these times, where the present rules do not. For each zone the latest."""
    found = []
    for zone in names() if zones is None else zones:
        for rule in reversed(old_rules().get(zone, ())):
            told = [(rule.at(p.moment), offset(zone, p.moment), p.wall) for p in points]
            if all(wall == (now if old is None else old) for old, now, wall in told) and any(
                old not in (None, now) for old, now, _ in told
            ):
                found.append(rule)
                break
    return found


def _some(zones: Sequence[str], most: int = 4) -> str:
    rest = f" and {len(zones) - most} more" if len(zones) > most else ""
    return ", ".join(zones[:most]) + rest


def _day(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).strftime("%d %b %Y").lstrip("0")


def _since(rule: OldRule) -> str:
    """The day of the change, where it happened."""
    return _day(rule.wrong_from + rule.offsets[0][1])


def _repair(rule: OldRule) -> str:
    return (
        f"Update the time zone data of this machine or program to {rule.fixed_in} or later. "
        "clockwitness scan finds old copies."
    )


def _remainder(segments: Sequence[Segment], tolerance: float) -> list[str]:
    """What is left beside whole quarters of an hour."""
    found = []
    for segment in segments:
        rest = segment.offset - round(segment.offset / QUARTER) * QUARTER
        if abs(rest) > tolerance and not segment.drift:
            found.append(f"besides, its clock is {length(rest)} {'ahead' if rest > 0 else 'behind'}")
    return found[:1]


def _drifts(segments: Sequence[Segment]) -> list[str]:
    found = []
    for segment in segments:
        if segment.drift:
            word = "gains" if segment.drift > 0 else "loses"
            days = (segment.end - segment.start) / DAY
            found.append(f"its clock {word} {length(segment.drift)} a day, {length(segment.drift * days)} in this log")
    return found


def _jumps(segments: Sequence[Segment]) -> list[str]:
    found = []
    for before, after in zip(segments, segments[1:], strict=False):
        step = after.offset - before.last
        found.append(
            f"it jumps {length(step)} {'forward' if step > 0 else 'back'} "
            f"between {when(before.end)} and {when(after.start)} UTC"
        )
    return found


def explain(result: Match, first: Log, second: Log, *, zone: str | None = None, tolerance: float = 2.0) -> Verdict:
    """`zone` is where the second log comes from, if somebody knows it."""
    if not result.segments:
        return Verdict("unknown", "cannot tell", [result.why_not])
    verdict = _explain(result.segments, first, second, zone, tolerance)
    return replace(verdict, details=verdict.details + _open_ends(result))


def _explain(segments: Sequence[Segment], first: Log, second: Log, zone: str | None, tolerance: float) -> Verdict:
    extra = _jumps(segments) + _drifts(segments)
    close = all(max(abs(segment.offset), abs(segment.last)) <= tolerance for segment in segments)
    if not first.says_zone:
        # Nobody knows what UTC is here, so only the distance counts.
        if close:
            return Verdict("same", "the clocks agree", ["neither log says its zone"])
        extra.append(f"{first.name} does not say its zone. With --reference-zone the reason may become clear")
        return Verdict("clock", _distance(segments), extra)

    points = _points(segments, second)
    if points is None:
        return Verdict("clock", _distance(segments), extra, "Check the time synchronization (NTP) of this machine.")
    besides = _remainder(segments, tolerance) + _drifts(segments)
    if second.says_zone:
        return _with_zone(points, segments, second, zone, besides, close)
    return _without_zone(points, segments, second, zone, besides)


def _open_ends(result: Match) -> list[str]:
    """Long stretches at the start or the end of which the events say nothing."""
    first, last = result.segments[0], result.segments[-1]
    least = (result.end - result.start) / 5
    found = []
    if first.start - result.start > least:
        found.append(f"nothing can be said about the time before {when(first.start)} UTC")
    if result.end - last.end > least:
        found.append(f"nothing can be said about the time after {when(last.end)} UTC")
    return found


def _distance(segments: Sequence[Segment]) -> str:
    last = segments[-1]
    seconds = last.last
    return f"the clock is {length(seconds)} {'ahead' if seconds > 0 else 'behind'}" + (
        " at the end of the log" if len(segments) > 1 or last.drift else ""
    )


def _without_zone(
    points: Sequence[_Point], segments: Sequence[Segment], second: Log, zone: str | None, besides: list[str]
) -> Verdict:
    walls = [clock(wall) for wall in dict.fromkeys(point.wall for point in points)]
    said = f"it writes local time without the zone: UTC{' and later UTC'.join(walls)}"
    changes = _jumps(segments)
    if zone:
        if all(offset(zone, p.moment) == p.wall for p in points):
            title = f"right for {zone}, but the lines do not say the zone"
            return Verdict("local", title, [said, *changes, *besides], f"Read this log as {zone}.")
        if rules := _follow_old(points, [zone]):
            return _old(rules[0], points, [said, *changes, *besides])
        point = points[-1]
        right = offset(zone, point.moment)
        title = f"{length(point.wall - right)} {'ahead of' if point.wall > right else 'behind'} the time in {zone}"
        if point.wall == right:
            title = f"earlier in the log not the time in {zone}"
        return Verdict("zone", title, [said, *changes, *besides], "Check the time zone and the clock of this machine.")
    now = _follow_now(points)
    old = [rule for rule in _follow_old(points)]
    if set(walls) == {"+00:00"}:
        details = ["it writes UTC without saying so", *besides]
        return Verdict("local" if besides else "same", "the time is UTC", details)
    details = [said, *changes, *besides]
    if now:
        details.append(f"this is the time in {_some(now)}")
    if old:
        fixed = max(rule.fixed_in for rule in old)
        places = _some([rule.zone for rule in old])
        details.append(f"{'or' if now else 'this is'} what old time zone data (before {fixed}) show in {places}")
    if not now and len(old) == 1:
        return _old(old[0], points, details)
    if not now and not old:
        return Verdict(
            "zone", "no zone has these offsets", details, "Check the time zone and the clock of this machine."
        )
    kind = "local" if now else "old-rules"
    return Verdict(
        kind, f"local time, UTC{walls[-1]}", details, "Name the zone with --zone to see whether it is right."
    )


def _old(rule: OldRule, points: Sequence[_Point], details: list[str]) -> Verdict:
    point = next(p for p in points if rule.at(p.moment) not in (None, offset(rule.zone, p.moment)))
    shown, right = point.wall, offset(rule.zone, point.moment)
    reason = (
        f"the rules for {rule.zone} from before release {rule.fixed_in}: "
        f"they are wrong since {_since(rule)}, here they show UTC{clock(shown)}, right is UTC{clock(right)}"
    )
    return Verdict("old-rules", "old time zone data", [reason, *details], _repair(rule))


def _with_zone(
    points: Sequence[_Point],
    segments: Sequence[Segment],
    second: Log,
    zone: str | None,
    besides: list[str],
    close: bool,
) -> Verdict:
    """The lines say a zone, so a distance means that either the zone or the clock is wrong."""
    said = {point.moment: _written(second, point.moment) for point in points}
    advice = "Check the time synchronization (NTP) of this machine."
    written = [_Point(moment, wall) for moment, wall in said.items()]
    stale = next(iter(_follow_old(written, [zone] if zone else [])), None)
    if stale:
        point = points[-1]
        shown, right = said[point.moment], offset(stale.zone, point.moment)
        reason = f"it writes UTC{clock(shown)}, but {stale.zone} has UTC{clock(right)} since {_since(stale)}"
        if close:
            details = ["with their zone the times are still right, only the hour on the wall is not", reason]
            return Verdict("old-rules", "old time zone data, but the clock is right", details, _repair(stale))
        if point.wall == right:
            details = [
                f"it is {length(segments[-1].last)} {'ahead' if segments[-1].last > 0 else 'behind'}",
                reason,
                "somebody corrected the hour on the wall by hand instead of the time zone data",
                *_jumps(segments),
                *besides,
            ]
            return Verdict(
                "old-rules", "old time zone data, and the clock was moved to hide it", details, _repair(stale)
            )
    if close:
        return Verdict("same", "the clocks agree", besides)
    details = _jumps(segments) + besides
    walls = [clock(wall) for wall in dict.fromkeys(point.wall for point in points)]
    if any(point.wall != said[point.moment] for point in points):
        zones = " and later ".join(f"UTC{clock(z)}" for z in dict.fromkeys(said.values()))
        details.append(f"it writes {zones}, but the hour is that of UTC{' and later UTC'.join(walls)}")
        if now := _follow_now(points):
            details.append(f"this is the time in {_some(now)}")
        if old := _follow_old(points):
            details.append(f"or what old time zone data show in {_some([rule.zone for rule in old])}")
        kind, advice = "zone", "The program writes local time with the wrong zone, or the clock was set by hand."
        return Verdict(kind, _distance(segments), details, advice)
    return Verdict("clock", _distance(segments), details, advice)
