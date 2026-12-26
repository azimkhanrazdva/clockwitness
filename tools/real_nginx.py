"""Try clockwitness on a real program: an nginx in a container with TZ=Asia/Almaty, whose tz database may be old.

    python tools/real_nginx.py nginx:1.23.3 old-rules
    python tools/real_nginx.py nginx:latest local

The second word is the verdict expected for the error log, where nginx writes local time without the zone.
"""

from __future__ import annotations

import json
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path


def docker(*arguments: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["docker", *arguments], check=True, capture_output=True)  # noqa: S603, S607


def ours(*arguments: str) -> str:
    done = subprocess.run([sys.executable, "-m", "clockwitness", *arguments], capture_output=True)  # noqa: S603
    if done.returncode not in (0, 1):
        raise SystemExit(done.stderr.decode() + done.stdout.decode())
    return done.stdout.decode()


def main() -> int:
    image, expected = sys.argv[1:]
    name = docker("run", "-d", "-e", "TZ=Asia/Almaty", "-p", "127.0.0.1::80", image).stdout.decode().strip()
    try:
        address = docker("port", name, "80").stdout.decode().split()[0]
        time.sleep(3)
        client = []
        for _ in range(40):
            path = f"/missing-{secrets.token_hex(4)}"
            client.append(f"{datetime.now(UTC).isoformat()} client asks for {path}")
            try:
                urllib.request.urlopen(f"http://{address}{path}", timeout=10)  # noqa: S310
            except urllib.error.HTTPError as error:
                error.close()
            time.sleep(0.3)
        logs = docker("logs", name)
        archive = docker("export", name).stdout
    finally:
        docker("rm", "-f", name)
    with tempfile.TemporaryDirectory() as place:
        folder = Path(place)
        (folder / "client.log").write_text("\n".join(client), encoding="utf-8")
        (folder / "image.tar").write_bytes(archive)
        # The start of nginx is in the error log as well.
        for file, data in (("access.log", logs.stdout), ("error.log", logs.stderr)):
            (folder / file).write_bytes(b"\n".join(line for line in data.splitlines() if b"missing-" in line))
        files = [str(folder / file) for file in ("client.log", "access.log", "error.log")]
        print(f"# {image}\n{(folder / 'access.log').read_text().splitlines()[0]}")
        print((folder / "error.log").read_text().splitlines()[0] + "\n")
        print(ours("logs", *files, "--zone", "Asia/Almaty"))
        print(ours("scan", str(folder / "image.tar")))
        found = json.loads(ours("logs", *files, "--zone", "Asia/Almaty", "--format", "json"))
    verdict = found[1]["verdict"]
    print(f"error.log: {verdict}, expected {expected}")
    return int(verdict != expected)


if __name__ == "__main__":
    sys.exit(main())
