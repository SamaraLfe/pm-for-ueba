"""Обучение BadPN после выбора GoodPN на валидации."""

import json
from collections import Counter, defaultdict


def label_conditions(trees):
    """Восстанавливаем условия ветвей дерева в порядке от корня к листу."""

    def leaves(label, node, path, predicates):
        if "index" not in node:
            if path:
                yield f"{label} [ветвь {path}]", [label, *predicates]
            return
        feature, value = node["feature"], node["value"]
        yield from leaves(label, node["same"], path + "1", (*predicates, f"{feature} = {value}"))
        yield from leaves(label, node["other"], path + "0", (*predicates, f"{feature} ≠ {value}"))

    return dict(item for label, node in trees.items() for item in leaves(label, node, "", ()))


def run_balanced(data_dir, output, coverage_dir):
    from .good_coverage import encode, learn_trees
    from .diagnostic import evaluate, fit_bad_after_good, good_metrics, summary
    from .model_comparison import size
    from .pipeline import load_partitions
    from .replay import discover, fitness, replay_traces

    source = coverage_dir
    comparison = json.loads((source / "coverage.json").read_text(encoding="utf-8"))["comparison"]
    contextual = json.loads((source / "context.json").read_text(encoding="utf-8"))["comparison"]
    choices = comparison[2:] + contextual
    admissible = [row for row in choices if row["budget"] <= 0.05]
    selected = max(
        admissible,
        key=lambda row: (
            row["validation"]["episodes"],
            -row["validation"]["FP"],
            row["validation"]["TP"],
            row["validation"]["normal_fitness"],
        ),
    )
    partitions, cases, incidents, actual, labels, audit, _, hashes = load_partitions(
        data_dir, literature=True
    )
    train, valid, test = (partitions[part] for part in ("train", "validation", "test"))
    trees = json.loads((source / f'labels_{selected["key"]}.json').read_text(encoding="utf-8"))
    log = encode(cases, trees)
    # Для построения общей BadPN нужен единый порог и дерево выбранной GoodPN.
    if not selected.get("settings"):
        raise ValueError(
            "Выбран контрольный вариант или групповой порог. Проверьте конфигурацию GoodPN."
        )
    settings = selected["settings"]
    noise = settings["noise"]
    model = discover(log, [key for key in train if not actual[key]], noise)
    cutoff = selected["validation"]["cutoff"]
    scores = fitness(log, valid, model)
    rejected = {key for key in valid if scores[key] < cutoff}
    validation = good_metrics(scores, rejected, valid, actual, incidents)
    for metric in ("episodes", "TP", "FP"):
        assert validation[metric] == selected["validation"][metric], (metric, validation, selected)
    good = dict(
        model=model,
        rejected=rejected,
        row=dict(selected["validation"], cutoff=cutoff, size=size(model), name=selected["name"]),
    )
    fitted = fit_bad_after_good(log, train, valid, actual, incidents, labels, good)
    output.mkdir(parents=True, exist_ok=True)
    testing = evaluate(log, test, actual, incidents, labels, fitted, output, "balanced")
    for metric in ("episodes", "TP", "FP"):
        assert testing["good"][metric] == selected["test"][metric], (metric, testing, selected)
    candidates = []
    depth, support = settings["depth"], settings["support"]
    episode_weights = Counter(e for key in train for step in cases[key] for e in step.incidents)
    assert (
        learn_trees(
            cases, train, actual, episode_weights, depth, support, example_candidates=candidates
        )
        == trees
    )
    best_by_feature = {}
    for candidate in sorted(candidates, key=lambda row: -row["gain"]):
        best_by_feature.setdefault(candidate["feature"], candidate)
    taxonomy = defaultdict(Counter)
    for incident in sorted(set().union(*(incidents[key] for key in test))):
        name, family = labels[incident]
        taxonomy[family][name] += 1
    examples = testing["examples"]
    replays = replay_traces(sorted({tuple(row["sequence"]) for row in examples}), model)
    known = {transition.label for transition in model[0].transitions}
    for row in examples:
        row["fitness_detail"] = replays[tuple(row["sequence"])]
        row["known_steps"] = [label in known for label in row["sequence"]]
        row["step_incidents"] = [
            [dict(id=e, name=labels[e][0], family=labels[e][1]) for e in sorted(step.incidents)]
            for step in cases[tuple(row["case"])]
        ]
    result = dict(
        archives=hashes,
        partitions=audit,
        source_key=selected["key"],
        taxonomy=taxonomy,
        split_audit=list(best_by_feature.values()),
        controls=comparison[:2],
        selected=selected,
        good_choices=choices,
        trees=trees,
        fitted=summary(fitted),
        test=testing,
    )
    (output / "balanced.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result
