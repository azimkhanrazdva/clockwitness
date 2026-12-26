# clockwitness

[![CI](https://github.com/azimkhanrazdva/clockwitness/actions/workflows/ci.yml/badge.svg)](https://github.com/azimkhanrazdva/clockwitness/actions/workflows/ci.yml)

Finds out which log has a wrong clock, **and why**. If the clocks of a firewall and a server disagree, a SIEM puts the
events in the wrong order, and correlation rules miss them. [Кратко по-русски](#кратко-по-русски)

```console
$ clockwitness logs firewall.log shop.log --zone Asia/Almaty
shop.log: old time zone data
  - the rules for Asia/Almaty from before release 2024a: they are wrong since 1 Mar 2024, here they show UTC+06:00, right is UTC+05:00
  - it writes local time without the zone: UTC+06:00
  -> Update the time zone data of this machine or program to 2024a or later. clockwitness scan finds old copies.

  Distance from firewall.log:
    2026-12-24 05:04 to 2026-12-24 21:39 UTC   +6 h   from 51 events
```

(from [examples](examples))

Countries change their time. Kazakhstan did in 2024, British Columbia, Alberta, Manitoba, Morocco and Cuba in 2026. A
server, a container or a Java runtime that was not updated since then is an hour wrong there, and NTP does not help.

## Install

```bash
pip install git+https://github.com/azimkhanrazdva/clockwitness
```

Python 3.11 or later, no dependencies except the time zone data.

## Compare logs

```bash
clockwitness logs firewall.log app.log proxy.log                 # the first one is the clock you trust
clockwitness logs firewall.log app.log --zone Asia/Almaty        # where app.log comes from
clockwitness logs firewall.log app.log --format json
```

The logs need no common format and no request number. Lines about the same event share rare values: a port, an address, a
session, a file name. clockwitness compares the times of all lines that share a value. Wrong pairs give any distance,
right pairs always the same one.

| What it recognizes | Example of the reason it gives |
|---|---|
| local time without a zone | `this is the time in Asia/Almaty, Asia/Qostanay` |
| old time zone data | `the rules for Asia/Almaty from before release 2024a` |
| old data, and somebody moved the clock instead | `somebody corrected the hour on the wall by hand` |
| local time marked as UTC | `it writes UTC+00:00, but the hour is that of UTC+05:00` |
| a wrong clock | `the clock is 7 min 11 s behind` |
| a jump | `it jumps 40 s back between 2026-03-01 02:17 and 02:21 UTC` |
| a drift | `its clock gains 7.0 s a day` |
| nothing | `cannot tell`, if there are too few common events or two answers fit |

It reads dates as in ISO 8601, web servers, syslog (also without the year), Windows, and Unix time in seconds or
milliseconds. If a line has several times, `--time` says which one counts, for example `--time '"UtcTime":"([^"]+)"'`.

Exit codes: 0 all clocks agree, 1 at least one does not, 2 something could not be read, 3 cannot tell.

## Find old time zone data

```bash
clockwitness scan /                                      # a whole machine
docker export my-container | clockwitness scan -         # a container
clockwitness scan /opt --at 2024-07-01                   # was it wrong on that day?
```

It finds every copy: the system's own, those of Python packages (`tzdata`, `pytz`, `dateutil`), of Go (`zoneinfo.zip`) and
of Java (`tzdb.dat`). It reads what the copies say, not only their version, and names the zones that are wrong today.

This is what it found in 53 Docker images, old and new ones ([all results](results/images.md)). In 21 of them at least one
copy is wrong for Almaty. Some examples:

| Image | Time zone data | Almaty |
|---|---|---|
| `elasticsearch:8.6.0`, `logstash:8.6.0` (January 2023) | Java, 2022c | an hour wrong |
| `graylog/graylog:5.0` (October 2023) | Java, 2023c | an hour wrong |
| `nginx:1.23.3` (March 2023) | system, 2021a | an hour wrong |
| `wazuh/wazuh-manager:4.14.0` (November 2025) | system, 2025b | right |
| the same image | `pytz` inside of it, before 2020b | an hour wrong |
| `nginx:latest`, `opensearchproject/opensearch:latest` | 2026f | right |

An old copy does not mean that the program writes wrong times: that depends on whether it uses this copy, and on the time
zone the container runs in.

## How well does it work

Made-up logs with a known answer, 150 of each kind ([script](benchmarks/clocks.py)). The logs have 30 to 1,500 common
events over five hours to ten days. The cases are other ones than those used to tune the program.

| The clock of the second log | Distance right | Reason right | Usual error |
|---|---:|---:|---:|
| right | 150 of 150 | 150 of 150 | 0.21 s |
| set wrong | 150 of 150 | 150 of 150 | 0.21 s |
| drifts | 149 of 150 | 150 of 150 | 0.24 s |
| jumps | 150 of 150 | 150 of 150 | 0.21 s |
| local time | 150 of 150 | 150 of 150 | 0.22 s |
| old rules | 149 of 150 | 150 of 150 | 0.23 s |
| nothing in common | 150 of 150 | 150 of 150 |  |
| only a heartbeat | 150 of 150 | 150 of 150 |  |

"Distance right" means at most 2 seconds wrong at every moment. The usual error of 0.2 s is mostly not one: the program
writes its line a little later than the firewall.

CI also checks real programs. A [real nginx](tools/real_nginx.py) runs in Almaty twice, with old and with new time zone data,
and the verdict about its logs must be right. An old and a new Java are asked for the time in Almaty, and `scan` must say
the same about them.

The list of [replaced rules](src/clockwitness/old_rules.json) is not written by hand. A [script](tools/old_rules.py)
compares all releases of the tz database since 2016 that were published on PyPI, 50 of them, and found 92 replaced
rules in 81 zones. The [official list of changes](https://data.iana.org/time-zones/tzdb/NEWS) says the same about the
changes of 2026.

## Limits

- Two logs cannot say which of them is right. The first one counts as right.
- The logs must have seen some of the same events. Five are the minimum, and 30 are better.
- Local time in winter is the same in many places. Without `--zone` you get a list of them.
- Distances of more than 36 hours need `--largest`.
- `scan` does not know the time zone data of Windows itself, of ICU (Node.js, browsers) and of PHP.
- Files are read into memory. Two logs with 100,000 lines each take about 6 seconds.

[Chronica](https://github.com/UtkarshNarwade/chronica) and [ChronoTrace](https://github.com/Adaezeclaret/Chronotrace)
build a whole incident timeline and correct the clocks for it, if the logs share a request or correlation id.

## Related tools

- [logwitness](https://github.com/azimkhanrazdva/logwitness): checks the facts in an AI's incident report against the logs
- [logtheater](https://github.com/azimkhanrazdva/logtheater): Windows logs with one attack in them and the exact answer
- [fp-sieve](https://github.com/azimkhanrazdva/fp-sieve): exclusions for false alerts, tested on the history of alerts

## Кратко по-русски

Инструмент сравнивает журналы, которые видели одни и те же события, и говорит, у какого из них неверные часы **и почему**:
местное время без указания пояса, устаревшая база часовых поясов, часы перевели руками, скачок или постоянный уход. Общий
формат и номер запроса не нужны, достаточно редких общих значений: портов, адресов, имён файлов.

Для Казахстана это частый случай: с 1 марта 2024 года вся страна живёт по UTC+5, а серверы, контейнеры и Java без
обновления базы поясов до сих пор показывают в Алматы UTC+6. `clockwitness scan /` находит все устаревшие копии базы на
машине, `docker export … | clockwitness scan -` в контейнере.

## Development

```bash
pip install -e ".[dev]"
pytest && ruff check . && ruff format --check . && mypy
python benchmarks/clocks.py        # about 40 seconds
python tools/old_rules.py          # after a new release of the tz database
```

Apache-2.0
