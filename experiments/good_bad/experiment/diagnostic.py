"""Поиск повторяющихся фрагментов в отклонённых трассах и проверка BadPN."""

import csv
import gzip
import json
from collections import Counter, defaultdict
from statistics import mean

from .detection import quality
from .explanation import Network
from .model_comparison import bounded_workflow, export_network, size, variants_net
from .replay import fitness, prefix_replayer

PAIR_FPR = 0.02

PATTERN_BUDGETS = (6, 12, 24)
MIN_EPISODES = 2
LENGTHS = (1, 2, 3, 4)


def windows(sequence):
    return {
        sequence[start : start + length]
        for length in LENGTHS
        for start in range(len(sequence) - length + 1)
    }


def metrics(selected, keys, actual, incidents):
    return dict(
        quality(selected, keys, actual),
        episodes=len(set().union(*(incidents[k] for k in selected))),
        total_episodes=len(set().union(*(incidents[k] for k in keys))),
    )


def good_metrics(scores, selected, keys, actual, incidents):
    return dict(
        metrics(selected, keys, actual, incidents),
        normal_fitness=mean(scores[k] for k in keys if not actual[k]),
        marked_fitness=mean(scores[k] for k in keys if actual[k]),
    )


def rank_patterns(log, rejected, actual, incidents, labels):
    positive, negative = defaultdict(set), Counter()
    seen_episodes = set()
    for key in rejected:
        if actual[key]:
            seen_episodes.update(incidents[key])
            for seq in windows(log[key]):
                positive[seq].update(incidents[key])
        else:
            negative.update(windows(log[key]))
    backgrounds = sum(not actual[key] for key in rejected)
    ranked = []
    for seq, episodes in positive.items():
        # Направление и протокол сами по себе не объясняют одношаговое отклонение.
        if len(episodes) < MIN_EPISODES or (len(seq) == 1 and " [" not in seq[0]):
            continue
        episode_share = (len(episodes) + 0.5) / (len(seen_episodes) + 1)
        background_share = (negative[seq] + 0.5) / (backgrounds + 1)
        ranked.append(
            dict(
                sequence=seq,
                episodes=len(episodes),
                background=negative[seq],
                families=dict(Counter(labels[e][1] for e in sorted(episodes))),
                lift=episode_share / background_share,
            )
        )
    return sorted(
        ranked, key=lambda p: (-p["lift"], -p["episodes"], -len(p["sequence"]), p["sequence"])
    )


def bad_index(patterns):
    return {tuple(pattern["sequence"]): i for i, pattern in enumerate(patterns, 1)}


def matches(sequence, index):
    return sorted(
        (start, start + length, index[window])
        for length in LENGTHS
        for start in range(len(sequence) - length + 1)
        if (window := sequence[start : start + length]) in index
    )


def pair_metrics(log, keys, rejected, patterns, actual, incidents):
    index = bad_index(patterns)
    matched = {key for key in keys if windows(log[key]) & index.keys()}
    pair = rejected & matched
    return dict(
        pair=metrics(pair, keys, actual, incidents),
        bad_standalone=metrics(matched, keys, actual, incidents),
        bad_conditional=metrics(pair, sorted(rejected), actual, incidents),
    )


def pair_order(fitted):
    val = fitted["validation"]["pair"]
    good = fitted["good"]["row"]
    return (val["episodes"], -val["FP"], good["episodes"], good["recall"], -len(fitted["patterns"]))


def fit_bad_after_good(log, train, valid, actual, incidents, labels, good):
    scores = fitness(log, train, good["model"])
    rejected = [key for key in train if scores[key] < good["row"]["cutoff"]]
    ranked = rank_patterns(log, rejected, actual, incidents, labels)

    def option(strategy, patterns, budget):
        validation = pair_metrics(
            log, valid, good["rejected"], patterns[:budget], actual, incidents
        )
        return dict(
            good=good,
            patterns=patterns[:budget],
            validation=validation,
            budget=budget,
            strategy=strategy,
            train_marked=sum(actual[k] for k in rejected),
            train_background=sum(not actual[k] for k in rejected),
            eligible_patterns=len(patterns),
        )

    empty = option("empty", [], 0)
    multistep = [pattern for pattern in ranked if len(pattern["sequence"]) > 1]
    options = [empty]
    options.extend(option("multi", multistep, budget) for budget in PATTERN_BUDGETS)
    if len(multistep) != len(ranked):
        options.extend(option("mixed", ranked, budget) for budget in PATTERN_BUDGETS)

    qualified = [opt for opt in options if opt["validation"]["pair"]["FPR"] <= PAIR_FPR]
    fit = max(qualified, key=pair_order)
    control = max((opt for opt in qualified if opt["strategy"] != "mixed"), key=pair_order)
    fit["multi_control"] = control["patterns"]
    fit["bad_choices"] = [
        dict(
            strategy=opt["strategy"],
            budget=opt["budget"],
            patterns=len(opt["patterns"]),
            **opt["validation"],
        )
        for opt in options
    ]
    return fit


