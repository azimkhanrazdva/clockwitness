"""Time zones: what they are now, what older releases of the tz database said, and where old copies lie around."""

from __future__ import annotations

import io
import json
import os
import re
import struct
import tarfile
import zipfile
from bisect import bisect_right
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from functools import cache, partial
from importlib import import_module, resources
from pathlib import Path
from typing import Any, BinaryIO
from zoneinfo import ZoneInfo

from .times import DAY

LIMIT = 8 << 20
"""Nothing that this module reads is larger. A file that claims to be is skipped."""


@dataclass(frozen=True)
class OldRule:
    zone: str
    fixed_in: str
    """The release of the tz database that replaced this rule."""
    published: str
    wrong_from: int
    offsets: tuple[tuple[int, int], ...]
    until: int

    def at(self, moment: float) -> int | None:
        """The offset that this rule gives, None where it was still right."""
        if not self.wrong_from <= moment < self.until:
            return None
        return self.offsets[bisect_right(self.offsets, moment, key=lambda step: step[0]) - 1][1]


@cache
def _data() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((resources.files(__package__) / "old_rules.json").read_text(encoding="utf-8"))
    return data


def newest() -> str:
    """The newest release of the tz database that the list of replaced rules knows."""
    return str(_data()["newest"])


@cache
def old_rules() -> dict[str, tuple[OldRule, ...]]:
    data = _data()

    def rule(zone: str, number: int) -> OldRule:
        found = data["rules"][number]
        steps = tuple((start, offset) for start, offset in found["offsets"])
        return OldRule(zone, found["fixed_in"], found["published"], found["wrong_from"], steps, data["until"])

    return {zone: tuple(rule(zone, number) for number in numbers) for zone, numbers in data["zones"].items()}


@cache
def names() -> tuple[str, ...]:
    """One name for each place, without older names such as Asia/Dacca."""
    text = (resources.files("tzdata") / "zoneinfo" / "zone.tab").read_text(encoding="utf-8")
    return tuple(sorted(line.split("\t")[2] for line in text.splitlines() if line and not line.startswith("#")))


@cache
def _packaged(name: str) -> ZoneInfo:
    """From the package tzdata, not from the system, whose copy may be the old one that we look for."""
    if name not in (resources.files("tzdata") / "zones").read_text(encoding="utf-8").split():
        raise KeyError(name)
    with resources.files("tzdata").joinpath("zoneinfo", *name.split("/")).open("rb") as file:
        return ZoneInfo.from_file(file, key=name)


@cache
def _release() -> str:
    return str(import_module("tzdata").IANA_VERSION)


def _seconds(zone: ZoneInfo, moment: float) -> int:
    difference = datetime.fromtimestamp(moment, zone).utcoffset()
    return int(difference.total_seconds()) if difference else 0


def offset(zone: str, moment: float) -> int:
    """How far the zone is ahead of UTC, in seconds. KeyError if there is no such zone."""
    steps = _data()["now"].get(zone)
    # The package tzdata can be older than our list, or newer.
    if steps and steps[0][0] <= moment < _data()["until"] and _release() <= newest():
        return int(steps[bisect_right(steps, moment, key=lambda step: step[0]) - 1][1])
    return _seconds(_packaged(zone), moment)


@dataclass(frozen=True)
class Stale:
    """A zone that an old copy of the tz database gets wrong."""

    zone: str
    fixed_in: str
    shows: int
    """Offset at the moment of the scan."""
    right: int
    next_wrong: int | None
    """If it is right at the moment: when it goes wrong again."""


@dataclass
class Copy:
    """One copy of the tz database."""

    path: str
    kind: str
    release: str
    """What the copy says about itself, if it does."""
    stale: list[Stale]

    @property
    def wrong(self) -> list[Stale]:
        return [zone for zone in self.stale if zone.shows != zone.right]

    @property
    def older_than(self) -> str:
        """The first release that this copy cannot be, because it lacks a change of it."""
        return min((zone.fixed_in for zone in self.stale), default="")


def _stale(zone: str, moment: float, seen: Callable[[float], int]) -> Stale | None:
    """Compare a copy with the present rules, from two days after `moment` back to 2016 and on to 2030."""
    rules = old_rules()[zone]
    starts = {start for rule in rules for start, _ in rule.offsets} | {start for start, _ in _data()["now"][zone]}
    # A day after each change. The change itself is a few seconds later in copies that count leap seconds.
    probes = sorted(start + DAY for start in starts if start > rules[0].wrong_from - DAY)
    different = [probe for probe in probes if seen(probe) != offset(zone, probe)]
    if not different:
        return None
    same = [rule for rule in rules if all(rule.at(p) in (None, seen(p)) for p in probes if p >= rule.wrong_from)]
    later = [probe - DAY for probe in different if probe - DAY > moment]
    # Copies from before the first release in the list follow none of its rules.
    fixed = same[-1].fixed_in if same else rules[0].fixed_in
    return Stale(zone, fixed, seen(moment), offset(zone, moment), later[0] if later else None)


