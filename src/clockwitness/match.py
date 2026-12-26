"""Find how far the clock of one log is from the clock of another, from the values that both logs contain.

Lines that belong to the same event share rare values: a port, a session, a file name. For each two lines that share a
value this looks at the difference of their times. Wrong pairs give any difference. Right pairs all give the same one,
the distance of the clocks. If it changes in the middle of the log, the log falls into several segments.
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import log
from statistics import median

from .times import DAY, Log

PAIRS = 1_000_000
"""At most so many pairs of lines, those with the rarest values first."""
LEAST = 5
"""A clock needs the word of so many lines."""
SWITCH = 5.0
"""So many lines must gain from it before a change of the clock is believed."""
FASTEST = 60 / DAY
"""No clock drifts more than a minute a day."""
DOUBT = 1e-6
"""Accept a distance if chance would produce it in fewer than one of a million pairs of logs."""
CANDIDATES = 8
CHUNKS = 24

_WORD = re.compile(r"[\w.@-]{4,80}")
_ADDRESS = re.compile(r"\d{1,3}(?:\.\d{1,3}){3}\.?$")
_PART = re.compile(r"[A-Za-z0-9_]{4,}")


@dataclass(frozen=True)
class Segment:
    start: float
    """Moments of the first and the last line that say it, on the clock of the first log."""
    end: float
    offset: float
    """Seconds that the second log is ahead, at `start` if the clock drifts."""
    spread: float
    """Half of the lines are closer than this to the offset."""
    drift: float
    """Seconds per day."""
    lines: int
    rival: tuple[float, float] | None = None
    """Another offset that some lines fit too, and its share."""

    def at(self, moment: float) -> float:
        return self.offset + self.drift * (moment - self.start) / DAY

    @property
    def last(self) -> float:
        return self.at(self.end)


@dataclass(frozen=True)
class Match:
    segments: list[Segment]
    shared: int
    """Lines of the first log that share a value with a line of the second one."""
    why_not: str = ""
    start: float = 0.0
    end: float = 0.0
    """The first and the last of these lines."""


@dataclass(frozen=True)
class _Vote:
    moment: float
    choices: list[tuple[float, float]]
    """Possible offsets in order, each with a weight up to 1."""

    def best(self, low: float, high: float) -> tuple[float, float] | None:
        first = bisect_left(self.choices, (low, -1.0))
        found = self.choices[first : bisect_right(self.choices, (high, 2.0))]
        return max(found, key=lambda choice: choice[1]) if found else None

    def near(self, centers: Sequence[float], half: float) -> dict[int, float]:
        """The best weight for each of the sorted centers that has a choice nearby."""
        found: dict[int, float] = {}
        for offset, weight in self.choices:
            for place in range(bisect_left(centers, offset - half), bisect_right(centers, offset + half)):
                found[place] = max(weight, found.get(place, 0.0))
        return found


def values(line: str) -> set[str]:
    found = set()
    for word in _WORD.findall(line.lower()):
        word = word.strip(".-")
        found.add(word)
        if not _ADDRESS.match(word):
            found.update(_PART.findall(word))
    return {value for value in found if len(value) > 3}


def _index(lines: Iterable[str]) -> dict[str, list[int]]:
    places: dict[str, list[int]] = defaultdict(list)
    for number, line in enumerate(lines):
        for value in values(line):
            places[value].append(number)
    return places


def votes(first: Log, second: Log, largest: float) -> list[_Vote]:
    left, right = _index(first.lines), _index(second.lines)
    shared = [(len(left[v]) * len(right[v]), v) for v in left.keys() & right.keys()]
    weights: dict[tuple[int, int], float] = defaultdict(float)
    budget = PAIRS
    for product, value in sorted(shared):
        budget -= product
        if budget < 0:
            break
        weight = 1 / max(len(left[value]), len(right[value]))
        others = sorted((second.moments[j], j) for j in right[value])
        for i in left[value]:
            moment = first.moments[i]
            start = bisect_left(others, (moment - largest, -1))
            for place in range(start, len(others)):
                if others[place][0] > moment + largest:
                    break
                weights[i, others[place][1]] += weight
    choices: dict[int, list[tuple[float, float]]] = defaultdict(list)
    for (i, j), weight in weights.items():
        choices[i].append((second.moments[j] - first.moments[i], weight))
    result = []
    for i, found in choices.items():
        top = max(weight for _, weight in found)
        result.append(_Vote(first.moments[i], sorted((offset, weight / top) for offset, weight in found)))
    return sorted(result, key=lambda vote: vote.moment)


def _peaks(some: Sequence[_Vote], width: float) -> list[float]:
    """The offsets where the most weight lies within `width`."""
    points = sorted(choice for vote in some for choice in vote.choices)
    sums = []
    total, left = 0.0, 0
    for right, (offset, weight) in enumerate(points):
        total += weight
        while offset - points[left][0] > width:
            total -= points[left][1]
            left += 1
        sums.append((total, left, right))
    found: list[float] = []
    for total, left, right in sorted(sums, reverse=True)[: 50 * CANDIDATES]:
        if total < 2 or len(found) == CANDIDATES:
            break
        center = (points[left][0] + points[right][0]) / 2
        if all(abs(center - other) > width / 2 for other in found):
            found.append(center)
    return found


def _path(some: Sequence[_Vote], centers: Sequence[float], half: float) -> list[tuple[int, float]]:
    """The offsets over time that the most votes agree with. Each change costs `SWITCH`."""
    # A state is (score, where its last segment began, its offset, the state before this segment).
    states: dict[int, tuple[float, int, float, object]] = {}
    top: tuple[float, int, float, object] = (0.0, 0, 0.0, None)
    for number, vote in enumerate(some):
        before = top
        for place, weight in vote.near(centers, half).items():
            state = states.get(place)
            change = before[0] - (SWITCH if before[3] or before[0] else 0)
            if state is None or change > state[0]:
                state = (max(change, 0.0), number, centers[place], before if before[0] else None)
            state = (state[0] + weight, *state[1:])
            states[place] = state
            if state[0] > top[0]:
                top = state
    path: list[tuple[int, float]] = []
    state_now: object = top
    while isinstance(state_now, tuple) and state_now[0]:
        path.append((state_now[1], state_now[2]))
        state_now = state_now[3]
    return path[::-1]


def _line(points: Sequence[tuple[float, float]]) -> tuple[float, float, float]:
    """Offset at the first point, change per second and median distance. Medians, so a few wrong points do not count."""
    step = max(1, len(points) // 200)
    some = points[::step]
    third = max(1, len(some) // 3)
    slopes = [
        (late[1] - early[1]) / (late[0] - early[0])
        for early in some[:third]
        for late in some[-third:]
        if late[0] - early[0] > 0
    ]
    slope = median(slopes) if slopes else 0.0
    start = points[0][0]
    base = median(offset - slope * (moment - start) for moment, offset in points)
    return base, slope, median(abs(offset - base - slope * (moment - start)) for moment, offset in points)


def _flat(points: Sequence[tuple[float, float]]) -> tuple[float, float]:
    offset = median(offset for _, offset in points)
    return offset, median(abs(other - offset) for _, other in points)


def _joined(before: list[tuple[float, float]], after: list[tuple[float, float]], half: float) -> bool:
    """Whether a slowly drifting clock explains two neighbours better than a jump."""
    base, slope, _ = _line(before)
    expected = base + slope * (after[0][0] - before[0][0])
    begins = _flat(after[:LEAST])[0]
    if min(abs(begins - expected), abs(begins - _flat(before[-LEAST:])[0])) > 2 * half:
        return False
    if abs(_flat(after)[0] - _flat(before)[0]) <= half / 4:
        return True
    both = before + after
    base, slope, spread = _line(both)
    start = both[0][0]
    far = sorted(abs(offset - base - slope * (moment - start)) for moment, offset in both)[int(len(both) * 0.9)]
    return far <= half and spread <= 1.3 * max(_line(before)[2], _line(after)[2]) + 0.05


def _split(points: list[tuple[float, float]]) -> list[list[tuple[float, float]]]:
    """A jump smaller than the tolerance looks like a drift at first. Cut there if this describes it much better."""

    def far(some: Sequence[tuple[float, float]]) -> float:
        # Not the median of the distances: it would not notice a third of the points on the wrong side.
        center = _flat(some)[0]
        return sum(abs(offset - center) for _, offset in some)

    base, slope, _ = _line(points)
    start = points[0][0]
    drift = sum(abs(offset - base - slope * (moment - start)) for moment, offset in points)
    best = (drift / 2 - 0.05 * len(points), 0)
    if best[0] <= 0:
        return [points]
    # First every 60th part of the log, then smaller and smaller steps around the best place.
    step = len(points) // 60 + 1
    places = range(0, len(points), step)
    while True:
        for place in places:
            if place < LEAST or len(points) - place < LEAST:
                continue
            if abs(_flat(points[place:])[0] - _flat(points[:place])[0]) > 0.5:
                best = min(best, (far(points[:place]) + far(points[place:]), place))
        if step == 1 or not best[1]:
            break
        wide, step = step, max(1, step // 10)
        places = range(best[1] - wide, best[1] + wide, step)
    return [points[: best[1]], points[best[1] :]] if best[1] else [points]


def _steady(some: Sequence[_Vote], half: float) -> list[tuple[float, float]]:
    """The votes along the best straight line through two of them. Finds a drift where few events are far apart."""
    size = some[-1].moment - some[0].moment
    sample = some[:: len(some) // 300 + 1]
    anchors = [(vote.moment, max(vote.choices, key=lambda c: c[1])[0]) for vote in some[:: len(some) // 24 + 1]]
    top = (0.0, 0.0, 0.0)
    for place, (early, left) in enumerate(anchors):
        for late, right in anchors[place + 1 :]:
            if late - early < size / 10 or abs(slope := (right - left) / (late - early)) > FASTEST:
                continue
            base = left - slope * early
            weight = 0.0
            for vote in sample:
                middle = base + slope * vote.moment
                if best := vote.best(middle - half, middle + half):
                    weight += best[1]
            top = max(top, (weight, base, slope))
    _, base, slope = top
    points = []
    for vote in some:
        middle = base + slope * vote.moment
        if top[0] and (best := vote.best(middle - half, middle + half)):
            points.append((vote.moment, best[0]))
    return points


def _supported(
    some: Sequence[_Vote],
    points: list[tuple[float, float]],
    weight: float,
    centers: Sequence[float],
    half: float,
    largest: float,
) -> tuple[bool, tuple[float, float] | None]:
    """Whether the lines agree more than chance would, and the best other offset for the same lines."""
    low, high = min(offset for _, offset in points), max(offset for _, offset in points)
    inside = [vote for vote in some if points[0][0] <= vote.moment <= points[-1][0]]
    everything, around = 0.0, 0.0
    for vote in inside:
        for offset, share in vote.choices:
            everything += share
            if low - 10 * half <= offset < low - half or high + half < offset <= high + 10 * half:
                around += share
    chance = max(around / 9, everything * half / largest, 1e-9)
    if weight < LEAST or weight <= chance:
        return False, None
    # Upper bound for the probability that so much weight meets by chance, times the number of places it could do so.
    windows = largest / half * CHUNKS
    if weight - chance + weight * log(chance / weight) + log(windows) > log(DOUBT):
        return False, None
    others: dict[int, float] = defaultdict(float)
    for vote in inside:
        for place, share in vote.near(centers, half).items():
            if not low - 2 * half <= centers[place] <= high + 2 * half:
                others[place] += share
    if not others:
        return True, None
    place = max(others, key=lambda key: others[key])
    return True, (centers[place], others[place] / weight)


def match(first: Log, second: Log, *, tolerance: float = 2.0, largest: float = 1.5 * DAY) -> Match:
    """Search offsets up to `largest`. Lines of one event may be `tolerance` seconds from the usual distance."""
    some = votes(first, second, largest)
    if len(some) < LEAST:
        return Match([], len(some), f"only {len(some)} lines of {first.name} share a rare value with {second.name}")
    width = 2 * tolerance
    size = max(50, len(some) // CHUNKS + 1)
    centers: list[float] = []
    for part in [some, *(some[start : start + size] for start in range(0, len(some), size))]:
        for peak in _peaks(part, width):
            if all(abs(peak - other) > tolerance / 2 for other in centers):
                centers.append(peak)

    centers.sort()
    path = _path(some, centers, tolerance)
    groups: list[tuple[list[tuple[float, float]], float]] = []
    for place, (start, center) in enumerate(path):
        end = path[place + 1][0] if place + 1 < len(path) else len(some)
        points, weight = [], 0.0
        for vote in some[start:end]:
            if best := vote.best(center - tolerance, center + tolerance):
                points.append((vote.moment, best[0]))
                weight += best[1]
        if not points:
            continue
        if groups and _joined(groups[-1][0], points, tolerance):
            groups[-1] = (groups[-1][0] + points, groups[-1][1] + weight)
        else:
            groups.append((points, weight))

    line = _steady(some, tolerance)
    if len(line) > sum(len(points) for points, _ in groups if len(points) >= LEAST) + SWITCH:
        groups = [(line, float(len(line)))]

    segments: list[Segment] = []
    weak = ""
    for points, weight in groups:
        good, rival = _supported(some, points, weight, centers, tolerance, largest)
        if not good:
            weak = weak or "the lines that share values do not agree about the distance"
            continue
        if rival and rival[1] > 0.7:
            weak = f"the lines fit {_flat(points)[0]:+.0f} s and {rival[0]:+.0f} s nearly equally well"
            continue
        segments += [_segment(part, rival) for part in _split(points)]
    why_not = "" if segments else weak or "no two lines belong together"
    return Match(segments, len(some), why_not, some[0].moment, some[-1].moment)


def _segment(points: list[tuple[float, float]], rival: tuple[float, float] | None) -> Segment:
    start, end = points[0][0], points[-1][0]
    offset, spread = _flat(points)
    base, slope, rest = _line(points)
    if len(points) > LEAST and abs(slope) * (end - start) > max(1.0, 4 * rest):
        return Segment(start, end, base, rest, slope * DAY, len(points), rival)
    return Segment(start, end, offset, spread, 0.0, len(points), rival)
