"""Сравнение способов агрегации, поиска и локализации отклонений."""

import json
from collections import Counter, defaultdict
from dataclasses import asdict
from itertools import product

from .detection import good_cutoff
from .diagnostic import LENGTHS, fit_bad_after_good, good_metrics, metrics, windows
from .good_coverage import encode, learn_trees
from .metric_comparison import rank_events
from .model_comparison import size, variants_net
from .pipeline import load_partitions
from .refinement import Rule
from .refinement import apply_rule
from .replay import discover, fitness

ALARM_LIMIT = 0.05
PAIR_LIMIT = 0.02
REFERENCE_NOISE = 0.2


def episode_set(keys, incidents):
    return set().union(*(incidents[key] for key in keys))


def good_model(log, train, valid, actual, incidents, noise):
    model = discover(log, [key for key in train if not actual[key]], noise)
    scores = fitness(log, valid, model)
    cutoff = good_cutoff(scores, valid, actual, ALARM_LIMIT)
    rejected = {key for key in valid if scores[key] < cutoff}
    return dict(
        model=model,
        rejected=rejected,
        row=dict(good_metrics(scores, rejected, valid, actual, incidents), cutoff=cutoff),
    )


def test_good(log, keys, actual, incidents, fitted):
    scores = fitness(log, keys, fitted["model"])
    rejected = {key for key in keys if scores[key] < fitted["row"]["cutoff"]}
    return good_metrics(scores, rejected, keys, actual, incidents), rejected


def spans(sequence):
    for start in range(len(sequence)):
        for length in LENGTHS:
            if start + length <= len(sequence):
                yield sequence[start : start + length], start, start + length


def localized(log, cases, keys, rejected, patterns, actual, incidents, *, target=None):
    matched, aligned, multistep = set(), set(), set()
    for key in sorted(rejected):
        for sequence, start, end in spans(log[key]):
            if sequence not in patterns:
                continue
            matched.add(key)
            inside = set().union(*(step.incidents for step in cases[key][start:end]))
            if target is not None:
                inside &= target
            aligned.update(inside)
            if end - start > 1:
                multistep.update(inside)
    matched_episodes = episode_set(matched, incidents)
    if target is not None:
        matched_episodes &= target
    return dict(
        pair=metrics(matched, keys, actual, incidents),
        matched=len(matched_episodes),
        localized=len(aligned),
        localized_multi=len(multistep),
        localized_ids=sorted(aligned),
    )


def diagnostic_comparison(
    log, cases, train, valid, test, actual, incidents, labels, fitted, test_rejected
):
    original = fit_bad_after_good(log, train, valid, actual, incidents, labels, fitted)
    scores = fitness(log, train, fitted["model"])
    positive, negative = defaultdict(set), Counter()
    for key in train:
        if scores[key] >= fitted["row"]["cutoff"]:
            continue
        if not actual[key]:
            negative.update(windows(log[key]))
            continue
        for seq, start, end in spans(log[key]):
            if len(seq) > 1 or " [" in seq[0]:
                positive[seq].update(
                    set().union(*(step.incidents for step in cases[key][start:end]))
                )

    def rank(family=None):
        evidence = {
            seq: {e for e in ids if family is None or labels[e][1] == family}
            for seq, ids in positive.items()
        }
        return sorted(
            (seq for seq, ids in evidence.items() if len(ids) >= 2),
            key=lambda seq: (
                -len(evidence[seq]) / (negative[seq] + 0.5),
                -len(evidence[seq]),
                -len(seq),
                seq,
            ),
        )

    global_list = rank()
    family_lists = {
        family: rank(family) for family in sorted({label[1] for label in labels.values()})
    }
    options = [("existing", {"all": [tuple(row["sequence"]) for row in original["patterns"]]})]
    for per_family in (1, 2, 3):
        options.append(("global", {"all": global_list[: 4 * per_family]}))
        options.append(
            (
                "families",
                {family: seqs[:per_family] for family, seqs in family_lists.items() if seqs},
            )
        )
    rows = []
    for scheme, networks in options:
        patterns = {seq for seqs in networks.values() for seq in seqs}
        validation = localized(log, cases, valid, fitted["rejected"], patterns, actual, incidents)
        rows.append(
            dict(
                scheme=scheme,
                validation=validation,
                patterns=len(patterns),
                networks={
                    key: dict(patterns=len(seqs), **size(variants_net(seqs)))
                    for key, seqs in networks.items()
                    if seqs
                },
                sequences=sorted(patterns),
            )
        )
    selected = {}
    for index, row in enumerate(rows):
        val = row["validation"]
        if val["pair"]["FPR"] > PAIR_LIMIT:
            continue
        ordering = (val["localized"], -val["pair"]["FP"], val["localized_multi"], -row["patterns"])
        scheme = row["scheme"]
        if scheme not in selected or ordering > selected[scheme][0]:
            selected[scheme] = (ordering, index)
    for row in rows:
        patterns = {tuple(seq) for seq in row["sequences"]}
        row["test"] = localized(log, cases, test, test_rejected, patterns, actual, incidents)
        row["test_by_family"] = dict(
            sorted(Counter(labels[e][1] for e in row["test"]["localized_ids"]).items())
        )
    return dict(
        rows=rows,
        selected={key: pair[1] for key, pair in selected.items()},
        eligible_by_family={family: len(seqs) for family, seqs in family_lists.items()},
    )


