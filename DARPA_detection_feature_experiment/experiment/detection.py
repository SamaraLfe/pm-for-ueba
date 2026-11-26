"""Detection metrics, paired controls and repeat runs."""

import math
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from .replay import check_reproduction, discover_model, evaluate, published_model, reference_module

REFERENCE_METRICS = reference_module("metrics")
REPEAT_COUNT = 8
REPLAY_COLUMNS = (
    "score", "predicted_attack", "exact_accept", "token_fitness",
    "unknown_activities", "missing_tokens", "remaining_tokens",
)


def curve(rows):
    """Accumulate true and false alarms, keeping equal scores in the same group."""
    counts = defaultdict(Counter)
    for row in rows:
        counts[row["score"]][row["actual_attack"]] += 1
    true_alarms, false_alarms = 0, 0
    points = [[0, 0, None]]
    for score, group in sorted(counts.items(), reverse=True):
        true_alarms += group[True]
        false_alarms += group[False]
        points.append([true_alarms, false_alarms, score])
    return points


def at_budget(points, budget):
    last = next((point for point in reversed(points) if point[1] <= budget))
    tp, fp, score = last
    threshold = points[1][2] if score is None else math.nextafter(score, -math.inf)
    return {"cutoff": threshold, "TP": tp, "FP": fp}


def phase_group(case):
    phases = {phase for event in case.events for phase in event.phases}
    if not phases:
        return "background"
    return "early" if phases & {"1", "2", "3", "4"} else "late"


def alarms_by_phase(rows, cases):
    groups = defaultdict(Counter)
    for case in cases:
        group = groups[phase_group(case)]
        group["n"] += 1
        group["alerts"] += rows[case.key]["predicted_attack"]
    return groups


def paired_decisions(reference, rows):
    counts = defaultdict(Counter)
    for key, baseline in reference.items():
        group = "marked" if baseline["actual_attack"] else "background"
        before = int(baseline["predicted_attack"])
        after = int(rows[key]["predicted_attack"])
        counts[group][f"{before}_{after}"] += 1
    return counts


def omit_time_blocks(buckets, reference, rows):
    checks = []
    for bucket, keys in sorted(buckets.items()):
        rest = [key for key in reference if key not in keys]
        baseline = [reference[key] for key in rest]
        alternative = [rows[key] for key in rest]
        _, baseline_ap = REFERENCE_METRICS.auc_metrics(baseline)
        _, alternative_ap = REFERENCE_METRICS.auc_metrics(alternative)
        budget = math.floor(0.02 * sum(not row["actual_attack"] for row in baseline))
        comparable = baseline_ap is not None and alternative_ap is not None
        checks.append({
            "bucket": bucket,
            "omitted": len(keys),
            "dropped_marked": sum(reference[key]["actual_attack"] for key in keys),
            "delta": alternative_ap - baseline_ap if comparable else None,
            "delta_at_2": (
                at_budget(curve(alternative), budget)["TP"] - at_budget(curve(baseline), budget)["TP"]
                if comparable else None
            ),
        })
    return checks


def model_statistics(model, results, threshold, cases, budgets):
    net = model[0]
    test_rows = [results[case.key] for case in cases["test"]]
    points = curve(test_rows)
    return {
        "cutoff": threshold,
        "places": len(net.places),
        "known": sorted({t.label for t in net.transitions if t.label is not None}),
        "visible": sum(t.label is not None for t in net.transitions),
        "silent": sum(t.label is None for t in net.transitions),
        "splits": {
            split: REFERENCE_METRICS.metrics([results[case.key] for case in population])
            for split, population in cases.items()
        },
        "budgets": {rate: at_budget(points, count) for rate, count in budgets.items()},
        "curve": points,
    }


def fit_and_evaluate(dataset):
    cases = dataset.cases
    nets, results, statistics = {}, {}, {}
    with TemporaryDirectory(prefix="darpa-feature-") as temporary:
        for name, sequences in dataset.sequences.items():
            path = Path(temporary) / f"{name}.pnml"
            if name == "base":
                model = published_model(path)
            else:
                training = (sequences[case.key] for case in cases["train"])
                model = discover_model(training, dataset.audit["noise"], path)
            outcomes, threshold = evaluate(cases, sequences, model, exact=name == "base")
            if name == "base":
                reproduction = check_reproduction(outcomes, threshold)
            nets[name] = model
            results[name] = outcomes
            statistics[name] = model_statistics(model, outcomes, threshold, cases, dataset.budgets)

    test_cases = cases["test"]
    test = {
        name: {case.key: outcomes[case.key] for case in test_cases}
        for name, outcomes in results.items()
    }
    buckets = defaultdict(set)
    for case in test_cases:
        buckets[case.bucket].add(case.key)
    reference = test["base"]
    for name, rows in test.items():
        statistics[name].update({
            "stages": alarms_by_phase(rows, test_cases),
            "pairs": paired_decisions(reference, rows),
            "omit": omit_time_blocks(buckets, reference, rows),
        })
    return nets, results, statistics, reproduction


def diagnostic_windows(dataset, results):
    windows = []
    for case in dataset.cases["test"]:
        key = case.key
        steps = dataset.steps[key]
        affected = {
            scope: sum(step.action in actions for step in steps)
            for scope, actions in dataset.scopes.items()
        }
        for name, sequences in dataset.sequences.items():
            scope = name.split("_", 1)[0]
            if scope in affected and not affected[scope]:
                assert sequences[key] == dataset.sequences["base"][key]
        windows.append({
            "id": key,
            "bucket": case.bucket,
            "stage": phase_group(case),
            "phases": results["base"][key]["phases"],
            "steps": len(steps),
            "affected": affected,
            "models": {
                name: [outcomes[key][column] for column in REPLAY_COLUMNS]
                for name, outcomes in results.items()
            },
        })
    return windows


def repeat_model(training, cases, sequences, noise, budgets):
    samples = []
    with TemporaryDirectory(prefix="darpa-repeat-") as temporary:
        path = Path(temporary) / "model.pnml"
        for index in range(REPEAT_COUNT):
            model = discover_model((sequences[key] for key in training), noise, path)
            outcomes, threshold = evaluate(cases, sequences, model, exact=False)
            test = [outcomes[case.key] for case in cases["test"]]
            metrics = REFERENCE_METRICS.metrics(test)
            points = curve(test)
            samples.append({
                "repeat": index + 1,
                "AP": metrics["average_precision"],
                "AUROC": metrics["auroc"],
                "TP": metrics["TP"],
                "FP": metrics["FP"],
                "cutoff": threshold,
                "budgets": {rate: at_budget(points, count) for rate, count in budgets.items()},
            })
    return samples


def repeat_discovery(dataset):
    training = [case.key for case in dataset.cases["train"]]
    evaluation = {split: dataset.cases[split] for split in ("calibration", "test")}
    with ProcessPoolExecutor(max_workers=3) as pool:
        runs = {
            name: pool.submit(
                repeat_model, training, evaluation, sequences, dataset.audit["noise"], dataset.budgets,
            )
            for name, sequences in dataset.sequences.items() if name != "base"
        }
        return {name: run.result() for name, run in runs.items()}
