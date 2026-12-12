"""Сравнение расщеплений меток при заданных лимитах ложных тревог."""

import json
from collections import Counter

import numpy as np

from .data import LITERATURE_FEATURES
from .detection import good_cutoff
from .diagnostic import good_metrics
from .feature_scores import training_steps, woe_iv
from .pipeline import load_partitions
from .refinement import Rule
from .refinement import apply_rule
from .replay import discover, fitness

BUDGETS = (0.0, 0.005, 0.01, 0.02, 0.03, 0.05, 0.075, 0.1)
NOISE = (0.05, 0.1, 0.2)


def learn_trees(
    cases,
    train,
    actual,
    episode_weight,
    depth,
    min_background,
    *,
    example_candidates=None,
    criterion="gini",
    allowed_features=None,
):
    if criterion not in ("gini", "iv"):
        raise ValueError(f"Unsupported split criterion: {criterion}")
    by_label = training_steps(cases, train, actual, episode_weight)

    def build(rows, remaining, indices, audit=None):
        positive = sum(weight for _, weight, marked in rows if marked)
        negative = sum(weight for _, weight, marked in rows if not marked)
        leaf = {"attack_weight": positive, "background_weight": negative}
        if not remaining or not positive or not negative:
            return leaf
        weights = np.array([weight for _, weight, _ in rows])
        marked = np.array([flag for _, _, flag in rows])
        values = np.array([values for values, _, _ in rows])
        best = None
        for index in indices:
            column = values[:, index]
            for value in sorted(set(column)):
                same = column == value
                backgrounds = np.count_nonzero(same & ~marked)
                if (
                    backgrounds < min_background
                    or np.count_nonzero(~same & ~marked) < min_background
                ):
                    continue
                a = weights[same & marked].sum()
                b = weights[same & ~marked].sum()
                p, q = a / positive, b / negative
                # Балансируем классы, чтобы преобладание фона не определяло выбор признака.
                amount = (p + q) / 2
                gain = (p - q) ** 2 / (8 * amount * (1 - amount))
                if audit is not None:
                    audit.append(
                        dict(
                            feature=LITERATURE_FEATURES[index],
                            value=str(value),
                            gain=float(gain),
                            attack_share=float(p),
                            background_share=float(q),
                            background_yes=int(backgrounds),
                            background_no=int(np.count_nonzero(~same & ~marked)),
                        )
                    )
                if gain < 0.003:
                    continue
                score = (
                    sum(part for _, part in woe_iv((p, 1 - p), (q, 1 - q)))
                    if criterion == "iv"
                    else gain
                )
                if best is None or score > best[0]:
                    best = (score, index, str(value), same)
        if best is None:
            return leaf
        _, index, value, same = best
        return {
            "index": index,
            "feature": LITERATURE_FEATURES[index],
            "value": value,
            "same": build([row for row, hit in zip(rows, same) if hit], remaining - 1, indices),
            "other": build(
                [row for row, hit in zip(rows, same) if not hit], remaining - 1, indices
            ),
        }

    trees = {}
    for label, rows in sorted(by_label.items()):
        indices = range(len(LITERATURE_FEATURES))
        if allowed_features is not None:
            names = set(allowed_features.get(label, ()))
            indices = [index for index, name in enumerate(LITERATURE_FEATURES) if name in names]
        trees[label] = build(
            rows, depth, indices, example_candidates if label == "in_UDP" else None
        )
    return trees


def encode(cases, trees):
    def label(step):
        node = trees.get(step.label, {})
        path = ""
        while "index" in node:
            same = step.values[node["index"]] == node["value"]
            path += "1" if same else "0"
            node = node["same" if same else "other"]
        return step.label + (" [ветвь " + path + "]" if path else "")

    return {key: tuple(label(step) for step in steps) for key, steps in cases.items()}


def measure(log, keys, model, cutoff, actual, incidents):
    scores = fitness(log, keys, model)
    selected = {k for k in keys if scores[k] < cutoff}
    summary = good_metrics(scores, selected, keys, actual, incidents)
    return summary, scores


def run(data_dir, output):
    partitions, cases, incidents, actual, labels, audit, _, hashes = load_partitions(
        data_dir, literature=True
    )
    train, valid, test = (partitions[part] for part in ("train", "validation", "test"))
    normal = [k for k in train if not actual[k]]
    counts = Counter(e for key in train for step in cases[key] for e in step.incidents)
    base = {key: tuple(step.label for step in steps) for key, steps in cases.items()}
    old = base
    controls = [
        Rule("in_TCP", "peer_port_band", "dynamic"),
        Rule("in_TCP [peer_port_band!=dynamic]", "host_count_2s", "20_or_more"),
        Rule("in_UDP", "host_count_2s", "20_or_more"),
    ]
    for rule in controls:
        old = apply_rule(old, cases, rule)
    versions = [("Исходные метки", base, {}, 0.1), ("Три прежних расщепления", old, {}, 0.1)]
    settings = {}
    for depth in (1, 2, 3, 4):
        for support in (4, 16, 48):
            trees = learn_trees(cases, train, actual, counts, depth, support)
            log = encode(cases, trees)
            for noise in NOISE:
                settings[len(versions)] = dict(depth=depth, support=support, noise=noise)
                versions.append(
                    (f"Глубина {depth}, минимум {support}, шум {noise:g}", log, trees, noise)
                )
    rows = []
    winners = {}
    for i, (name, log, tree, noise) in enumerate(versions):
        model = discover(log, normal, noise)
        scores = fitness(log, valid, model)
        row = dict(name=name, index=i, validation={})
        for budget in BUDGETS:
            cutoff = good_cutoff(scores, valid, actual, budget)
            selected = {k for k in valid if scores[k] < cutoff}
            val = good_metrics(scores, selected, valid, actual, incidents) | {"cutoff": cutoff}
            row["validation"][str(budget)] = val
            order = (val["episodes"], val["TP"], -val["FP"], val["normal_fitness"])
            if val["normal_fitness"] >= 0.90 and (
                budget not in winners or order > winners[budget][0]
            ):
                winners[budget] = (order, i, model)
        rows.append(row)
        print(i, name, [(v["episodes"], v["FP"]) for v in row["validation"].values()], flush=True)

    output.mkdir(parents=True, exist_ok=True)
    comparison = []
    for budget, index, model in [
        (0.0, i, discover(versions[i][1], normal, versions[i][3])) for i in (0, 1)
    ] + [(budget, index, model) for budget, (_, index, model) in winners.items()]:
        key = f"{index}_{budget:g}"
        name, log, trees, _ = versions[index]
        val = rows[index]["validation"][str(budget)]
        cutoff = val["cutoff"]
        metrics, scores = measure(log, test, model, cutoff, actual, incidents)
        per_family = {}
        for family in sorted({v[1] for v in labels.values()}):
            total = {i for k in test for i in incidents[k] if labels[i][1] == family}
            found = {
                i
                for k in test
                if scores[k] < cutoff
                for i in incidents[k]
                if labels[i][1] == family
            }
            per_family[family] = [len(found), len(total)]
        (output / f"labels_{key}.json").write_text(
            json.dumps(trees, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        comparison.append(
            dict(
                settings=settings.get(index),
                key=key,
                budget=budget,
                name=name,
                validation=val,
                test=metrics,
                families=per_family,
            )
        )
        print("TEST", key, metrics["episodes"], metrics["FP"], flush=True)
    (output / "coverage.json").write_text(
        json.dumps(
            dict(partitions=audit, archives=hashes, candidates=rows, comparison=comparison),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
