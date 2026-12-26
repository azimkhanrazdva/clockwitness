from __future__ import annotations

import random
from collections.abc import Callable
from datetime import UTC, datetime

DAY = 86400
ALMATY_CHANGE = 1_709_229_600
"""2024-03-01 00:00 in Almaty, when it went from UTC+06:00 to UTC+05:00."""
START = 1_709_100_000


def written(moment: float, mark: str = "") -> str:
    return datetime.fromtimestamp(moment, UTC).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + mark


def pair(
    clock: Callable[[float], float],
    *,
    mark: str = "",
    days: float = 4,
    count: int = 200,
    start: float = START,
    seed: int = 7,
) -> tuple[list[str], list[str]]:
    """What a firewall and a program behind it write about the same connections."""
    r = random.Random(seed)
    left, right = [], []
    for moment in sorted(start + r.random() * days * DAY for _ in range(count)):
        address, port = f"10.0.0.{r.randrange(100)}", r.randrange(1024, 65536)
        left.append(f"{written(moment, 'Z')} allow {address}:{port} -> 192.168.1.10:443")
        right.append(f"{written(moment + 0.2 + clock(moment), mark)} INFO src={address} sport={port} GET /")
    return left, right