def search_settings(logs, noise_values, train, valid, actual, incidents):
    fits = []
    for (name, log), noise in product(logs.items(), noise_values):
        good = good_model(log, train, valid, actual, incidents, noise)
        fits.append((name, noise, log, good))
    return fits


def validation_order(good):
    row = good["row"]
    return row["normal_fitness"] >= 0.9, row["episodes"], -row["FP"], row["TP"]


def tree_log(cases, train, actual, excluded_types=(), labels=None):
    filtered = [
        key
        for key in train
        if not excluded_types
        or not any(labels[e][0] in excluded_types for step in cases[key] for e in step.incidents)
    ]
    counts = Counter(e for key in filtered for step in cases[key] for e in step.incidents)
    return encode(cases, learn_trees(cases, filtered, actual, counts, 4, 16)), filtered


def ablation(data_dir, output, greedy_file):
    partitions, cases, incidents, actual, labels, audit, _, hashes = load_partitions(
        data_dir, literature=True
    )
    train, valid, test = (partitions[part] for part in ("train", "validation", "test"))
    original = {key: tuple(step.label for step in steps) for key, steps in cases.items()}
    tree, _ = tree_log(cases, train, actual)
    greedy = original
    if greedy_file.is_file():
        previous = json.loads(greedy_file.read_text(encoding="utf-8"))
        assert previous["archives"] == hashes
        for round_row in previous["rows"][previous["winner"]]["history"]:
            if round_row["accepted"]:
                greedy = apply_rule(greedy, cases, Rule(**round_row["accepted"]["rule"]))
    logs = dict(original=original, tree=tree)
    if greedy is not original:
        logs["greedy"] = greedy
    trials = search_settings(logs, (0.05, 0.1, 0.2), train, valid, actual, incidents)
    selected = {
        name: max(
            (row for row in trials if row[0] == name), key=lambda row: validation_order(row[3])
        )[1]
        for name in logs
    }
    rows = []
    for name, noise, log, good in trials:
        test_row, _ = test_good(log, test, actual, incidents, good)
        rows.append(
            dict(
                labels=name,
                noise=noise,
                tuned=selected[name] == noise,
                validation=good["row"],
                test=test_row,
            )
        )
    fitted = next(row[3] for row in trials if row[:2] == ("tree", REFERENCE_NOISE))
    _, rejected = test_good(tree, test, actual, incidents, fitted)
    diagnostics = diagnostic_comparison(
        tree, cases, train, valid, test, actual, incidents, labels, fitted, rejected
    )
    print("Ablation and diagnostics complete", flush=True)

    counts_test = Counter(labels[e][0] for e in episode_set(test, incidents))
    counts_train = Counter(labels[e][0] for e in episode_set(train, incidents))
    holdout = []
    for name, test_count in sorted(counts_test.items()):
        if name not in counts_train or test_count < 2:
            continue
        target = {e for e in episode_set(test, incidents) if labels[e][0] == name}
        control_valid = [
            key for key in valid if not any(labels[e][0] == name for e in incidents[key])
        ]
        unseen, restricted_train = tree_log(cases, train, actual, (name,), labels)
        row = dict(
            name=name,
            family=labels[min(target)][1],
            test_episodes=len(target),
            training_episodes_removed=counts_train[name],
            validation_traces_removed=len(valid) - len(control_valid),
        )
        for mode, log, subset in [("seen", tree, train), ("held_out", unseen, restricted_train)]:
            model = good_model(log, subset, control_valid, actual, incidents, REFERENCE_NOISE)
            bad = fit_bad_after_good(log, subset, control_valid, actual, incidents, labels, model)
            good_test, test_rejected = test_good(log, test, actual, incidents, model)
            evidence = localized(
                log,
                cases,
                test,
                test_rejected,
                {tuple(p["sequence"]) for p in bad["patterns"]},
                actual,
                incidents,
                target=target,
            )
            row[mode] = dict(
                detected=len(episode_set(test_rejected, incidents) & target),
                matched=evidence["matched"],
                localized=evidence["localized"],
                FP=good_test["FP"],
                FPR=good_test["FPR"],
            )
        holdout.append(row)
        print("Type holdout", name, row["held_out"], flush=True)

    rolling = []
    first_week = train + valid
    days = ("monday", "tuesday", "wednesday", "thursday", "friday")
    for end in (2, 3, 4):
        later = [key for key in first_week if key[0].endswith("/" + days[end])]
        reserved = episode_set(later, incidents)
        earlier = [
            key
            for key in first_week
            if key[0].split("/")[1] in days[:end] and not incidents[key] & reserved
        ]
        if not reserved or not any(not actual[key] for key in later):
            continue
        expanded, _ = tree_log(cases, earlier, actual)
        options = search_settings(
            dict(original=original, tree=expanded),
            (REFERENCE_NOISE,),
            earlier,
            later,
            actual,
            incidents,
        )
        rolling.append(dict(day=days[end], results={row[0]: row[3]["row"] for row in options}))
    save(
        output,
        dict(
            ablation=rows,
            diagnostics=diagnostics,
            holdout=holdout,
            rolling=rolling,
            archives=hashes,
            audit=audit,
        ),
    )


