"""Локализация расхождения и проверка влияния одной замены метки."""

import math
from collections import Counter
from statistics import median

from .data import step_values
from .detection import phase_group
from .replay import TOLERANCE, prefix_replayer, replay_traces


def describe_window(case, steps):
    first_mark = next(
        ([i + 1, event.eid] for i, event in enumerate(case.events) if event.phases),
        None,
    )
    marked_steps = []
    records = []
    for index, step in enumerate(steps, start=1):
        exchanges = case.events[step.start : step.stop]
        marked = sum(bool(event.phases) for event in exchanges)
        if marked:
            marked_steps.append(index)
        records.append(
            [
                step.action,
                step.start + 1,
                step.stop,
                exchanges[0].eid,
                list(step_values(case, step)),
                marked,
            ]
        )
    return {
        "id": case.key,
        "stage": phase_group(case),
        "steps": records,
        "marked_steps": marked_steps,
        "first_mark": first_mark,
        "records": len(case.events),
        "models": {},
    }


def alternative_labels(sequence, steps, actions, known):
    for index, step in enumerate(steps):
        if step.action not in actions:
            continue
        label = sequence[index]
        suffix = "at_or_below" if label.endswith(" [above]") else "above"
        replacement = f"{step.action} [{suffix}]"
        if replacement in known:
            yield index + 1, replacement, sequence[:index] + (replacement,) + sequence[index + 1 :]


def compact_view(steps, divergence, anchor):
    """В обоих представлениях сохраняем опорный шаг и не более восьми записей."""
    last = steps[anchor - 1][2]
    recent = list(range(max(1, last - 7), last + 1))
    guided = set(recent[-4:])
    if divergence is not None and divergence <= anchor:
        guided.add(steps[divergence - 1][1])
    for index in reversed(recent):
        if len(guided) == len(recent):
            break
        guided.add(index)
    return recent, sorted(guided)


def label_changes(options, replayed):
    return [
        {
            "step": index,
            "after": replayed[sequence]["score"],
            "label": label,
            "fitness": replayed[sequence]["token_fitness"],
            "unknown": replayed[sequence]["unknown_activities"],
        }
        for index, label, sequence in options
    ]


def explain_model(name, network, population, dataset, results, stats, rows):
    sequences = dataset.sequences[name]
    actions = set(dataset.scopes.get(name.split("_", 1)[0], ()))
    known = set(stats["known"])
    alternative_by_case = {
        case.key: list(
            alternative_labels(
                sequences[case.key],
                dataset.steps[case.key],
                actions,
                known,
            )
        )
        for case in population
    }
    variants = [sequences[case.key] for case in population if alternative_by_case[case.key]]
    variants.extend(seq for options in alternative_by_case.values() for _, _, seq in options)
    replayed = replay_traces(variants, network, exact=False) if variants else {}
    prefix = prefix_replayer(network)
    threshold = stats["cutoff"]
    threshold_at_2 = stats["budgets"][2]["cutoff"]

    for case in population:
        key = case.key
        sequence = sequences[key]
        detected = results[key]
        divergence = prefix(sequence)
        failure = divergence["step"]
        score = detected["score"]
        fitness = detected["token_fitness"]
        unknown = fitness * (detected["unknown_activities"] / len(sequence))
        assert math.isclose((1 - fitness) + unknown, score, abs_tol=TOLERANCE)

        options = alternative_by_case[key]
        verified = None
        if options:
            original = replayed[sequence]["score"]
            verified = math.isclose(original, score, rel_tol=0, abs_tol=TOLERANCE)
        changes = label_changes(options, replayed) if verified else []
        reductions = [change for change in changes if score - change["after"] > TOLERANCE]
        # При равных с учётом погрешности оценках выбираем более ранний шаг.
        best = min(
            reductions,
            key=lambda change: (round(change["after"], 12), change["step"]),
            default=None,
        )
        anchor = best["step"] if best else failure or len(sequence)
        recent, guided = compact_view(rows[key]["steps"], failure, anchor)
        alert = detected["predicted_attack"]
        alert_at_2 = score > threshold_at_2
        rows[key]["models"][name] = {
            "labels": sequence,
            "fail": failure,
            "fail_reason": divergence["reason"],
            "status": divergence["status"],
            "fitness_term": 1 - fitness,
            "unknown_term": unknown,
            "score": score,
            "flag": alert,
            "flag2": alert_at_2,
            "available": len(options),
            "eligible_steps": [index for index, _, _ in options],
            "verified": verified,
            "best": best,
            "changes": changes,
            "before_fail": divergence["before"],
            "anchor": anchor,
            "recent": recent,
            "guided": guided,
            "cross": bool(best and alert and best["after"] <= threshold + TOLERANCE),
            "cross2": bool(best and alert_at_2 and best["after"] <= threshold_at_2),
        }


