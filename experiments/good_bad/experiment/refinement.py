"""Уточнение меток по категориальным признакам."""

import math
from dataclasses import dataclass

from .data import LITERATURE_FEATURES


def entropy(positive, total):
    p = positive / total
    return -p * math.log2(p) - (1 - p) * math.log2(1 - p) if 0 < p < 1 else 0.0


@dataclass(frozen=True)
class Rule:
    parent: str
    attribute: str
    value: str

    def apply(self, label, step):
        if label != self.parent:
            return label
        same = step.values[LITERATURE_FEATURES.index(self.attribute)] == self.value
        return f'{label} [{self.attribute}{"=" if same else "!="}{self.value}]'


def apply_rule(log, cases, rule):
    return {
        key: tuple(
            rule.apply(label, step) for label, step in zip(sequence, cases[key], strict=True)
        )
        for key, sequence in log.items()
    }