def summary(fitted):
    if not fitted:
        return None
    return {
        field: fitted[field]
        for field in (
            "validation",
            "budget",
            "strategy",
            "train_marked",
            "train_background",
            "eligible_patterns",
            "patterns",
            "bad_choices",
        )
    } | {"good": fitted["good"]["row"]}


def evaluate(log, test, actual, incidents, labels, fit, output, name):
    good = fit["good"]["model"]
    path = output / f"{name}_good.pnml"
    export_network(good, path)
    patterns = fit["patterns"]
    index = bad_index(patterns)
    bad = variants_net(index) if patterns else None
    bad_size = size(bad) if bad else None
    if bad:
        assert bounded_workflow(bad) is True
        path = output / f"{name}_bad.pnml"
        export_network(bad, path)
        net = Network(path)
        # Сверяем быстрый поиск с исполнением PNML на всех различных тестовых окнах.

        observed = set(index).union(*(windows(log[key]) for key in test))
        assert all(
            net.replay(seq)["end"] == ("accept" if seq in index else "reject") for seq in observed
        )
    scores = fitness(log, test, good)
    rejected = {k for k in test if scores[k] < fit["good"]["row"]["cutoff"]}
    valid = pair_metrics(log, test, rejected, patterns, actual, incidents)
    replay = prefix_replayer(good, require_final=True)
    by_sequence = {seq: replay(seq) for seq in sorted({log[k] for k in test})}
    exact = {
        group: dict(Counter(by_sequence[log[k]]["status"] for k in test if actual[k] == marked))
        for group, marked in [("normal", False), ("marked", True)]
    }
    hits = {key: matches(log[key], index) for key in test}
    families = {label[1] for label in labels.values()}
    family_networks = {}
    for family in sorted(families):
        sequences = [
            tuple(pattern["sequence"]) for pattern in patterns if family in pattern["families"]
        ]
        if not sequences:
            continue
        model = variants_net(sequences)
        key = f"{name}_bad_{family}"
        path = output / f"{key}.pnml"
        export_network(model, path)
        net = Network(path)
        assert all(net.replay(seq)["end"] == "accept" for seq in sequences)
        family_networks[family] = dict(size=size(model), patterns=len(sequences))
    family_rows, examples = [], []
    with gzip.open(output / f"{name}_test.csv.gz", "wt", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "file",
                "window",
                "host",
                "incidents",
                "good_fitness",
                "good_exact",
                "good_reject",
                "pattern_spans",
                "sequence",
            ]
        )
        for k in test:
            writer.writerow(
                [
                    *k,
                    "|".join(sorted(incidents[k])),
                    scores[k],
                    by_sequence[log[k]]["status"],
                    k in rejected,
                    json.dumps(hits[k]),
                    json.dumps(log[k]),
                ]
            )
    for family in sorted(families):
        keys = [k for k in test if any(labels[e][1] == family for e in incidents[k])]
        covered = {
            group: len({e for k in subset for e in incidents[k] if labels[e][1] == family})
            for group, subset in [
                ("total", keys),
                ("good", [k for k in keys if k in rejected]),
                ("pair", [k for k in keys if k in rejected and hits[k]]),
            ]
        }
        attributed = [
            k
            for k in keys
            if k in rejected
            and any(family in patterns[pattern_id - 1]["families"] for _, _, pattern_id in hits[k])
        ]
        covered["family_pattern"] = len(
            {e for k in attributed for e in incidents[k] if labels[e][1] == family}
        )
        family_rows.append(dict(family=family, **covered))
        for kind, predicate in (
            (
                "confirmed_multi",
                lambda k: k in rejected and any(end - start > 1 for start, end, _ in hits[k]),
            ),
            (
                "confirmed_single",
                lambda k: k in rejected
                and hits[k]
                and all(end - start == 1 for start, end, _ in hits[k]),
            ),
            ("unexplained", lambda k: k in rejected and not hits[k]),
            ("missed", lambda k: k not in rejected),
        ):
            key = next(
                (k for k in sorted(keys, key=lambda k: (len(log[k]), k)) if predicate(k)), None
            )
            if key is not None:
                examples.append(
                    dict(
                        family=family,
                        kind=kind,
                        case=key,
                        incidents=sorted(incidents[key]),
                        sequence=log[key],
                        hits=sorted(hits[key], key=lambda hit: (hit[0] - hit[1], hit)),
                        good_fitness=scores[key],
                        good_exact=by_sequence[log[key]],
                    )
                )
    control = pair_metrics(log, test, rejected, fit["multi_control"], actual, incidents)
    one_step = [pattern for pattern in patterns if len(pattern["sequence"]) == 1]
    single = pair_metrics(log, test, rejected, one_step, actual, incidents)
    return dict(
        good=good_metrics(scores, rejected, test, actual, incidents),
        **valid,
        exact_good=exact,
        families=family_rows,
        examples=examples,
        bad_size=bad_size,
        family_networks=family_networks,
        multi_control=control["pair"],
        single=single["pair"],
        single_patterns=len(one_step),
        whole_bad_matches=sum(k in rejected and log[k] in index for k in test if actual[k]),
    )
