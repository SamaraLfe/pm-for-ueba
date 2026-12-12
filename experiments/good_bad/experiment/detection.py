"""Выбор порога по фоновым трассам и подсчёт ошибок."""

import math

FPR_LIMIT = 0.02


def good_cutoff(good, keys, actual, rate=FPR_LIMIT):
    background = sorted(good[key] for key in keys if not actual[key])
    budget = math.floor(rate * len(background))
    return background[budget]


def quality(selected, keys, actual):
    tp = sum(actual[key] for key in selected)
    fp = len(selected) - tp
    positive = sum(actual[key] for key in keys)
    negative = len(keys) - positive
    return {
        "TP": tp,
        "FP": fp,
        "FN": positive - tp,
        "TN": negative - fp,
        "recall": tp / positive if positive else None,
        "FPR": fp / negative if negative else None,
        "precision": tp / (tp + fp) if tp + fp else None,
    }
