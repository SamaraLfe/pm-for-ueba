"""Сравнение отбора признаков по WoE и выбора условий по IV."""

import json
from collections import Counter, defaultdict
from math import fsum

from .data import LITERATURE_FEATURES
from .diagnostic import fit_bad_after_good
from .extended_evaluation import good_model, localized, test_good
from .feature_scores import SMOOTHING, training_steps, woe_iv
from .good_coverage import encode, learn_trees
from .pipeline import load_partitions

WOE_FEATURE_COUNT = 5
WOE_MIN_ATTACK = 2
MIN_BACKGROUND = 16


def rank_features(by_label):
    ranking = {}
    for label, rows in sorted(by_label.items()):
        attack_total = fsum(weight for _, weight, attack in rows if attack)
        background_total = fsum(weight for _, weight, attack in rows if not attack)
        if not attack_total or not background_total:
            continue
        features = []
        for index, name in enumerate(LITERATURE_FEATURES):
            attack, background = Counter(), Counter()
            counts = defaultdict(lambda: [0, 0])
            for values, weight, is_attack in rows:
                category = values[index]
                (attack if is_attack else background)[category] += weight
                counts[category][0 if is_attack else 1] += 1
            values = sorted(counts)
            p = [attack[value] / attack_total for value in values]
            q = [background[value] / background_total for value in values]
            categories = [
                dict(
                    value=value,
                    attack_steps=counts[value][0],
                    background_steps=counts[value][1],
                    attack_share=a,
                    background_share=b,
                    woe=woe,
                    contribution=contribution,
                )
                for value, a, b, (woe, contribution) in zip(values, p, q, woe_iv(p, q), strict=True)
            ]
            features.append(
                dict(
                    feature=name,
                    iv=fsum(item["contribution"] for item in categories),
                    categories=categories,
                )
            )
        ranking[label] = sorted(features, key=lambda row: (-row["iv"], row["feature"]))
    return ranking


def select_by_woe(ranking):
    """Сравниваем абсолютные значения WoE только для категорий с достаточной опорой."""
    selected = {}
    for label, features in ranking.items():
        rows = []
        for feature in features:
            categories = feature["categories"]
            total_background = sum(category["background_steps"] for category in categories)
            eligible = [
                category
                for category in categories
                if category["attack_steps"] >= WOE_MIN_ATTACK
                and min(
                    category["background_steps"], total_background - category["background_steps"]
                )
                >= MIN_BACKGROUND
            ]
            if eligible:
                strongest = max(eligible, key=lambda category: abs(category["woe"]))
                rows.append(
                    dict(
                        feature=feature["feature"],
                        value=strongest["value"],
                        woe=strongest["woe"],
                        score=abs(strongest["woe"]),
                        attack_steps=strongest["attack_steps"],
                        background_steps=strongest["background_steps"],
                    )
                )
        selected[label] = sorted(rows, key=lambda row: (-row["score"], row["feature"]))[
            :WOE_FEATURE_COUNT
        ]
    return selected


def run(data_dir, output):
    partitions, cases, incidents, actual, labels, _, _, hashes = load_partitions(
        data_dir, literature=True
    )
    train, valid, test = (partitions[part] for part in ("train", "validation", "test"))
    weights = Counter(e for key in train for step in cases[key] for e in step.incidents)
    ranking = rank_features(training_steps(cases, train, actual, weights))
    selected = select_by_woe(ranking)
    allowed_features = {label: [row["feature"] for row in rows] for label, rows in selected.items()}
    models = {}
    for name in ("gini", "woe_gini", "iv"):
        trees = learn_trees(
            cases,
            train,
            actual,
            weights,
            4,
            MIN_BACKGROUND,
            criterion="iv" if name == "iv" else "gini",
            allowed_features=allowed_features if name == "woe_gini" else None,
        )
        log = encode(cases, trees)
        fitted = good_model(log, train, valid, actual, incidents, 0.2)
        bad = fit_bad_after_good(log, train, valid, actual, incidents, labels, fitted)
        patterns = {tuple(row["sequence"]) for row in bad["patterns"]}
        models[name] = dict(
            trees=trees,
            validation=fitted["row"],
            patterns=len(patterns),
            training_bad=bad["train_marked"],
            validation_bad=localized(
                log, cases, valid, fitted["rejected"], patterns, actual, incidents
            ),
        )
        models[name]["test"], rejected = test_good(log, test, actual, incidents, fitted)
        models[name]["test_bad"] = localized(
            log, cases, test, rejected, patterns, actual, incidents
        )
        print(
            name,
            models[name]["validation"]["episodes"],
            models[name]["test"]["episodes"],
            flush=True,
        )

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            dict(
                archives=hashes,
                smoothing=SMOOTHING,
                ranking=ranking,
                models=models,
                woe_selection=selected,
            ),
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        ),
        encoding="utf-8",
    )
