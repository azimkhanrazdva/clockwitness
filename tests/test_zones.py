from __future__ import annotations

import io
import json
import struct
import tarfile
import zipfile
from importlib import import_module, resources
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from clockwitness import zones
from clockwitness.zones import Copy, newest, offset, old_rules, scan, unpack

TODAY = 1_798_286_405
"""26 December 2026"""
SUMMER_2024 = 1_720_000_000


def compiled(posix: str, first: int) -> bytes:
    """The smallest time zone file: one offset, and a rule for all times."""
    name = b"X\0"
    header = b"TZif2" + bytes(15) + struct.pack(">6l", 0, 0, 0, 0, 1, len(name))
    body = struct.pack(">lbb", first, 0, 0) + name
    return header + body + header + body + f"\n{posix}\n".encode()


def installed(name: str) -> bytes:
    return resources.files("tzdata").joinpath("zoneinfo", *name.split("/")).read_bytes()


@pytest.fixture
def old_copy(tmp_path: Path) -> Path:
    top = tmp_path / "usr" / "share" / "zoneinfo"
    for folder in ("Asia", "America", "posix/Asia", "posix/America"):
        (top / folder).mkdir(parents=True)
    (top / "Asia" / "Almaty").write_bytes(compiled("<+06>-6", 21600))
    (top / "Asia" / "Tashkent").write_bytes(compiled("<+05>-5", 18000))
    (top / "America" / "Mexico_City").write_bytes(compiled("CST6CDT,M4.1.0,M10.5.0", -21600))
    (top / "tzdata.zi").write_text("# version 2022a\n# This zic input file is in the public domain.\n")
    return tmp_path


def only(copies: list[Copy]) -> Copy:
    (copy,) = copies
    return copy


def test_an_old_folder(old_copy: Path) -> None:
    copy = only(list(scan(old_copy, TODAY)))
    assert (copy.kind, copy.release, copy.older_than) == ("folder", "2022a", "2024a")
    (almaty,) = copy.wrong
    assert (almaty.zone, almaty.shows, almaty.right, almaty.fixed_in) == ("Asia/Almaty", 21600, 18000, "2024a")
    # Mexico is right in winter and wrong again in April.
    mexico = next(zone for zone in copy.stale if zone.zone == "America/Mexico_City")
    assert mexico.next_wrong is not None and mexico.next_wrong > TODAY


def test_another_day(old_copy: Path) -> None:
    copy = only(list(scan(old_copy, SUMMER_2024)))
    assert {zone.zone for zone in copy.wrong} == {"Asia/Almaty", "America/Mexico_City"}


def test_a_new_folder(tmp_path: Path) -> None:
    (tmp_path / "America").mkdir()
    (tmp_path / "Asia").mkdir()
    (tmp_path / "Asia" / "Almaty").write_bytes(installed("Asia/Almaty"))
    copy = only(list(scan(tmp_path, TODAY)))
    assert copy.stale == []


@pytest.mark.parametrize("head", [b"\x01\x00\x04TZDB\x00\x01\x00\x052022a"])
def test_java(tmp_path: Path, head: bytes) -> None:
    (tmp_path / "tzdb.dat").write_bytes(head + bytes(100))
    copy = only(list(scan(tmp_path, TODAY)))
    assert (copy.kind, copy.release) == ("Java", "2022a")
    wrong = {zone.zone: zone for zone in copy.wrong}
    assert wrong["Asia/Almaty"].shows == 21600
    assert "Africa/Cairo" not in wrong  # there the old rules are right in winter
    assert "Africa/Cairo" in {zone.zone for zone in copy.stale}


def test_other_files_are_left_alone(tmp_path: Path) -> None:
    (tmp_path / "tzdb.dat").write_bytes(b"something else")
    (tmp_path / "zoneinfo.zip").write_bytes(b"no archive")
    (tmp_path / "Asia").mkdir()
    (tmp_path / "America").mkdir()
    (tmp_path / "Asia" / "Almaty").write_bytes(b"TZif, but damaged")
    assert [copy.stale for copy in scan(tmp_path, TODAY)] == [[]]


def test_archives(tmp_path: Path) -> None:
    with zipfile.ZipFile(tmp_path / "zoneinfo.zip", "w") as go:
        go.writestr("Asia/Almaty", compiled("<+06>-6", 21600))
    with tarfile.open(tmp_path / "dateutil-zoneinfo.tar.gz", "w:gz") as python:
        content = compiled("<+06>-6", 21600)
        item = tarfile.TarInfo("Asia/Almaty")
        item.size = len(content)
        python.addfile(item, io.BytesIO(content))
        link = tarfile.TarInfo("Asia/Qostanay")
        link.type, link.linkname = tarfile.LNKTYPE, "Asia/Almaty"
        python.addfile(link)
    found = {Path(copy.path).name: {zone.zone for zone in copy.wrong} for copy in scan(tmp_path, TODAY)}
    assert found == {"zoneinfo.zip": {"Asia/Almaty"}, "dateutil-zoneinfo.tar.gz": {"Asia/Almaty", "Asia/Qostanay"}}


def test_a_container(old_copy: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as files:
        files.add(old_copy / "usr", "usr")
        outside = tarfile.TarInfo("../zoneinfo-outside")
        files.addfile(outside)
        other = tarfile.TarInfo("etc/passwd")
        files.addfile(other)
    archive.seek(0)
    target = tmp_path_factory.mktemp("new") / "inside"
    target.mkdir()
    unpack(archive, target)
    assert only(list(scan(target, TODAY))).wrong[0].zone == "Asia/Almaty"
    assert not (target.parent / "zoneinfo-outside").exists()
    assert not (target / "etc").exists()


def test_our_rules_agree_with_the_package() -> None:
    """The table was made from the releases themselves. Here the newest one must agree with it, hour by hour."""
    if import_module("tzdata").IANA_VERSION != newest():
        pytest.skip("another release of tzdata is installed")
    for name in old_rules():
        zone = ZoneInfo.from_file(io.BytesIO(installed(name)))
        for moment in range(1_451_606_400, 1_924_000_000, 5 * 86400 + 3600):
            assert offset(name, moment) == zones._seconds(zone, moment), (name, moment)


def test_the_table() -> None:
    data = json.loads((resources.files("clockwitness") / "old_rules.json").read_text(encoding="utf-8"))
    assert data["oldest"] == "2016a"
    almaty = old_rules()["Asia/Almaty"][-1]
    assert (almaty.fixed_in, almaty.at(1_709_229_599), almaty.at(1_709_229_600)) == ("2024a", None, 21600)
    assert offset("Asia/Almaty", 1_709_229_599) == 21600
    assert offset("Asia/Almaty", 1_709_229_600) == 18000


def test_an_unknown_zone() -> None:
    with pytest.raises(KeyError):
        offset("Asia/Nowhere", 0)
    with pytest.raises(KeyError):
        offset("../secret", 0)
