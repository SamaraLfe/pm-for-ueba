"""Сравнение мер неоднозначности и критериев расщепления меток."""

import json
from collections import Counter, defaultdict
from dataclasses import asdict
from itertools import product
from math import sqrt

import numpy as np

from .data import LITERATURE_FEATURES
from .detection import good_cutoff
from .diagnostic import fit_bad_after_good, good_metrics, pair_metrics
from .pipeline import load_partitions
from .refinement import Rule, entropy
from .refinement import apply_rule
from .replay import discover, fitness

FPR = 0.05
ROUNDS = 4
MIN_BACKGROUND = 16
EVENT_LIMIT = 4
ATTRIBUTE_LIMIT = 4


def rank_events(log, cases, train, actual, episode_counts, ambiguity, split):
    observations = defaultdict(list)
    for key in train:
        for label, step in zip(log[key], cases[key], strict=True):
            if step.incidents:
                weight = sum(1 / episode_counts[e] for e in step.incidents)
                observations[label].append((key, step.values, weight, True))
            elif not actual[key]:
                observations[label].append((key, step.values, 1 / len(cases[key]), False))
    normal = sum(not actual[key] for key in train)
    marked = len(train) - normal
    ranked = []
    for label, rows in observations.items():
        positive = len({key for key, _, _, flag in rows if flag})
        negative = len({key for key, _, _, flag in rows if not flag})
        if not positive or not negative:
            continue
        uncertainty = entropy(positive, positive + negative)
        priority = {
            "entropy": uncertainty,
            "supported": uncertainty * sqrt(positive * negative),
            "overlap": min(positive / marked, negative / normal),
        }[ambiguity]
        weights = np.array([weight for _, _, weight, _ in rows])
        flags = np.array([flag for _, _, _, flag in rows])
        values = np.array([values for _, values, _, _ in rows])
        attack_weight = weights[flags].sum()
        background_weight = weights[~flags].sum()
        features = []
        for index, attribute in enumerate(LITERATURE_FEATURES):
            column = values[:, index]
            best = None
            for value in sorted(set(column)):
                equal = column == value
                left = int(np.count_nonzero(equal & ~flags))
                right = int(np.count_nonzero(~equal & ~flags))
                if min(left, right) < MIN_BACKGROUND:
                    continue
                p = float(weights[equal & flags].sum() / attack_weight)
                q = float(weights[equal & ~flags].sum() / background_weight)
                share = (p + q) / 2
                if split == "gini":
                    gain = (p - q) ** 2 / (8 * share * (1 - share))
                else:
                    gain = 1 - share * entropy(p, p + q) - (1 - share) * entropy(1 - p, 2 - p - q)
                if gain > 1e-12 and (best is None or gain > best[0]):
                    best = gain, Rule(label, attribute, str(value)), [left, right]
            if best:
                features.append(best)
        if features:
            ranked.append(
                (priority, label, positive, negative, sorted(features, key=lambda row: -row[0]))
            )
    return sorted(ranked, key=lambda row: (-row[0], row[1]))


def run(data_dir, output):
    partitions, cases, incidents, actual, labels, audit, _, hashes = load_partitions(
        data_dir, literature=True
    )
    train, valid, test = (partitions[part] for part in ("train", "validation", "test"))
    normal = [key for key in train if not actual[key]]
    episode_counts = Counter(e for key in train for step in cases[key] for e in step.incidents)
    original = {key: tuple(step.label for step in steps) for key, steps in cases.items()}
    results = []

    def fit_good(log):
        model = discover(log, normal, 0.2)
        scores = fitness(log, valid, model)
        cutoff = good_cutoff(scores, valid, actual, FPR)
        rejected = {key for key in valid if scores[key] < cutoff}
        row = dict(good_metrics(scores, rejected, valid, actual, incidents), cutoff=cutoff)
        return dict(model=model, row=row, rejected=rejected)

    def fit_pair(log, good):
        return fit_bad_after_good(log, train, valid, actual, incidents, labels, good)

    def order(pair):
        badge = pair["validation"]["pair"]
        row = pair["good"]["row"]
        return (
            row["episodes"],
            -row["FP"],
            badge["episodes"],
            -badge["FP"],
            row["TP"],
            -len(pair["patterns"]),
        )

    baseline = fit_pair(original, fit_good(original))
    models = [("baseline", "none", original, baseline, [])]
    good_cache, pair_cache = {}, {}
    for ambiguity, split in product(("entropy", "supported", "overlap"), ("gini", "entropy")):
        log, current = original, baseline
        history = []
        path = ()
        for round_number in range(1, ROUNDS + 1):
            ranking = rank_events(log, cases, train, actual, episode_counts, ambiguity, split)
            best_log, best_pair, accepted, checked = log, current, None, []
            for priority, _, positive, negative, features in ranking[:EVENT_LIMIT]:
                for gain, rule, support in features[:ATTRIBUTE_LIMIT]:
                    proposal = apply_rule(log, cases, rule)
                    trial_path = (*path, rule)
                    if trial_path not in good_cache:
                        good_cache[trial_path] = fit_good(proposal)
                    good = good_cache[trial_path]
                    row = good["row"]
                    record = dict(
                        rule=asdict(rule),
                        priority=priority,
                        gain=gain,
                        background=support,
                        marked_traces=positive,
                        background_traces=negative,
                        good=row,
                    )
                    checked.append(record)
                    if (
                        row["normal_fitness"] < 0.90
                        or (row["episodes"], -row["FP"]) < order(best_pair)[:2]
                    ):
                        continue
                    if trial_path not in pair_cache:
                        pair_cache[trial_path] = fit_pair(proposal, good)
                    pair = pair_cache[trial_path]
                    record["bad"] = pair["validation"]["pair"]
                    if order(pair) > order(best_pair):
                        best_log, best_pair, accepted = proposal, pair, record
            history.append(dict(round=round_number, candidates=checked, accepted=accepted))
            if accepted is None:
                break
            log, current = best_log, best_pair
            path = (*path, Rule(**accepted["rule"]))
        models.append((ambiguity, split, log, current, history))
        print(ambiguity, split, order(current), flush=True)

    winner = max(range(len(models)), key=lambda index: order(models[index][3]))
    for ambiguity, split, log, pair, history in models:
        good = pair["good"]
        scores = fitness(log, test, good["model"])
        rejected = {key for key in test if scores[key] < good["row"]["cutoff"]}
        test_good = good_metrics(scores, rejected, test, actual, incidents)
        all_patterns = pair_metrics(log, test, rejected, pair["patterns"], actual, incidents)
        multi = pair_metrics(log, test, rejected, pair["multi_control"], actual, incidents)
        results.append(
            dict(
                ambiguity=ambiguity,
                split=split,
                history=history,
                cutoff=good["row"]["cutoff"],
                validation=dict(good=good["row"], **pair["validation"]),
                test=dict(good=test_good, **all_patterns, multi=multi["pair"]),
                patterns=pair["patterns"],
                bad_options=pair["bad_choices"],
            )
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            dict(
                winner=winner,
                rows=results,
                partitions=audit,
                archives=hashes,
                event_limit=EVENT_LIMIT,
                attribute_limit=ATTRIBUTE_LIMIT,
            ),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
