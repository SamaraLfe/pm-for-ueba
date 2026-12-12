"""Веса обучающих шагов и вклад категорий в разделение классов."""

from collections import defaultdict
from math import log

SMOOTHING = 0.01


def training_steps(cases, train, actual, episode_weight):
    # Нормируем вклад длинных эпизодов и фоновых трасс по числу их шагов.
    by_label = defaultdict(list)
    for key in train:
        for step in cases[key]:
            if step.incidents:
                weight = sum(1 / episode_weight[e] for e in step.incidents)
                by_label[step.label].append((step.values, weight, True))
            elif not actual[key]:
                by_label[step.label].append((step.values, 1 / len(cases[key]), False))
    return by_label


def woe_iv(attack_shares, background_shares):
    """Добавляем одинаковую долю равномерного распределения к обоим классам."""
    uniform = SMOOTHING / len(attack_shares)
    result = []
    for p, q in zip(attack_shares, background_shares, strict=True):
        attack = (1 - SMOOTHING) * p + uniform
        background = (1 - SMOOTHING) * q + uniform
        woe = log(attack / background)
        result.append((woe, (attack - background) * woe))
    return result
