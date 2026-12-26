"""How well does clockwitness find the distance of two clocks? Made-up logs, for which the answer is known.

    python benchmarks/clocks.py

A firewall with a right clock and a program behind it see the same connections. The program's clock is wrong in one of
several ways. The two logs share addresses, ports and paths, some connections are missing in one of them, and the
program writes a little later. In half of the cases the firewall also sees up to four times as many other connections.
In the last two cases there is no right answer, and every distance would be a false one.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from statistics import median

from clockwitness.explain import explain
from clockwitness.match import match
from clockwitness.times import read
from clockwitness.zones import names, offset, old_rules

HOUR = 3600.0
DAY = 24 * HOUR
FIRST = 1000
"""Other cases than those that the program was tuned with, 0 to 149."""
Clock = Callable[[float], float]


def written(moment: float, mark: str) -> str:
    return datetime.fromtimestamp(moment, UTC).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + mark


def logs(
    r: random.Random, start: float, span: float, clock: Clock, mark: str, count: int
) -> tuple[list[str], list[str]]:
    left, right = [], []
    delay = r.choice((0.05, 0.3, 1.0))
    foreign = r.choice((0, 0, 1, 4))  # for each common event, how many only the firewall sees
    for number in range(count * (1 + foreign)):
        moment = start + r.random() * span
        address, port = f"10.0.{r.randrange(3)}.{r.randrange(100)}", r.randrange(1024, 65536)
        path = r.choice(("/login", "/index.html", "/api/items", f"/file/{r.randrange(300)}"))
        if r.random() < 0.9:
            left.append((moment, f"{written(moment, 'Z')} allow tcp {address}:{port} -> 192.168.1.10:443"))
        if number < count and r.random() < 0.8:
            late = moment + r.expovariate(1 / delay)
            line = f"{written(late + clock(late), mark)} INFO src={address} sport={port} GET {path} {r.randrange(9000)}"
            right.append((late, line))
    return [line for _, line in sorted(left)], [line for _, line in sorted(right)]


def case(kind: str, seed: int) -> tuple[str, bool, bool, float | None]:
    """The kind, whether the distance is right everywhere, whether the reason is, and the largest error in seconds."""
    r = random.Random(f"{kind}{seed}")
    start = 1_640_995_200 + r.random() * 4.9 * 365 * DAY
    span, count = r.choice((0.2, 1, 3, 10)) * DAY, r.choice((30, 100, 400, 1500))
    sign = r.choice((-1, 1))
    mark, zone, expected = "Z", None, "clock"
    if kind == "right":
        clock, expected = (lambda _: 0.0), "same"
    elif kind == "set wrong":
        size = sign * r.uniform(5, 420)
        clock = lambda _: size  # noqa: E731
    elif kind == "drifts":
        span, rate = 5 * DAY, sign * r.uniform(2, 15) / DAY
        clock = lambda t: rate * (t - start)  # noqa: E731
    elif kind == "jumps":
        moved, size = start + r.uniform(0.3, 0.7) * span, sign * r.uniform(10, 420)
        clock = lambda t: size if t < moved else 0.0  # noqa: E731
    elif kind == "local time":
        zone, mark, expected = r.choice(names()), "", "local"
        clock = lambda t: float(offset(zone or "", t))  # noqa: E731
    elif kind == "old rules":
        rules = [rule for some in old_rules().values() for rule in some if rule.zone in names()]
        rule = r.choice([rule for rule in rules if rule.wrong_from < 1_798_000_000])
        starts = [m for m, _ in rule.offsets if m < 1_798_000_000 and rule.at(m) != offset(rule.zone, m)]
        start = r.choice(starts) - r.random() * span / 3
        zone, mark, expected = rule.zone, "", "old-rules"

        def clock(t: float) -> float:
            old = rule.at(t)
            return float(offset(rule.zone, t) if old is None else old)

    else:
        clock, expected = (lambda _: 0.0), "unknown"

    if kind == "nothing in common":
        first, _ = logs(r, start, span, clock, mark, count)
        _, second = logs(r, start, span, clock, mark, count)
    elif kind == "only a heartbeat":
        beats = [start + 60 * n for n in range(count)]
        first = [f"{written(t, 'Z')} heartbeat from node-one" for t in beats]
        second = [f"{written(t + 0.2, 'Z')} heartbeat from node-one" for t in beats]
    else:
        first, second = logs(r, start, span, clock, mark, count)

    left, right = read("a", first), read("b", second, near=start)
    if kind == "old rules" and all(clock(t) == offset(zone or "", t) for t in left.moments):
        expected = "local"  # by chance no event happened while the old rules were wrong
    found = match(left, right)
    verdict = explain(found, left, right, zone=zone)
    if expected == "unknown":
        return kind, not found.segments, verdict.kind == "unknown", None
    if not found.segments:
        return kind, False, False, None
    errors = []
    for segment in found.segments:
        for n in range(11):
            moment = segment.start + (segment.end - segment.start) * n / 10
            errors.append(abs(segment.at(moment) - clock(moment)))
    # UTC all year is local time in some places, and then the verdict "same" is right as well.
    good = verdict.kind == expected or (kind == "local time" and verdict.kind == "same")
    return kind, max(errors) <= 2.0, good, max(errors)


def main() -> None:
    kinds = "right|set wrong|drifts|jumps|local time|old rules|nothing in common|only a heartbeat".split("|")
    work = [(kind, seed) for seed in range(FIRST, FIRST + 150) for kind in kinds]
    total: Counter[str] = Counter()
    distance: Counter[str] = Counter()
    reason: Counter[str] = Counter()
    errors: dict[str, list[float]] = {kind: [] for kind in kinds}
    with ProcessPoolExecutor(8) as pool:
        for kind, near, right, error in pool.map(case, *zip(*work, strict=True), chunksize=10):
            total[kind] += 1
            distance[kind] += near
            reason[kind] += right
            if error is not None:
                errors[kind].append(error)
    print("| The clock of the second log | Distance right | Reason right | Usual error |")
    print("|---|---:|---:|---:|")
    for kind in kinds:
        usual = f"{median(errors[kind]):.2f} s" if errors[kind] else ""
        print(f"| {kind} | {distance[kind]} of {total[kind]} | {reason[kind]} of {total[kind]} | {usual} |")


if __name__ == "__main__":
    main()
