"""Преобразование списков соединений DARPA 1998 в трассы узлов."""

import tarfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache

from .traffic_features import TRAFFIC_FEATURES, connection_history, history_bands

FEATURES = ("service_group", "duration_band", "repeat_band")
EXTRA_FEATURES = (
    "local_port_band",
    "peer_port_band",
    "peer_fanout",
    "service_diversity",
    "start_span",
    "median_gap",
    "local_port_diversity",
)
STUDY_FEATURES = (
    "repeat_scale",
    "peer_port_diversity",
    "port_pair_diversity",
    "peer_service_diversity",
    "dominant_peer",
    "dominant_service",
    "dominant_peer_port",
    "median_duration",
    "duration_spread",
    "active_seconds",
    "same_second_share",
    "largest_gap",
    "peer_port_reuse",
    "local_port_presence",
)
ALL_FEATURES = FEATURES + EXTRA_FEATURES + STUDY_FEATURES
LITERATURE_FEATURES = ALL_FEATURES + TRAFFIC_FEATURES


@lru_cache(maxsize=32)
def day_number(day):
    return datetime.strptime(day, "%m/%d/%Y").date().toordinal()


@lru_cache(maxsize=86400)
def seconds(clock):
    hours, minutes, seconds_part = map(int, clock.split(":"))
    return hours * 3600 + minutes * 60 + seconds_part


@lru_cache(maxsize=8192)
def category(service):
    if service.endswith("/i"):
        return "ICMP", "ICMP"
    name = service.split("/")[0]
    groups = {
        "http": "web",
        "www": "web",
        "https": "web",
        "domain": "dns",
        "smtp": "mail",
        "pop3": "mail",
        "imap": "mail",
        "ftp": "file",
        "ftp-data": "file",
        "telnet": "remote",
        "login": "remote",
        "ssh": "remote",
        "snmp": "management",
        "snmp-trap": "management",
        "ntp": "time",
    }
    return ("UDP" if service.endswith("/u") else "TCP"), groups.get(name, "other")


@dataclass(frozen=True)
class Step:
    label: str
    values: tuple[str, ...]
    incidents: frozenset[str]


def build_steps(ordered, *, group_service=False):
    group = []
    for event in ordered:
        if group and (group[-1][2] != event[2] or (group_service and group[-1][3] != event[3])):
            yield summarize(group)
            group = []
        group.append(event)
    if group:
        yield summarize(group)


def summarize(group):
    label = group[0][2]
    services = {event[3] for event in group}
    duration = max(event[4] for event in group)
    duration_band = "1s_or_less" if duration <= 1 else "2_to_10s" if duration <= 10 else "over_10s"
    repeat = "one" if len(group) == 1 else "2_to_5" if len(group) <= 5 else "over_5"
    values = (next(iter(services)) if len(services) == 1 else "mixed", duration_band, repeat)
    if len(group[0]) > 6:
        values += extra_values(group)
    if len(group[0]) > 10:
        values += study_values(group)
    if len(group[0]) > 11:
        values += history_bands(group)
    return Step(label, values, frozenset(event[5] for event in group if event[5]))


@lru_cache(maxsize=131072)
def port_band(value):
    if not value.isdecimal():
        return "missing"
    number = int(value)
    return "system" if number < 1024 else "user" if number < 49152 else "dynamic"


