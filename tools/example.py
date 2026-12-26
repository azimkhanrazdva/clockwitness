"""Write examples/firewall.log and examples/shop.log: a shop in Almaty whose server has the time zone rules of 2023."""

from __future__ import annotations

import random
from datetime import UTC, datetime
from pathlib import Path

FOLDER = Path(__file__).parent.parent / "examples"
START = datetime(2026, 12, 24, 5, 0, tzinfo=UTC).timestamp()


def main() -> None:
    r = random.Random(3)  # noqa: S311
    firewall, shop = [], []
    moment = START
    for _ in range(60):
        moment += r.expovariate(1 / 900)
        address, port = f"203.0.113.{r.randrange(1, 255)}", r.randrange(20000, 65536)
        utc = datetime.fromtimestamp(moment, UTC)
        firewall.append(f"{utc:%Y-%m-%dT%H:%M:%SZ} accept proto=tcp src={address}:{port} dst=10.0.0.8:443")
        if r.random() < 0.85:
            local = datetime.fromtimestamp(moment + r.random() + 6 * 3600, UTC)
            page = r.choice(("/", "/cart", "/login", "/catalog?page=2"))
            shop.append(f"{local:%Y-%m-%d %H:%M:%S} INFO GET {page} from {address} port {port}")
    FOLDER.mkdir(exist_ok=True)
    for name, lines in (("firewall.log", firewall), ("shop.log", shop)):
        (FOLDER / name).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
