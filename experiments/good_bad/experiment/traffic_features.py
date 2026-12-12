"""Признаки истории соединений по методике Lee и Stolfo и KDD Cup 1999."""

from collections import Counter, defaultdict, deque
from itertools import groupby
from operator import itemgetter

TRAFFIC_FEATURES = (
    "host_count_2s",
    "service_count_2s",
    "host_other_service_2s",
    "service_other_host_2s",
    "host_same_service_100",
    "host_same_src_port_100",
    "host_unique_sources_100",
)


def connection_history(records):
    """Все записи одной секунды получают признаки до обновления истории."""
    recent = deque()
    hosts, services, pairs = Counter(), Counter(), Counter()
    last = defaultdict(deque)
    last_services, last_ports, last_sources = (defaultdict(Counter) for _ in range(3))
    values = {}

    def remove(counter, key):
        counter[key] -= 1
        if not counter[key]:
            del counter[key]

    def fraction(numerator, denominator):
        return numerator / denominator if denominator else -1

    for now, entries in groupby(sorted(records), key=itemgetter(0)):
        current = list(entries)
        while recent and recent[0][0] < now - 2:
            _, dest, service = recent.popleft()
            remove(hosts, dest)
            remove(services, service)
            remove(pairs, (dest, service))
        for _, row, src, dest, service, port in current:
            host_n, service_n, pair_n = hosts[dest], services[service], pairs[dest, service]
            queue = last[dest]
            known_port = port.isdecimal()
            values[row] = (
                host_n,
                service_n,
                fraction(host_n - pair_n, host_n),
                fraction(service_n - pair_n, service_n),
                fraction(last_services[dest][service], len(queue)),
                (
                    fraction(last_ports[dest][port], len(queue) - last_ports[dest][None])
                    if known_port
                    else -1
                ),
                len(last_sources[dest]),
            )
        for _, _, src, dest, service, port in current:
            recent.append((now, dest, service))
            hosts[dest] += 1
            services[service] += 1
            pairs[dest, service] += 1
            queue = last[dest]
            if len(queue) == 100:
                old_src, old_service, old_port = queue.popleft()
                remove(last_sources[dest], old_src)
                remove(last_services[dest], old_service)
                remove(last_ports[dest], old_port)
            port = port if port.isdecimal() else None
            queue.append((src, service, port))
            last_sources[dest][src] += 1
            last_services[dest][service] += 1
            last_ports[dest][port] += 1
    if len(values) != len(records):
        raise ValueError("Connection identifiers are not unique in the daily list")
    return values


def history_bands(step):
    """Для каждого признака берём максимум по записям шага."""

    def categorize(number, index):
        if number < 0:
            return "no_history"
        if index in (0, 1, 6):
            return (
                "zero"
                if number == 0
                else "1_to_4" if number < 5 else "5_to_19" if number < 20 else "20_or_more"
            )
        return (
            "zero"
            if number == 0
            else "up_to_half" if number <= 0.5 else "over_half" if number < 1 else "all"
        )

    maxima = map(max, zip(*(event[11] for event in step), strict=True))
    return tuple(categorize(value, index) for index, value in enumerate(maxima))
