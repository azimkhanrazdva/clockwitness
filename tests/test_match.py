from __future__ import annotations

from collections.abc import Callable

import pytest
from helpers import DAY, START, pair, written

from clockwitness.match import Match, match, values
from clockwitness.times import read


def compare(clock: Callable[[float], float], **options: float) -> Match:
    left, right = pair(clock, **options)  # type: ignore[arg-type]
    return match(read("a", left), read("b", right))


@pytest.mark.parametrize("size", [0, 5, -431, 18000, -36000, 20700])
def test_a_constant_distance(size: int) -> None:
    (segment,) = compare(lambda _: size).segments
    assert segment.offset == pytest.approx(size + 0.2, abs=0.05)
    assert segment.drift == 0
    assert segment.lines == 200


def test_few_events_are_enough() -> None:
    (segment,) = compare(lambda _: 3600, count=8).segments
    assert segment.offset == pytest.approx(3600.2, abs=0.05)


def test_too_few_events() -> None:
    result = compare(lambda _: 3600, count=4)
    assert not result.segments
    assert "only 4 lines" in result.why_not


@pytest.mark.parametrize("size", [1.5, 40, -3600])
def test_a_jump(size: float) -> None:
    moved = START + 1.5 * DAY
    before, after = compare(lambda t: size if t < moved else 0).segments
    assert before.last == pytest.approx(size + 0.2, abs=0.1)
    assert after.offset == pytest.approx(0.2, abs=0.1)
    assert before.end < moved <= after.start


@pytest.mark.parametrize("count", [25, 400])
@pytest.mark.parametrize("rate", [2, -12])
def test_a_drift(rate: float, count: int) -> None:
    (segment,) = compare(lambda t: rate * (t - START) / DAY, count=count).segments
    assert segment.drift == pytest.approx(rate, abs=0.1)
    assert segment.at(START + 2 * DAY) == pytest.approx(2 * rate + 0.2, abs=0.1)


def test_a_drift_that_somebody_corrects() -> None:
    moved = START + 2 * DAY
    first, second = compare(lambda t: 10 * (t - START) / DAY if t < moved else 0, count=600).segments
    assert first.drift == pytest.approx(10, abs=0.2)
    assert (second.drift, round(second.offset, 1)) == (0, 0.2)


def test_strangers_have_no_distance() -> None:
    left, _ = pair(lambda _: 0, count=1500)
    _, right = pair(lambda _: 0, count=1500, seed=8)
    result = match(read("a", left), read("b", right))
    assert not result.segments
    assert result.why_not


def test_a_heartbeat_fits_every_minute() -> None:
    left = [f"{written(START + 60 * n, 'Z')} heartbeat of node-one" for n in range(60)]
    right = [f"{written(START + 60 * n + 0.1)} heartbeat of node-one" for n in range(60)]
    result = match(read("a", left), read("b", right))
    assert not result.segments
    assert "nearly equally well" in result.why_not


def test_a_distance_beyond_the_limit_is_not_found() -> None:
    left, right = pair(lambda _: 7200)
    assert not match(read("a", left), read("b", right), largest=3600).segments


def test_values() -> None:
    found = values("GET /files/Report-2026.pdf from 10.0.0.5:51512 user=anna@corp.kz id 7f3a-99")
    assert {"10.0.0.5", "51512", "report-2026.pdf", "report", "anna@corp.kz", "7f3a-99"} <= found
    assert not {"0.0.", "get", "id"} & found
