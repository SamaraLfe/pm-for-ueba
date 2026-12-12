"""Построение сети, оценка соответствия и проверка префикса."""

from functools import lru_cache

import pm4py
from pm4py.algo.conformance.tokenreplay import algorithm as token_replay
from pm4py.objects.log.obj import Event, EventLog, Trace
from pm4py.objects.petri_net import semantics
from pm4py.objects.petri_net.obj import Marking

PREFIX_STATE_LIMIT = 2048


def event_log(sequences):
    return EventLog([Trace([Event({"concept:name": label}) for label in seq]) for seq in sequences])


def discover(log, keys, noise):
    # Фиксируем порядок входных трасс для PM4Py.
    return pm4py.discover_petri_net_inductive(
        event_log(sorted(log[key] for key in keys)), noise_threshold=noise
    )


def fitness(log, keys, model):
    sequences = sorted({log[key] for key in keys})
    scores = replay_traces(sequences, model)
    return {key: round(1 - scores[log[key]]["score"], 12) for key in keys}


def replay_traces(sequences, model):
    net, initial, final = model
    variants = list(dict.fromkeys(sequences))
    replayed = token_replay.apply(
        event_log(variants),
        net,
        initial,
        final,
        parameters={
            "show_progress_bar": False,
            "consider_remaining_in_fitness": True,
            "consider_activities_not_in_model_in_fitness": True,
        },
    )
    known = {transition.label for transition in net.transitions if transition.label is not None}
    diagnostics = {}
    for seq, replay in zip(variants, replayed, strict=True):
        missing_labels = sum(label not in known for label in seq)
        fitness = min(1.0, max(0.0, float(replay["trace_fitness"])))
        diagnostics[seq] = {
            "token_fitness": fitness,
            "score": 1 - fitness * (1 - missing_labels / len(seq)),
            "unknown_activities": missing_labels,
            "missing_tokens": int(replay["missing_tokens"]),
            "remaining_tokens": int(replay["remaining_tokens"]),
        }
    return diagnostics


def prefix_replayer(model, *, require_final=False):
    """Находим первый недопустимый шаг префикса."""
    net, initial, final = model
    final_state = frozenset(final.items())
    visible = {t.label for t in net.transitions if t.label is not None}

    @lru_cache(maxsize=4096)
    def outgoing(state):
        marking = Marking(dict(state))
        return tuple(
            (transition.label, frozenset(semantics.execute(transition, net, marking).items()))
            for transition in semantics.enabled_transitions(net, marking)
        )

    @lru_cache(maxsize=128)
    def silent_closure(states):
        pending, seen = list(states), set(states)
        while pending:
            for label, target in outgoing(pending.pop()):
                if label is None and target not in seen:
                    seen.add(target)
                    if len(seen) > PREFIX_STATE_LIMIT:
                        return None
                    pending.append(target)
        return frozenset(seen)

    @lru_cache(maxsize=128)
    def advance(states, action):
        targets = frozenset(
            target for state in states for label, target in outgoing(state) if label == action
        )
        return None if len(targets) > PREFIX_STATE_LIMIT else silent_closure(targets)

    @lru_cache(maxsize=4096)
    def next_labels(states):
        return frozenset(
            label for state in states for label, _ in outgoing(state) if label is not None
        )

    initial_states = silent_closure(frozenset([frozenset(initial.items())]))

    def replay(sequence):
        states = initial_states
        for index, label in enumerate(sequence):
            if states is None:
                break
            following = advance(states, label)
            if following == frozenset():
                return {
                    "step": index + 1,
                    "reason": "order" if label in visible else "unseen_label",
                    "status": "reject",
                    "before": sorted(next_labels(states)) if index > 0 else None,
                }
            states = following
        status = "unknown" if states is None else "accept"
        if states is not None and require_final and final_state not in states:
            status = "reject"
        return {
            "step": None,
            "reason": None,
            "status": status,
            "before": None,
        }

    return replay
