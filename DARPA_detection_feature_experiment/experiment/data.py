"""Read the published log and prepare the alternative trace labels."""

import csv
import hashlib
import io
import json
import math
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from statistics import median

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
REFERENCE_COMMIT = "f9d0c08b5ea8a467f17670856dc98f924739938d"
REFERENCE_DIR = "DARPA_detection_experiment"

FEATURES = ("packets", "duration_ms", "mean_frame_bytes")
SPLITS = ("train", "calibration", "test")
FALSE_ALARM_RATES = (1, 2, 5)
MIN_TRAINING_WINDOWS = 5


@dataclass(frozen=True)
class Exchange:
    eid: str
    start: int
    split: str
    phases: frozenset[str]
    values: tuple[float, ...]


@dataclass(frozen=True)
class Case:
    key: str
    bucket: str
    split: str
    attack: bool
    events: tuple[Exchange, ...]
    actions: tuple[str, ...]


@dataclass(frozen=True)
class Step:
    action: str
    start: int
    stop: int


@dataclass(frozen=True)
class Dataset:
    cases: dict
    audit: dict
    steps: dict
    scopes: dict
    support: dict
    budgets: dict
    sequences: dict


def published_file(name):
    """Read from the fixed commit, regardless of the checkout's working tree."""
    ref = f"{REFERENCE_COMMIT}:{REFERENCE_DIR}/{name}"
    return subprocess.check_output(["git", "-C", str(REPOSITORY_ROOT), "show", ref])


def csv_rows(blob):
    return csv.DictReader(io.StringIO(blob.decode("utf-8-sig")))


def load_exchanges(blob):
    exchanges = {}
    for row in csv_rows(blob):
        identifier = row["event_id"]
        packets = int(row["packets"])
        start = int(row["start_us"])
        phases = frozenset(filter(None, row["phases"].split(";")))
        assert identifier not in exchanges and packets > 0
        assert bool(phases) == (int(row["attack_packets"]) > 0)
        values = (
            packets,
            (int(row["end_us"]) - start) / 1000,
            int(row["bytes"]) / packets,
        )
        exchanges[identifier] = Exchange(identifier, start, row["split"], phases, values)
    return exchanges


def collapse(actions):
    starts = [i for i, action in enumerate(actions) if i == 0 or action != actions[i - 1]]
    return [
        Step(actions[start], start, stop)
        for start, stop in zip(starts, starts[1:] + [len(actions)])
    ]


def load_cases():
    event_path = "data/prepared/events.csv"
    cases_path = "data/prepared/host_300s/cases.json"
    member_path = "data/prepared/host_300s/membership.csv"
    tuning_path = "results/tuning/selection.json"
    blobs = {path: published_file(path) for path in (event_path, cases_path, member_path, tuning_path)}
    exchanges = load_exchanges(blobs[event_path])
    members = defaultdict(list)
    for row in csv_rows(blobs[member_path]):
        members[row["case_id"]].append((exchanges[row["event_id"]], row["activity"]))

    cases = {split: [] for split in SPLITS}
    exchange_ids = {split: set() for split in SPLITS}
    steps_by_case = {}
    boundary = 0
    for row in json.loads(blobs[cases_path]):
        key = row["case_id"]
        split = row["split"]
        events, actions = zip(*members.pop(key))
        assert [event.eid for event in events] == row["event_ids"]
        order = [(event.start, event.eid) for event in events]
        assert order == sorted(order)
        steps = collapse(actions)
        assert [step.action for step in steps] == row["actions"]
        if split == "boundary":
            boundary += 1
            continue

        assert all(event.split == split for event in events)
        exchange_ids[split].update(event.eid for event in events)
        attack = any(event.phases for event in events)
        assert attack == bool(row["attack_events"])
        assert not attack or split == "test"
        cases[split].append(Case(key, key.rsplit("|", 1)[1], split, attack, events, actions))
        steps_by_case[key] = steps

    assert not members
    assert sum(map(len, exchange_ids.values())) == len(set.union(*exchange_ids.values()))
    audit = {
        "published_commit": REFERENCE_COMMIT,
        "sha256": {path: hashlib.sha256(blob).hexdigest() for path, blob in blobs.items()},
        "all_exchanges": len(exchanges),
        "excluded_boundary_cases": boundary,
        "aggregation": "host_300s",
        "noise": json.loads(blobs[tuning_path])["selected"]["host_300s"]["noise_threshold"],
        "splits": {
            split: {
                "cases": len(population),
                "unique_events": len(exchange_ids[split]),
                "projections": sum(len(case.events) for case in population),
                "marked_cases": sum(case.attack for case in population),
            }
            for split, population in cases.items()
        },
    }
    return cases, steps_by_case, audit


def step_values(case, step):
    exchanges = case.events[step.start:step.stop]
    return tuple(max(values) for values in zip(*(event.values for event in exchanges)))


def feature_support(training, steps_by_case):
    observations = defaultdict(list)
    for case in training:
        for step in steps_by_case[case.key][:-1]:
            values = step_values(case, step)
            observations[step.action].append((case.key, values))

    support = {}
    for action, items in sorted(observations.items()):
        rules = {}
        for index, feature in enumerate(FEATURES):
            boundary = float(median(values[index] for _, values in items))
            windows = [set(), set()]
            for key, values in items:
                windows[values[index] > boundary].add(key)
            rules[feature] = {"boundary": boundary, "support": list(map(len, windows))}
        support[action] = rules
    return support


def label_sequence(case, steps, rules, index):
    labels = []
    for step in steps:
        boundary = rules.get(step.action)
        if boundary is None:
            labels.append(step.action)
            continue
        value = step_values(case, step)[index]
        variant = "above" if value > boundary else "at_or_below"
        labels.append(f"{step.action} [{variant}]")
    return tuple(labels)


def prepare():
    cases, steps, audit = load_cases()
    all_cases = [case for population in cases.values() for case in population]
    support = feature_support(cases["train"], steps)
    common = [
        action
        for action, rules in support.items()
        if all(min(rule["support"]) >= MIN_TRAINING_WINDOWS for rule in rules.values())
    ]
    scopes = {"common": common}
    configurations = {"base": (None, {})}
    for index, feature in enumerate(FEATURES):
        rules = {action: support[action][feature]["boundary"] for action in common}
        configurations[f"common_{feature}"] = (index, rules)
    sequences = {
        model: {
            case.key: label_sequence(case, steps[case.key], rules, index) for case in all_cases
        }
        for model, (index, rules) in configurations.items()
    }
    assert all(
        len(labels) == len(steps[key]) for log in sequences.values() for key, labels in log.items()
    )
    background = sum(not case.attack for case in cases["test"])
    budgets = {rate: math.floor(rate * background / 100) for rate in FALSE_ALARM_RATES}
    return Dataset(cases, audit, steps, scopes, support, budgets, sequences)
