# Time zone data in Docker images, 26 December 2026

53 images of programs that are common on servers, old and new versions on purpose. 2 have no copy of the time zone
database. In 21 at least one copy is wrong for Almaty, where the time changed on 1 March 2024.

Made with [tools/images.py](../tools/images.py) on GitHub's machines ([workflow](../.github/workflows/images.yml)). Tags
move, so a later run gives other results.

An old copy does not mean that the program writes wrong times. That depends on whether it uses this copy, and on whether
the container runs in such a time zone at all. Most containers run in UTC.

| Image | Built | Copy | Release | Almaty today | Zones wrong today |
|---|---|---|---|---|---:|
| `amazoncorretto:8` | 2026-12-17 | `/usr/lib/jvm/java-1.8.0-amazon-corretto.x86_64/jre/lib/tzdb.dat` | 2026f | right | 0 |
| `amazoncorretto:8` | 2026-12-17 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `centos:7` | 2021-09-15 | `/usr/share/zoneinfo` | 2020d | **wrong** | 28 |
| `confluentinc/cp-kafka:7.3.0` | 2022-10-13 | `/usr/local/lib/python3.9/site-packages/dateutil/zoneinfo/dateutil-zoneinfo.tar.gz` | before 2021b | **wrong** | 26 |
| `confluentinc/cp-kafka:7.3.0` | 2022-10-13 | `/usr/lib/jvm/zulu11-ca/lib/tzdb.dat` | 2022a | **wrong** | 25 |
| `confluentinc/cp-kafka:7.3.0` | 2022-10-13 | `/usr/share/zoneinfo` | 2022d | **wrong** | 25 |
| `confluentinc/cp-kafka:latest` | 2026-11-21 | `/usr/lib/jvm/java-25-temurin-jre/lib/tzdb.dat` | 2026f | right | 0 |
| `confluentinc/cp-kafka:latest` | 2026-11-21 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `debian:10` | 2024-06-13 | `/usr/share/zoneinfo` | before 2025a | right | 13 |
| `debian:11` | 2026-08-24 | `/usr/share/zoneinfo` | 2026b | right | 11 |
| `debian:12` | 2026-12-18 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `eclipse-temurin:17` | 2026-12-02 | `/opt/java/openjdk/lib/tzdb.dat` | 2026f | right | 0 |
| `eclipse-temurin:17` | 2026-12-02 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `eclipse-temurin:21` | 2026-12-02 | `/opt/java/openjdk/lib/tzdb.dat` | 2026f | right | 0 |
| `eclipse-temurin:21` | 2026-12-02 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `eclipse-temurin:8` | 2026-12-02 | `/opt/java/openjdk/jre/lib/tzdb.dat` | 2026f | right | 0 |
| `eclipse-temurin:8` | 2026-12-02 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `elasticsearch:7.17.0` | 2022-01-28 | `/usr/share/elasticsearch/jdk/lib/tzdb.dat` | 2021a | **wrong** | 26 |
| `elasticsearch:8.6.0` | 2023-01-04 | `/usr/share/elasticsearch/jdk/lib/tzdb.dat` | 2022c | **wrong** | 25 |
| `elasticsearch:9.2.0` | 2025-10-23 | `/usr/share/elasticsearch/jdk/lib/tzdb.dat` | 2025b | right | 13 |
| `golang:1.16` | 2022-03-04 | `/usr/local/go/lib/time/zoneinfo.zip` | before 2021b | **wrong** | 26 |
| `golang:1.16` | 2022-03-04 | `/usr/share/zoneinfo` | 2021a | **wrong** | 25 |
| `golang:1.21` | 2024-08-06 | `/usr/local/go/lib/time/zoneinfo.zip` | before 2023d | **wrong** | 18 |
| `golang:1.21` | 2024-08-06 | `/usr/share/zoneinfo` | 2024a | right | 13 |
| `grafana/grafana:9.5.0` | 2023-04-12 | `/usr/share/zoneinfo` | before 2023d | **wrong** | 18 |
| `grafana/grafana:latest` | 2026-12-21 | `/usr/share/zoneinfo` |  | right | 0 |
| `graylog/graylog:5.0` | 2023-10-12 | `/opt/java/openjdk/lib/tzdb.dat` | 2023c | **wrong** | 18 |
| `graylog/graylog:5.0` | 2023-10-12 | `/usr/share/zoneinfo` | 2023c | **wrong** | 18 |
| `graylog/graylog:7.0` | 2026-11-18 | `/opt/java/openjdk/lib/tzdb.dat` | 2026e | right | 2 |
| `graylog/graylog:7.0` | 2026-11-18 | `/usr/share/zoneinfo` | 2026e | right | 1 |
| `httpd:2.4` | 2026-12-19 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `jenkins/jenkins:2.387.1` | 2023-03-08 | `/opt/java/openjdk/lib/tzdb.dat` | 2022g | **wrong** | 18 |
| `jenkins/jenkins:2.387.1` | 2023-03-08 | `/usr/share/zoneinfo` | 2021a | **wrong** | 20 |
| `jenkins/jenkins:lts` | 2026-11-25 | `/opt/java/openjdk/lib/tzdb.dat` | 2026f | right | 0 |
| `jenkins/jenkins:lts` | 2026-11-25 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `logstash:7.17.0` | 2022-01-28 | `/usr/share/logstash/jdk/lib/tzdb.dat` | 2021a | **wrong** | 26 |
| `logstash:8.6.0` | 2023-01-04 | `/usr/share/logstash/jdk/lib/tzdb.dat` | 2022c | **wrong** | 25 |
| `logstash:9.2.0` | 2025-11-05 | `/usr/share/logstash/jdk/lib/tzdb.dat` | 2025b | right | 13 |
| `mariadb:10.6` | 2026-11-20 | `/usr/share/zoneinfo` | 2026e | right | 2 |
| `maven:3.8.6` | 2022-12-09 | `/opt/java/openjdk/lib/tzdb.dat` | 2022c | **wrong** | 25 |
| `maven:3.8.6` | 2022-12-09 | `/usr/share/zoneinfo` | 2022f | **wrong** | 20 |
| `maven:latest` | 2026-12-17 | `/opt/java/openjdk/lib/tzdb.dat` | 2026e | right | 2 |
| `maven:latest` | 2026-12-17 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `mongo:4.4` | 2025-12-29 | `/usr/share/zoneinfo` | 2025b | right | 13 |
| `mysql:5.7` | 2023-12-12 | `/usr/share/zoneinfo` | 2023c | **wrong** | 18 |
| `mysql:5.7` | 2023-12-12 | `/usr/lib/mysqlsh/lib/python3.9/site-packages/pytz/zoneinfo` | before 2023d | **wrong** | 18 |
| `mysql:5.7` | 2023-12-12 | `/usr/lib/mysqlsh/lib/python3.9/site-packages/dateutil/zoneinfo/dateutil-zoneinfo.tar.gz` | before 2021b | **wrong** | 26 |
| `mysql:8.0` | 2026-05-04 | `/usr/share/zoneinfo` | 2026a | right | 13 |
| `mysql:8.0` | 2026-05-04 | `/usr/lib/mysqlsh/lib/python3.13/site-packages/pytz/zoneinfo` | before 2026b | right | 13 |
| `mysql:8.0` | 2026-05-04 | `/usr/lib/mysqlsh/lib/python3.13/site-packages/dateutil/zoneinfo/dateutil-zoneinfo.tar.gz` | before 2025a | right | 13 |
| `nginx:1.18` | 2021-04-10 | `/usr/share/zoneinfo` | before 2021b | **wrong** | 26 |
| `nginx:1.23.3` | 2023-03-23 | `/usr/share/zoneinfo` | 2021a | **wrong** | 20 |
| `nginx:latest` | 2026-12-19 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `node:16` | 2023-09-07 | `/usr/share/zoneinfo` | before 2023d | **wrong** | 18 |
| `node:24` | 2026-12-19 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `opensearchproject/opensearch:2.5.0` | 2023-02-21 | `/usr/share/opensearch/jdk/lib/tzdb.dat` | 2022c | **wrong** | 25 |
| `opensearchproject/opensearch:2.5.0` | 2023-02-21 | `/usr/share/zoneinfo` | 2022f | **wrong** | 20 |
| `opensearchproject/opensearch:latest` | 2026-12-15 | `/usr/share/opensearch/jdk/lib/tzdb.dat` | 2026f | right | 0 |
| `opensearchproject/opensearch:latest` | 2026-12-15 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `php:7.4-apache` | 2022-11-15 | `/usr/share/zoneinfo` | 2021a | **wrong** | 20 |
| `postgres:12` | 2024-11-21 | `/usr/share/zoneinfo` | 2024b | right | 13 |
| `postgres:13` | 2025-11-13 | `/usr/share/zoneinfo` | 2025b | right | 9 |
| `postgres:14` | 2026-11-12 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `postgres:18` | 2026-12-19 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `python:3.13` | 2026-12-19 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `python:3.8` | 2024-09-09 | `/usr/share/zoneinfo` | 2024a | right | 13 |
| `rabbitmq:3.8` | 2022-06-08 | no copy | | | |
| `redis:6` | 2026-12-19 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `rockylinux:8` | 2026-11-17 | `/usr/share/zoneinfo` | 2024a | right | 13 |
| `ruby:2.7` | 2023-05-04 | `/usr/share/zoneinfo` | 2021a | **wrong** | 18 |
| `tomcat:9` | 2026-12-08 | `/opt/java/openjdk/lib/tzdb.dat` | 2026f | right | 0 |
| `tomcat:9` | 2026-12-08 | `/usr/share/zoneinfo` | 2026f | right | 0 |
| `ubuntu:20.04` | 2025-04-08 | no copy | | | |
| `wazuh/wazuh-manager:4.14.0` | 2025-11-03 | `/var/ossec/framework/python/lib/python3.10/site-packages/dateutil/zoneinfo/dateutil-zoneinfo.tar.gz` | before 2020a | **wrong** | 29 |
| `wazuh/wazuh-manager:4.14.0` | 2025-11-03 | `/var/ossec/framework/python/lib/python3.10/site-packages/pytz/zoneinfo` | before 2020b | **wrong** | 27 |
| `wazuh/wazuh-manager:4.14.0` | 2025-11-03 | `/usr/share/zoneinfo` | 2025b | right | 13 |
| `wazuh/wazuh-manager:4.4.0` | 2023-04-05 | `/var/ossec/framework/python/lib/python3.9/site-packages/dateutil/zoneinfo/dateutil-zoneinfo.tar.gz` | before 2020a | **wrong** | 29 |
| `wazuh/wazuh-manager:4.4.0` | 2023-04-05 | `/var/ossec/framework/python/lib/python3.9/site-packages/pytz/zoneinfo` | before 2020b | **wrong** | 27 |