def _compiled(files: dict[str, bytes], moment: float) -> list[Stale]:
    found = []
    for name, content in files.items():
        try:
            stale = _stale(name, moment, partial(_seconds, ZoneInfo.from_file(io.BytesIO(content))))
        except (ValueError, OverflowError, EOFError, IndexError, struct.error):  # not a time zone, or a damaged one
            continue
        if stale:
            found.append(stale)
    return sorted(found, key=lambda stale: stale.zone)


def _before(release: str, moment: float) -> list[Stale]:
    """For copies in a format of their own: the zones that changed after the release it names."""
    found = []
    for zone, rules in old_rules().items():
        late = [rule for rule in rules if release < rule.fixed_in]
        if not late:
            continue

        def seen(when: float, zone: str = zone, rule: OldRule = late[0]) -> int:
            old = rule.at(when)
            return offset(zone, when) if old is None else old

        if stale := _stale(zone, moment, seen):
            found.append(stale)
    return sorted(found, key=lambda stale: stale.zone)


_RELEASE = re.compile(r"\b((?:19|20)\d\d[a-z]{1,2})\b")


def _java(file: BinaryIO) -> str | None:
    """tzdb.dat of Java begins with a type byte, TZDB, the number of releases and the name of each."""
    head = file.read(64)
    if not head.startswith(b"\x01\x00\x04TZDB"):
        return None
    found = _RELEASE.search(head[9:].decode("latin-1"))
    return found[1] if found else None


def _folder(path: Path, moment: float) -> Copy | None:
    """A folder with compiled zones, as in /usr/share/zoneinfo."""
    files = {}
    for name in old_rules():
        file = path / name
        try:
            if file.is_file() and file.stat().st_size < LIMIT:
                files[name] = file.read_bytes()
        except OSError:
            continue
    if not any(content.startswith(b"TZif") for content in files.values()):
        return None
    release = ""
    for name, pattern in (("+VERSION", _RELEASE), ("tzdata.zi", re.compile(r"# version (\d{4}[a-z]+)"))):
        try:
            with open(path / name, encoding="utf-8", errors="replace") as file_:
                found = pattern.search(file_.read(200))
        except OSError:
            continue
        if found:
            release = found[1]
            break
    return Copy(str(path), "folder", release, _compiled(files, moment))


def _archive(path: Path, moment: float) -> Copy | None:
    """zoneinfo.zip of Go and dateutil-zoneinfo.tar.gz of Python."""
    files: dict[str, bytes] = {}
    wanted = old_rules()
    if path.name == "zoneinfo.zip":
        with zipfile.ZipFile(path) as archive:
            for item in archive.infolist():
                if item.filename in wanted and item.file_size < LIMIT:
                    files[item.filename] = archive.read(item)
    else:
        with tarfile.open(path) as archive_:
            members = {item.name.removeprefix("./"): item for item in archive_.getmembers()}
            for name in wanted:
                item_ = members.get(name)
                if item_ is not None and item_.islnk():
                    item_ = members.get(item_.linkname.removeprefix("./"))
                if item_ is not None and item_.isfile() and item_.size < LIMIT:
                    file = archive_.extractfile(item_)
                    files[name] = file.read() if file else b""
    return Copy(str(path), "archive", "", _compiled(files, moment)) if files else None


def scan(top: Path, moment: float) -> Iterator[Copy]:
    """Every copy of the tz database below a folder. Links are not followed, except for `top` itself."""
    for place, folders, files in os.walk(top.resolve()):
        path = Path(place)
        if "Asia" in folders and "America" in folders and (copy := _folder(path, moment)):
            yield copy
            folders.clear()  # below are only the zones, and perhaps the same ones again in posix and right
            continue
        for name in files:
            try:
                if name.lower() == "tzdb.dat":
                    with open(path / name, "rb") as file:
                        release = _java(file)
                    if release:
                        yield Copy(str(path / name), "Java", release, _before(release, moment))
                elif name in ("zoneinfo.zip", "dateutil-zoneinfo.tar.gz") and (found := _archive(path / name, moment)):
                    yield found
            except (OSError, tarfile.TarError, zipfile.BadZipFile, EOFError):
                continue


def unpack(archive: BinaryIO, target: Path) -> int:
    """Take from a tar archive, such as that of docker export, only what `scan` looks at."""
    count = 0
    with tarfile.open(fileobj=archive, mode="r|*") as files:
        for item in files:
            name = item.name.lower()
            if "zoneinfo" not in name and not name.endswith("/tzdb.dat") or item.size > LIMIT:
                continue
            try:
                files.extract(item, target, filter="data")
                count += 1
            except (OSError, KeyError, tarfile.FilterError):  # a link that leads out of the archive or to nothing
                continue
    return count