def location_metrics(rows, name, method="fail"):
    hits = Counter()
    offsets = []
    for row in rows:
        model = row["models"][name]
        if method == "last":
            step = len(row["steps"])
        elif method == "first_eligible":
            step = min(model["eligible_steps"], default=None)
        elif method == "best":
            step = model["best"]["step"] if model["best"] else None
        else:
            step = model["fail"]
        if step is not None:
            first = row["marked_steps"][0]
            hits["any"] += step in row["marked_steps"]
            hits["first"] += step == first
            offsets.append(step - first)
    return {
        "n": len(rows),
        "localized": len(offsets),
        "hit_any": hits["any"],
        "hit_first": hits["first"],
        "median_offset": median(offsets) if offsets else None,
    }


def score_change_metrics(rows, name):
    operations = {}
    for flag, crossing in (("flag", "cross"), ("flag2", "cross2")):
        groups = {}
        for group, is_marked in (("marked", True), ("background", False)):
            alerts = [
                row["models"][name]
                for row in rows
                if bool(row["marked_steps"]) == is_marked and row["models"][name][flag]
            ]
            groups[group] = {
                "alerts": len(alerts),
                "eligible": sum(model["available"] > 0 for model in alerts),
                "checked": sum(model["verified"] is True for model in alerts),
                "incompatible_replay": sum(model["verified"] is False for model in alerts),
                "drops": sum(model["best"] is not None for model in alerts),
                "cross": sum(model[crossing] for model in alerts),
            }
        operations[flag] = groups
    return operations


def summarize(rows, names):
    marked = [row for row in rows if row["marked_steps"]]
    summaries = {}
    for name in names:
        shared = [
            row for row in marked if row["models"][name]["flag2"] and row["models"]["base"]["flag2"]
        ]
        verified = [row for row in marked if row["models"][name]["verified"] is True]
        summaries[name] = {
            "all": location_metrics(marked, name),
            "shared_base": location_metrics(shared, "base"),
            "shared": location_metrics(shared, name),
            "last": location_metrics(marked, name, "last"),
            "best": location_metrics(verified, name, "best"),
            "first_eligible": location_metrics(verified, name, "first_eligible"),
            "status": Counter(row["models"][name]["status"] for row in rows),
            "operational": score_change_metrics(rows, name),
        }
    return summaries


def explain(dataset, networks, results, stats):
    """Проверяем все размеченные окна и объединение фоновых тревог моделей."""
    population = [
        case
        for case in dataset.cases["test"]
        if case.attack
        or any(
            results[name][case.key]["predicted_attack"]
            or results[name][case.key]["score"] > stats[name]["budgets"][2]["cutoff"]
            for name in networks
        )
    ]
    rows = {case.key: describe_window(case, dataset.steps[case.key]) for case in population}
    for name, network in networks.items():
        explain_model(name, network, population, dataset, results[name], stats[name], rows)
    entries = list(rows.values())
    return {"rows": entries, "summary": summarize(entries, networks)}
