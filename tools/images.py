"""Look for old copies of the tz database in Docker images, and write a table in Markdown.

    python tools/images.py debian:10 postgres:13 openjdk:17

Each image is pulled, exported, checked and removed again. Nothing in it is run.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
from pathlib import Path

from clockwitness.zones import Copy, scan, unpack


def docker(*arguments: str) -> str:
    done = subprocess.run(["docker", *arguments], check=True, capture_output=True, text=True)  # noqa: S603, S607
    return done.stdout.strip()


def copies(image: str) -> tuple[str, list[Copy]]:
    docker("pull", "-q", image)
    created = docker("image", "inspect", "-f", "{{.Created}}", image)[:10]
    name = docker("create", image, "true")
    try:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder).resolve()
            with subprocess.Popen(["docker", "export", name], stdout=subprocess.PIPE) as export:  # noqa: S603, S607
                assert export.stdout is not None
                unpack(export.stdout, target)
            found = list(scan(target, time.time()))
            for copy in found:
                copy.path = "/" + Path(copy.path).relative_to(target).as_posix()
            return created, found
    finally:
        docker("rm", name)
        docker("rmi", image)


def main() -> None:
    for image in sys.argv[1:]:
        try:
            created, found = copies(image)
        except subprocess.CalledProcessError as error:
            print(f"| `{image}` | | not available: {error.stderr.strip().splitlines()[-1][:80]} | | | |", flush=True)
            continue
        if not found:
            print(f"| `{image}` | {created} | no copy | | | |", flush=True)
        for copy in found:
            wrong = {zone.zone for zone in copy.wrong}
            almaty = "**wrong**" if "Asia/Almaty" in wrong else "right"
            release = copy.release or (f"before {copy.older_than}" if copy.older_than else "")
            print(f"| `{image}` | {created} | `{copy.path}` | {release} | {almaty} | {len(wrong)} |", flush=True)


if __name__ == "__main__":
    main()
