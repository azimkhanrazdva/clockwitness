from __future__ import annotations

import re
from datetime import UTC, datetime

import pytest

from clockwitness.times import LogError, read

NOON = datetime(2026, 12, 26, 12, 0, 5, tzinfo=UTC).timestamp()


@pytest.mark.parametrize(
    ("line", "zone"),
    [
        ("2026-12-26T12:00:05Z x", 0),
        ("2026-12-26 12:00:05 UTC x", 0),
        ("2026-12-26T17:00:05+05:00 x", 18000),
        ("2026-12-26 17:00:05+0500 x", 18000),
        ("2026-12-26 17:00:05 +05 x", 18000),
        ("2026-12-26 08:30:05-03:30 x", -12600),
        ("2026-12-26 12:00:05 x", None),
        ("2026/12/26 12:00:05 [error] 12#12: x", None),
        ('10.0.0.1 - - [26/Dec/2026:17:00:05 +0500] "GET / HTTP/1.1" 200', 18000),
        ("Dec 26 12:00:05 host sshd[12]: x", None),
        ("Sat Dec 26 12:00:05 2026 x", None),
        ("26.12.2026 12:00:05 x", None),
        ("26/12/2026 12:00:05 x", None),
        ("12/26/2026 12:00:05 PM x", None),
        ("11,12/26/26,12:00:05,Renew,10.0.0.5", None),
        ("1798286405 x", 0),
        ("1798286405000 x", 0),
        ('{"ts":1798286405.000000,"uid":"C1"}', 0),
        ("type=SYSCALL msg=audit(1798286405.000:42): x", 0),
    ],
)
def test_formats(line: str, zone: int | None) -> None:
    log = read("log", [line], near=NOON)
    assert log.moments == [NOON]
    assert log.zones == {zone}


def test_the_time_is_taken_out_of_the_line() -> None:
    assert read("log", ["a 2026-12-26 12:00:05.250 b"]).lines == ["a   b"]
    assert read("log", ["2026-12-26 12:00:05,250 b"]).moments == [NOON + 0.25]


def test_numbers_that_are_no_times() -> None:
    with pytest.raises(LogError, match="no times found"):
        read("log", ["id=1798286405123456789012 from 10.0.0.1", "port 1798286405-7"])


def test_impossible_times_are_skipped() -> None:
    log = read("log", ["2026-12-26 12:00:05 a", "2026-13-41 12:00:05 b", "no time"])
    assert (len(log.lines), log.skipped) == (1, 2)


def test_year_that_syslog_does_not_write() -> None:
    lines = ["Dec 31 23:59:59 host a", "Jan  1 00:00:01 host b"]
    log = read("log", lines, near=datetime(2026, 1, 1, tzinfo=UTC).timestamp())
    assert log.moments[1] - log.moments[0] == 2
    assert log.guessed_year == 2025


def test_leap_day_without_a_year() -> None:
    log = read("log", ["Feb 29 10:00:00 host a"], near=datetime(2024, 6, 1, tzinfo=UTC).timestamp())
    assert log.guessed_year == 2024


def test_day_or_month_first() -> None:
    with pytest.raises(LogError, match="--day-first"):
        read("log", ["02/03/2026 10:00:00 a"])
    march = read("log", ["02/03/2026 10:00:00 a"], day_first=True).moments[0]
    february = read("log", ["02/03/2026 10:00:00 a"], day_first=False).moments[0]
    assert march - february == 27 * 86400
    # One number above 12 is enough, even if the choice is a different one.
    assert read("log", ["02/03/2026 10:00:00 a", "02/13/2026 10:00:00 a"]).moments[0] == february


def test_pattern_for_a_line_with_several_times() -> None:
    line = '{"received":"2026-12-26T15:00:00Z","UtcTime":"2026-12-26 12:00:05"}'
    log = read("log", [line], pattern=re.compile('"UtcTime":"([^"]+)"'))
    assert log.moments == [NOON]
    assert "2026-12-26T15:00:00Z" in log.lines[0]


def test_changes_of_the_written_zone() -> None:
    log = read("log", ["2026-12-26 12:00:05+00:00 a", "2026-12-26 13:00:06+01:00 b", "2026-12-26 13:00:07+01:00 c"])
    assert log.zone_runs == [(NOON, 0), (NOON + 1, 3600)]


def test_empty() -> None:
    with pytest.raises(LogError, match="empty"):
        read("log", ["", " \n"])
