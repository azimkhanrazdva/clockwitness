from __future__ import annotations

from collections.abc import Callable

from helpers import ALMATY_CHANGE, DAY, START, pair

from clockwitness.explain import Verdict, clock, explain, length, localize
from clockwitness.match import match
from clockwitness.times import read

HOUR = 3600


def verdict(clock: Callable[[float], float], mark: str = "", zone: str | None = None, **options: float) -> Verdict:
    left, right = pair(clock, mark=mark, **options)  # type: ignore[arg-type]
    first, second = read("firewall", left), read("app", right)
    return explain(match(first, second), first, second, zone=zone)


def text(found: Verdict) -> str:
    return "\n".join([found.title, *found.details, found.advice])


def test_the_same_clock() -> None:
    assert verdict(lambda _: 0, "Z").kind == "same"
    utc = verdict(lambda _: 0)
    assert utc.kind == "same"
    assert "UTC without saying so" in text(utc)


def test_old_rules() -> None:
    found = verdict(lambda _: 6 * HOUR, zone="Asia/Almaty")
    assert found.kind == "old-rules"
    assert "before release 2024a" in text(found)
    assert "since 1 Mar 2024" in text(found)
    assert "here they show UTC+06:00, right is UTC+05:00" in text(found)


def test_right_rules() -> None:
    found = verdict(lambda t: (6 if t < ALMATY_CHANGE else 5) * HOUR, zone="Asia/Almaty")
    assert found.kind == "local"
    assert "Read this log as Asia/Almaty" in text(found)


def test_right_rules_name_the_place() -> None:
    found = verdict(lambda t: (6 if t < ALMATY_CHANGE else 5) * HOUR)
    assert "this is the time in Asia/Almaty, Asia/Qostanay" in found.details


def test_unknown_place() -> None:
    found = verdict(lambda _: 6 * HOUR)
    assert found.kind == "local"
    assert "Asia/Bishkek" in text(found)
    assert "old time zone data (before 2024a) show in" in text(found)
    assert "Asia/Almaty" in text(found)


def test_old_rules_with_summer_time() -> None:
    """Mexico has had no summer time since October 2022."""
    summer = 1_688_000_000
    found = verdict(lambda _: -5 * HOUR, zone="America/Mexico_City", start=summer)
    assert found.kind == "old-rules"
    assert "before release 2022f" in text(found)


def test_a_clock_moved_by_hand() -> None:
    moved = ALMATY_CHANGE + 30_000
    found = verdict(lambda t: (6 if t < moved else 5) * HOUR, "+06:00", "Asia/Almaty")
    assert found.kind == "old-rules"
    assert "by hand" in text(found)
    assert "it jumps 1 h back" in text(found)


def test_old_rules_but_the_zone_is_written() -> None:
    found = verdict(lambda _: 6 * HOUR, "+06:00", "Asia/Almaty")
    assert found.kind == "old-rules"
    assert "the clock is right" in found.title


def test_local_time_with_a_wrong_mark() -> None:
    found = verdict(lambda _: 5 * HOUR, "Z")
    assert found.kind == "zone"
    assert "it writes UTC+00:00, but the hour is that of UTC+05:00" in found.details


def test_wrong_zone() -> None:
    found = verdict(lambda _: 3 * HOUR, zone="Asia/Almaty")
    assert found.kind == "zone"
    assert "2 h behind the time in Asia/Almaty" in found.title


def test_a_wrong_clock() -> None:
    slow = verdict(lambda _: -431, "Z")
    assert (slow.kind, slow.title) == ("clock", "the clock is 7 min 11 s behind")
    drift = verdict(lambda t: 7 * (t - START) / DAY, "Z")
    assert drift.kind == "clock"
    assert any("gains 7.0 s a day" in detail for detail in drift.details)


def test_local_time_and_a_wrong_clock() -> None:
    found = verdict(lambda _: 5 * HOUR + 43, zone="Asia/Tashkent")
    assert found.kind == "local"
    assert "besides, its clock is 43.2 s ahead" in found.details


def test_a_reference_without_a_zone() -> None:
    left, right = pair(lambda _: 0, mark="Z")
    first, second = read("b", right), read("a", left)
    naive, _ = pair(lambda _: 0)
    first = read("firewall", [line.replace("Z ", " ", 1) for line in naive])
    second = read("app", pair(lambda _: -5 * HOUR, mark="Z")[1])
    found = explain(match(first, second), first, second)
    assert found.kind == "clock"
    assert "--reference-zone" in text(found)
    local = localize(first, "Asia/Tashkent")
    assert explain(match(local, second), local, second).kind == "same"


def test_the_part_that_nobody_saw() -> None:
    left, right = pair(lambda _: 0, mark="Z")
    foreign = pair(lambda _: 0, mark="Z", seed=8)[1]
    first, second = read("firewall", left), read("app", right[:100] + foreign[100:])
    assert "nothing can be said about the time after" in text(explain(match(first, second), first, second))


def test_words_for_numbers() -> None:
    assert [clock(s) for s in (0, 20700, -12600)] == ["+00:00", "+05:45", "-03:30"]
    assert [length(s) for s in (0.24, -61, 3600, 90061)] == ["0.2 s", "1 min 1 s", "1 h", "1 d 1 h 1 min 1 s"]
