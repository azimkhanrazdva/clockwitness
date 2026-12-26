"""Build src/clockwitness/old_rules.json: which time zone rules were replaced by later releases of the tz database.

    python tools/old_rules.py

Every release of the packages pytz and tzdata contains the whole database as it was then. This script downloads them
from PyPI, computes the offsets that each release gives from 2016 to 2030, and keeps those that the newest release
contradicts. Between them the two packages have nearly every release since 2016. Where one is missing, the next one
counts as the repair.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import urllib.request
import zipfile
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

START = int(datetime(2016, 1, 1, tzinfo=UTC).timestamp())
END = int(datetime(2031, 1, 1, tzinfo=UTC).timestamp())
WEEK = 7 * 86400
TARGET = Path(__file__).parent.parent / "src" / "clockwitness" / "old_rules.json"
Steps = tuple[tuple[int, int], ...]


def fetch(address: str) -> bytes:
    with urllib.request.urlopen(address, timeout=60) as answer:  # noqa: S310
        data: bytes = answer.read()
        return data


def steps(content: bytes) -> Steps:
    """The offsets of a zone in seconds, each with the moment from which it holds."""
    zone = ZoneInfo.from_file(io.BytesIO(content))

    def offset(moment: int) -> int:
        difference = datetime.fromtimestamp(moment, zone).utcoffset()
        assert difference is not None
        return int(difference.total_seconds())

    found = [(START, offset(START))]
    for left in range(START, END, WEEK):
        right = min(left + WEEK, END)
        if offset(right) == found[-1][1]:
            continue
        low, high = left, right
        while high - low > 1:
            middle = (low + high) // 2
            low, high = (middle, high) if offset(middle) == found[-1][1] else (low, middle)
        found.append((high, offset(high)))
    return tuple(found)


def release(file: dict[str, str]) -> tuple[str, bool, str, dict[str, bytes]]:
    content = fetch(file["url"])
    if hashlib.sha256(content).hexdigest() != file["sha256"]:
        raise SystemExit(f"{file['url']}: wrong checksum")
    with zipfile.ZipFile(io.BytesIO(content)) as wheel:
        source = wheel.read(f"{file['package']}/__init__.py").decode()
        name = re.search(r"(?:OLSON|IANA)_VERSION = ['\"](\w+)['\"]", source)
        if name is None:
            raise SystemExit(f"{file['url']}: no version in {source[:300]!r}")
        zones, folder = {}, f"{file['package']}/zoneinfo/"
        for path in wheel.namelist():
            data = wheel.read(path) if path.startswith(folder) else b""
            if data.startswith(b"TZif") and not path.endswith("/Factory"):
                zones[path.removeprefix(folder)] = data
    return name[1], file["package"] == "pytz", file["day"], zones


def main() -> None:
    wheels = []
    # Until 2020 the name tzdata belonged to a different package.
    for package, since in (("pytz", "2016"), ("tzdata", "2020")):
        for files in json.loads(fetch(f"https://pypi.org/pypi/{package}/json"))["releases"].values():
            for file in files:
                if file["filename"].endswith("-py2.py3-none-any.whl") and file["upload_time"] >= since:
                    day, checksum = file["upload_time"][:10], file["digests"]["sha256"]
                    wheels.append({"package": package, "url": file["url"], "sha256": checksum, "day": day})
    with ThreadPoolExecutor(8) as pool:
        found = sorted(pool.map(release, wheels), key=lambda item: item[:3])
    releases: dict[str, tuple[str, dict[str, bytes]]] = {}
    # tzdata is the official package. That of pytz 2022b has a wrong Africa/Freetown, for example.
    for name, _, day, zones in found:
        releases.setdefault(name, (day, zones))
    names = list(releases)
    print(f"{len(names)} releases, {names[0]} to {names[-1]}")

    known: dict[bytes, Steps] = {}
    rules: list[object] = []
    numbers: dict[str, int] = {}
    result: dict[str, list[int]] = {}
    current: dict[str, Steps] = {}
    for zone, content in releases[names[-1]][1].items():
        history = []
        for name in names:
            old = releases[name][1].get(zone)
            if old is None:
                continue
            if old not in known:
                known[old] = steps(old)
            history.append((name, known[old]))
        now = known[content]
        for (_, before), (name, after) in zip(history, history[1:], strict=False):
            if before == after:
                continue
            moments = sorted({moment for moment, _ in before + now})
            different = [m for m in moments if _at(before, m) != _at(now, m)]
            if not different:
                continue
            start = different[0]
            rule = {
                "fixed_in": name,
                "published": releases[name][0],
                "wrong_from": start,
                "offsets": [[start, _at(before, start)], *([m, o] for m, o in before if m > start)],
            }
            key = json.dumps(rule)
            if key not in numbers:
                numbers[key] = len(rules)
                rules.append(rule)
            result.setdefault(zone, []).append(numbers[key])
            current[zone] = now
    parts = [f'"newest":"{names[-1]}","oldest":"{names[0]}","until":{END}']
    for title, rows in (("zones", result), ("now", current)):
        lines = ",\n".join(f'"{zone}":{json.dumps(rows[zone], separators=(",", ":"))}' for zone in sorted(rows))
        parts.append(f'"{title}":{{\n{lines}\n}}')
    lines = ",\n".join(json.dumps(rule, separators=(",", ":")) for rule in rules)
    parts.append(f'"rules":[\n{lines}\n]')
    TARGET.write_text("{" + ",\n".join(parts) + "}\n", encoding="utf-8", newline="\n")
    print(f"{len(result)} zones, {len(rules)} replaced rules, {TARGET.stat().st_size} bytes")


def _at(offsets: Steps, moment: int) -> int:
    return offsets[bisect_right(offsets, moment, key=lambda step: step[0]) - 1][1]


if __name__ == "__main__":
    main()