def geometry(data_dir, output, window_seconds, group_service):
    partitions, cases, incidents, actual, labels, audit, _, hashes = load_partitions(
        data_dir, literature=True, window_seconds=window_seconds, group_service=group_service
    )
    train, valid, test = (partitions[part] for part in ("train", "validation", "test"))
    log, _ = tree_log(cases, train, actual)
    fitted = good_model(log, train, valid, actual, incidents, REFERENCE_NOISE)
    bad = fit_bad_after_good(log, train, valid, actual, incidents, labels, fitted)
    test_row, rejected = test_good(log, test, actual, incidents, fitted)
    patterns = {tuple(row["sequence"]) for row in bad["patterns"]}
    validation_scores = fitness(log, valid, fitted["model"])
    test_scores = fitness(log, test, fitted["model"])
    operating_points = []
    for budget in (0.01, 0.02, 0.03, ALARM_LIMIT):
        cutoff = good_cutoff(validation_scores, valid, actual, budget)
        detected_valid = {key for key in valid if validation_scores[key] < cutoff}
        detected_test = {key for key in test if test_scores[key] < cutoff}
        operating_points.append(
            dict(
                budget=budget,
                cutoff=cutoff,
                validation=metrics(detected_valid, valid, actual, incidents),
                test=metrics(detected_test, test, actual, incidents),
                test_detected_ids=sorted(episode_set(detected_test, incidents)),
            )
        )
    save(
        output,
        dict(
            window_seconds=window_seconds,
            group_service=group_service,
            audit=audit,
            archives=hashes,
            validation=fitted["row"],
            test=test_row,
            patterns=len(patterns),
            test_episode_ids=sorted(episode_set(test, incidents)),
            test_detected_ids=sorted(episode_set(rejected, incidents)),
            operating_points=operating_points,
            evidence=localized(log, cases, test, rejected, patterns, actual, incidents),
        ),
    )


def compare_search(data_dir, output):
    partitions, cases, incidents, actual, labels, _, _, hashes = load_partitions(
        data_dir, literature=True
    )
    train, valid, test = (partitions[part] for part in ("train", "validation", "test"))
    original = {key: tuple(step.label for step in steps) for key, steps in cases.items()}
    counts = Counter(e for key in train for step in cases[key] for e in step.incidents)
    cache = {}

    def good_order(good):
        return validation_order(good)

    baseline = good_model(original, train, valid, actual, incidents, REFERENCE_NOISE)
    results = []
    for width in (1, 3):
        best = ((), original, baseline)
        frontier = [best]
        rounds = []
        for _ in range(4):
            candidates = []
            attempted = set()
            streams = []
            for path, log, _ in frontier:
                ranking = rank_events(log, cases, train, actual, counts, "supported", "gini")
                streams.append(
                    (
                        path,
                        log,
                        iter(
                            rule
                            for _, _, _, _, features in ranking[:4]
                            for _, rule, _ in features[:4]
                        ),
                    )
                )
            while streams and len(attempted) < 16:
                remaining = []
                for path, log, rules in streams:
                    rule = next(rules, None)
                    if rule is None:
                        continue
                    remaining.append((path, log, rules))
                    next_path = (*path, rule)
                    if next_path in attempted:
                        continue
                    attempted.add(next_path)
                    updated = apply_rule(log, cases, rule)
                    if next_path not in cache:
                        cache[next_path] = good_model(
                            updated, train, valid, actual, incidents, REFERENCE_NOISE
                        )
                    candidates.append((next_path, updated, cache[next_path]))
                    if len(attempted) == 16:
                        break
                streams = remaining
            rounds.append(len(attempted))
            if not candidates:
                break
            candidates.sort(key=lambda row: good_order(row[2]), reverse=True)
            if good_order(candidates[0][2]) > good_order(best[2]):
                best = candidates[0]
            frontier = candidates[:width]
        path, log, good = best
        bad = fit_bad_after_good(log, train, valid, actual, incidents, labels, good)
        test_row, rejected = test_good(log, test, actual, incidents, good)
        evidence = localized(
            log,
            cases,
            test,
            rejected,
            {tuple(row["sequence"]) for row in bad["patterns"]},
            actual,
            incidents,
        )
        results.append(
            dict(
                width=width,
                evaluations=rounds,
                rules=[asdict(rule) for rule in path],
                validation=good["row"],
                test=test_row,
                evidence=evidence,
            )
        )
        print(
            "Search width",
            width,
            "validation",
            good["row"]["episodes"],
            "test",
            test_row["episodes"],
            flush=True,
        )
    save(output, dict(rows=results, archives=hashes))


def save(output, data):
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
