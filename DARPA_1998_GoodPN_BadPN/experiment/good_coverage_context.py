"""Evaluate validation-calibrated fitness thresholds by observable trace context."""

import csv
import gzip
import json
from collections import defaultdict

from .good_coverage import BUDGETS, encode, learn_trees
from collections import Counter
from .data import LITERATURE_FEATURES
from .detection import good_cutoff
from .diagnostic import good_metrics
from .refinement import apply_rule
from .explanation import Network
from .model_comparison import export_network
from .pipeline import load_partitions
from .refinement import Rule
from .replay import discover, fitness

MIN_REFERENCE = 30


def context(steps, scheme):
    first = steps[0]
    length = '1' if len(steps) == 1 else '2' if len(steps) == 2 else '3+'
    if scheme == 'Длина':
        return length
    if scheme == 'Начальная метка':
        return first.label
    if scheme == 'Начальная метка и длина':
        return f'{first.label} / {length}'
    index = LITERATURE_FEATURES.index(scheme)
    return f'{first.label} / {first.values[index]}'


def run(data_dir, output):
    partitions, cases, incidents, actual, labels, *_ = load_partitions(
        data_dir, literature=True)
    train, valid, test = (partitions[k] for k in ('train', 'validation', 'test'))
    normal = [k for k in train if not actual[k]]
    base = {key: tuple(step.label for step in steps) for key, steps in cases.items()}
    old = base
    for rule in (Rule('in_TCP', 'peer_port_band', 'dynamic'),
                 Rule('in_TCP [peer_port_band!=dynamic]', 'host_count_2s', '20_or_more'),
                 Rule('in_UDP', 'host_count_2s', '20_or_more')):
        old = apply_rule(old, cases, rule)
    versions = [('Исходные метки', base, {}), ('Три прежних расщепления', old, {})]
    counts = Counter(e for key in train for step in cases[key] for e in step.incidents)
    for depth in (1, 2):
        trees = learn_trees(cases, train, actual, counts, depth, 48)
        versions.append((f'Дерево, глубина {depth}', encode(cases, trees), trees))
    schemes = ('Длина', 'Начальная метка', 'Начальная метка и длина', 'service_group',
               'repeat_band', 'host_count_2s', 'peer_port_band')
    groups = {name: {k: context(cases[k], name) for k in valid + test} for name in schemes}
    winners, trials = {}, []
    for name, log, tree in versions:
        for noise in (.05, .1, .2):
            model = discover(log, normal, noise)
            scores = fitness(log, valid, model)
            for scheme, contexts in groups.items():
                reference = defaultdict(list)
                for k in valid:
                    if not actual[k]:
                        reference[contexts[k]].append(k)
                for budget in BUDGETS:
                    fallback = good_cutoff(scores, valid, actual, 0)
                    cutoffs = {group: good_cutoff(scores, keys, actual, budget)
                               for group, keys in reference.items() if len(keys) >= MIN_REFERENCE}
                    selected = {k for k in valid if scores[k] < cutoffs.get(contexts[k], fallback)}
                    val = good_metrics(scores, selected, valid, actual, incidents)
                    assert val['FP'] <= budget * (val['TN'] + val['FP'])
                    record = dict(name=f'{name}, шум {noise:g}', rule=scheme, budget=budget, validation=val)
                    trials.append(record)
                    order = (val['episodes'], val['TP'], -val['FP'], val['normal_fitness'])
                    if val['normal_fitness'] >= .9 and (budget not in winners or order > winners[budget][0]):
                        winners[budget] = (order, record, log, model, tree, cutoffs, fallback)
            print('Процедуры калибровки проверены:', name, noise, flush=True)

    result = []
    output.mkdir(parents=True, exist_ok=True)
    for budget, (_, selected, log, model, tree, cutoffs, fallback) in winners.items():
        name = f'context_{budget:g}'
        contexts = groups[selected['rule']]
        scores = fitness(log, test, model)
        alarms = {k for k in test if scores[k] < cutoffs.get(contexts[k], fallback)}
        metrics = good_metrics(scores, alarms, test, actual, incidents)
        per_family = {}
        for family in sorted({v[1] for v in labels.values()}):
            total = {i for k in test for i in incidents[k] if labels[i][1] == family}
            found = {i for k in alarms for i in incidents[k] if labels[i][1] == family}
            per_family[family] = [len(found), len(total)]
        result.append(dict(selected, key=name, test=metrics, families=per_family,
                           cutoffs=cutoffs, fallback=fallback))
        path = output / f'good_{name}.pnml'
        export_network(model, path)
        Network(path).draw(path.with_suffix('.svg'), name, label_text=str)
        (output / f'labels_{name}.json').write_text(json.dumps(tree, ensure_ascii=False, indent=2), encoding='utf-8')
        with gzip.open(output / f'test_{name}.csv.gz', 'wt', newline='', encoding='utf-8') as stream:
            writer = csv.writer(stream)
            writer.writerow(['file', 'window', 'host', 'incidents', 'fitness', 'alert', 'sequence', 'group', 'cutoff'])
            for k in test:
                writer.writerow([*k, '|'.join(sorted(incidents[k])), scores[k], k in alarms, json.dumps(log[k]),
                                 contexts[k], cutoffs.get(contexts[k], fallback)])
        print('TEST', selected, metrics['episodes'], metrics['FP'], flush=True)
    (output / 'context.json').write_text(json.dumps(dict(comparison=result, candidates=trials),
                                                    ensure_ascii=False, indent=2), encoding='utf-8')
