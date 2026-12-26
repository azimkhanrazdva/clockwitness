from __future__ import annotations

import gzip
import io
import json
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from helpers import pair

from clockwitness.cli import main


@pytest.fixture(autouse=True)
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    left, old = pair(lambda _: 21600)
    _, right = pair(lambda _: 0, mark="Z")
    for name, lines in {"firewall.log": left, "old.log": old, "right.log": right}.items():
        Path(name).write_text("\n".join(lines), encoding="utf-8")
    return tmp_path


def test_exit_codes(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["logs", "firewall.log", "right.log"]) == 0
    assert main(["logs", "firewall.log", "right.log", "old.log", "--zone", "Asia/Almaty"]) == 1
    text = capsys.readouterr().out
    assert "old.log: old time zone data" in text
    assert "+6 h   from 200 events" in text
    Path("other.log").write_text("2024-03-01 10:00:00 nothing in common\n", encoding="utf-8")
    assert main(["logs", "firewall.log", "other.log"]) == 3


def test_seconds_that_a_program_cuts_off(capsys: pytest.CaptureFixture[str]) -> None:
    left, right = pair(lambda _: 5 * 3600 - 0.9)
    Path("a.log").write_text("\n".join(left), encoding="utf-8")
    Path("b.log").write_text("\n".join(right), encoding="utf-8")
    main(["logs", "a.log", "b.log"])
    assert "+5 h   from" in capsys.readouterr().out


def test_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["logs", "firewall.log", "old.log", "--format", "json"]) == 1
    (found,) = json.loads(capsys.readouterr().out)
    (segment,) = found["segments"]
    assert (found["verdict"], segment["events"]) == ("local", 200)
    assert segment["seconds_ahead"] == pytest.approx(21600.2, abs=0.01)
    assert segment["from"].endswith("+00:00")


def test_compressed_and_utf16_files() -> None:
    data = Path("right.log").read_bytes()
    Path("right.gz").write_bytes(gzip.compress(data))
    Path("wide.log").write_bytes(data.decode().encode("utf-16"))
    assert main(["logs", "firewall.log", "right.gz", "wide.log"]) == 0


@pytest.mark.parametrize(
    ("arguments", "words"),
    [
        (["logs", "firewall.log", "missing.log"], "missing.log"),
        (["logs", "firewall.log", "empty.log"], "empty"),
        (["logs", "firewall.log", "words.log"], "no times found"),
        (["scan", "missing"], "no folder"),
        (["scan", "words.log"], "no readable tar"),
    ],
)
def test_problems(arguments: list[str], words: str, capsys: pytest.CaptureFixture[str]) -> None:
    Path("empty.log").write_text("", encoding="utf-8")
    Path("words.log").write_text("no time here\n" * 3, encoding="utf-8")
    assert main(arguments) == 2
    assert words in capsys.readouterr().err


@pytest.mark.parametrize(
    "arguments",
    [
        ["logs", "firewall.log", "old.log", "--zone", "Almaty"],
        ["logs", "firewall.log", "old.log", "--time", "("],
        ["logs", "firewall.log", "old.log", "--time", "no group"],
        ["logs", "firewall.log", "old.log", "--tolerance", "0"],
        ["scan", ".", "--at", "yesterday"],
    ],
)
def test_wrong_options(arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        main(arguments)
    assert stop.value.code == 2


def java(release: str) -> bytes:
    return b"\x01\x00\x04TZDB\x00\x01\x00\x05" + release.encode() + bytes(50)


def test_scan(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scan", "."]) == 0
    assert "No copy" in capsys.readouterr().out
    Path("tzdb.dat").write_bytes(java("2099a"))
    assert main(["scan", "."]) == 0
    assert "up to date" in capsys.readouterr().out
    Path("tzdb.dat").write_bytes(java("2022a"))
    assert main(["scan", ".", "--at", "2026-12-26", "--all"]) == 1
    text = capsys.readouterr().out
    assert "Asia/Almaty: shows UTC+06:00, right is UTC+05:00 (repaired in 2024a)" in text
    assert "1 copies, 1 wrong on 2026-12-26" in text
    assert main(["scan", ".", "--at", "2026-12-26", "--format", "json"]) == 1
    (copy,) = json.loads(capsys.readouterr().out)
    assert {"zone": "Asia/Almaty", "shows": 21600, "right": 18000, "repaired_in": "2024a"} in copy["wrong"]


def test_scan_of_an_archive(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    content = java("2022a")
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as files:
        item = tarfile.TarInfo("opt/java/lib/tzdb.dat")
        item.size = len(content)
        files.addfile(item, io.BytesIO(content))
    Path("image.tar").write_bytes(archive.getvalue())
    assert main(["scan", "image.tar", "--at", "2026-12-26"]) == 1
    assert "/opt/java/lib/tzdb.dat (Java, release 2022a)" in capsys.readouterr().out
    archive.seek(0)
    monkeypatch.setattr("sys.stdin", SimpleNamespace(buffer=archive))
    assert main(["scan", "-", "--at", "2026-12-26"]) == 1
