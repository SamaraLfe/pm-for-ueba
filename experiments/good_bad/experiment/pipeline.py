"""Хронологическое разбиение журнала и подготовка признаков."""

import hashlib
import json
from statistics import median

from .data import load_week


def load_partitions(
    data_dir,
    *,
    extended=False,
    study=False,
    literature=False,
    window_seconds=300,
    group_service=False,
):
    partitions, raw_audit, labels, cases, hashes = {}, {}, {}, {}, {}
    for week in (1, 2):
        path = data_dir / f"truth-week{week}.tar.gz"
        hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        week_cases, audit, families = load_week(
            path,
            week,
            extended=extended,
            study=study,
            literature=literature,
            window_seconds=window_seconds,
            group_service=group_service,
        )
        cases.update(week_cases)
        raw_audit.update(audit)
        labels.update(families)
    for key in sorted(cases):
        source = key[0]
        part = (
            "test"
            if source.startswith("2/")
            else "validation" if source.split("/")[1] in ("thursday", "friday") else "train"
        )
        partitions.setdefault(part, []).append(key)
    train, valid, test = (partitions[part] for part in ("train", "validation", "test"))
    incidents = {
        k: frozenset().union(*(step.incidents for step in steps)) for k, steps in cases.items()
    }
    actual = {k: bool(v) for k, v in incidents.items()}
    audit = {
        part: dict(
            cases=len(keys),
            marked=sum(actual[k] for k in keys),
            incidents=len(set().union(*(incidents[k] for k in keys))),
            steps=sum(len(cases[k]) for k in keys),
            median_steps=median(len(cases[k]) for k in keys),
            max_steps=max(len(cases[k]) for k in keys),
        )
        for part, keys in partitions.items()
    }
    print(json.dumps(audit), flush=True)
    assert max(k[1] for k in train) < min(k[1] for k in valid)
    assert max(k[1] for k in valid) < min(k[1] for k in test)
    train_incidents = set().union(*(incidents[k] for k in train))
    valid_incidents = set().union(*(incidents[k] for k in valid))
    test_incidents = set().union(*(incidents[k] for k in test))
    assert not (
        train_incidents & valid_incidents
        or train_incidents & test_incidents
        or valid_incidents & test_incidents
    )
    return partitions, cases, incidents, actual, labels, audit, raw_audit, hashes