def extra_values(group):
    def uniform_port(index):
        bands = {port_band(row[index]) for row in group}
        return next(iter(bands)) if len(bands) == 1 else "mixed"

    def count_band(count):
        return "one" if count == 1 else "2_to_5" if count <= 5 else "over_5"

    peers = {row[8] for row in group}
    services = {row[9] for row in group}
    local_ports = {row[6] for row in group if row[6].isdecimal()}
    span = group[-1][0] - group[0][0]
    span_band = "same_second" if span == 0 else "1_to_10s" if span <= 10 else "over_10s"
    if len(group) == 1:
        gap = "single"
    else:
        gaps = sorted(b[0] - a[0] for a, b in zip(group, group[1:]))
        middle = gaps[len(gaps) // 2]
        gap = "same_second" if middle == 0 else "1_to_5s" if middle <= 5 else "over_5s"
    return (
        uniform_port(6),
        uniform_port(7),
        count_band(len(peers)),
        count_band(len(services)),
        span_band,
        gap,
        count_band(len(local_ports)) if local_ports else "missing",
    )


def study_values(group):
    """Используем только поля соединений данного шага."""
    starts = [row[0] for row in group]
    duration = sorted(row[4] for row in group)
    local = [row[6] for row in group if row[6].isdecimal()]
    remote = [row[7] for row in group if row[7].isdecimal()]
    peers = [row[8] for row in group]
    services = [row[9] for row in group]
    n = len(group)

    def diversity(values):
        size = len(set(values))
        return (
            "missing" if not size else "one" if size == 1 else "2_to_5" if size <= 5 else "over_5"
        )

    def dominance(values):
        if not values:
            return "missing"
        frequency = max(Counter(values).values())
        return (
            "uniform"
            if frequency == len(values)
            else "majority" if frequency * 2 > len(values) else "dispersed"
        )

    def time_band(value):
        return (
            "zero"
            if value == 0
            else "1s" if value == 1 else "2_to_10s" if value <= 10 else "over_10s"
        )

    gaps = [b - a for a, b in zip(starts, starts[1:])]
    simultaneous = sum(gap == 0 for gap in gaps)
    concurrency = (
        "single"
        if not gaps
        else (
            "none"
            if not simultaneous
            else "majority" if simultaneous * 2 >= len(gaps) else "minority"
        )
    )
    return (
        "1_to_5" if n <= 5 else "6_to_20" if n <= 20 else "21_to_100" if n <= 100 else "over_100",
        diversity(remote),
        diversity((row[6], row[7]) for row in group if row[6].isdecimal() and row[7].isdecimal()),
        diversity(zip(peers, services)),
        dominance(peers),
        dominance(services),
        dominance(remote),
        time_band(duration[len(duration) // 2]),
        time_band(duration[-1] - duration[0]),
        diversity(starts),
        concurrency,
        time_band(max(gaps)) if gaps else "single",
        (
            "missing"
            if not remote
            else (
                "single"
                if len(remote) == 1
                else "reused" if len(set(remote)) < len(remote) else "all_distinct"
            )
        ),
        "missing" if not local else "complete" if len(local) == n else "partial",
    )


def load_week(
    path,
    week,
    *,
    extended=False,
    study=False,
    literature=False,
    window_seconds=300,
    group_service=False,
):
    cases, profiles, families = {}, {}, {}
    with tarfile.open(path, "r:gz") as archive:
        members = [
            member
            for member in archive
            if member.isfile() and member.name.endswith("/tcpdump.lllist")
        ]
        assert len(members) == 5
        for member in members:
            day = member.name.split("/")[-2]
            source = f"{week}/{day}"
            windows, excluded, counts = defaultdict(list), set(), Counter()
            observed = []
            with archive.extractfile(member) as stream:
                for raw in stream:
                    (
                        row,
                        date,
                        clock,
                        duration,
                        service,
                        src_port,
                        dst_port,
                        src,
                        dst,
                        marked,
                        detail,
                    ) = raw.decode("ascii").split()
                    assert marked in ("0", "1")
                    counts["connections"] += 1
                    if date == "07/32/1998":
                        counts["corrected_july_32"] += 1
                        date = "08/01/1998"
                    timestamp = day_number(date) * 86400 + seconds(clock)
                    bucket = timestamp // window_seconds
                    if literature:
                        observed.append((timestamp, int(row), src, dst, service, src_port))
                    inside_src, inside_dst = src.startswith("172.016."), dst.startswith("172.016.")
                    host = src if inside_src and not inside_dst else dst
                    direction = (
                        "local"
                        if inside_src and inside_dst
                        else "out" if inside_src else "in" if inside_dst else "external"
                    )
                    case = (source, bucket, host)
                    incident = None
                    if marked == "1":
                        counts["marked_connections"] += 1
                        metadata = detail.split(",")
                        if len(metadata) < 5:
                            counts["ignore_or_untyped"] += 1
                            excluded.add(case)
                            continue
                        name, number, _, _, family, *_ = metadata
                        incident = f"{week}/{number}"
                        assert families.setdefault(incident, (name, family)) == (name, family)
                    protocol, service_group = category(service)
                    event = (
                        seconds(clock),
                        int(row),
                        f"{direction}_{protocol}",
                        service_group,
                        seconds(duration),
                        incident,
                    )
                    if extended or study or literature:
                        local, remote, peer = (
                            (src_port, dst_port, dst)
                            if inside_src and not inside_dst
                            else (dst_port, src_port, src)
                        )
                        event += (local, remote, peer, service)
                    if study or literature:
                        event += (True,)
                    windows[case].append(event)
            counts["excluded_cases"] = len(excluded)
            history = connection_history(observed) if literature else None
            for case, events in windows.items():
                if case not in excluded:
                    if history is not None:
                        events = [event + (history[event[1]],) for event in events]
                    cases[case] = tuple(build_steps(sorted(events), group_service=group_service))
            profiles[source] = dict(counts)
    return cases, profiles, families
