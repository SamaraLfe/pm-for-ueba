"""Petri-net discovery, token replay and exact prefix replay."""

import math
from collections import Counter
from functools import lru_cache
from types import ModuleType

import pm4py
from pm4py.algo.conformance.tokenreplay import algorithm as token_replay
from pm4py.objects.log.obj import Event, EventLog, Trace
from pm4py.objects.petri_net import semantics
from pm4py.objects.petri_net.obj import Marking

from .data import REFERENCE_DIR, csv_rows, published_file

PREFIX_STATE_LIMIT = 2048
TOLERANCE = 1e-12


def reference_module(name):
    """Load the reference implementation from the same commit as the input data."""
    filename = f"{name}.py"
    module = ModuleType(f"darpa_reference_{name}")
    source = compile(published_file(filename), f"{REFERENCE_DIR}/{filename}", "exec")
    exec(source, module.__dict__)
    return module


exact_accept = reference_module("conformance").exact_accept


def event_log(sequences):
    return EventLog([Trace([Event({"concept:name": label}) for label in seq]) for seq in sequences])


def discover_model(training, noise, pnml):
    model = pm4py.discover_petri_net_inductive(event_log(training), noise_threshold=noise)
    pm4py.write_pnml(*model, str(pnml))
    return pm4py.read_pnml(str(pnml))


def published_model(pnml):
    pnml.write_bytes(published_file("results/host_300s/inductive/model.pnml"))
    return pm4py.read_pnml(str(pnml))


def replay_traces(sequences, model, *, exact=True):
    net, initial, final = model
    variants = list(dict.fromkeys(sequences))
    replayed = token_replay.apply(
        event_log(variants), net, initial, final,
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
            "exact_accept": exact_accept(seq, net, initial, final) if exact else None,
        }
    return diagnostics


def evaluate(cases, sequences, model, *, exact=True):
    diagnostics = replay_traces(sequences.values(), model, exact=exact)
    scores = sorted(diagnostics[sequences[case.key]]["score"] for case in cases["calibration"])
    threshold = scores[math.ceil(0.99 * len(scores)) - 1]
    results = {}
    for split, population in cases.items():
        for case in population:
            sequence = sequences[case.key]
            outcome = diagnostics[sequence]
            results[case.key] = {
                "case_id": case.key,
                "split": split,
                "actual_attack": case.attack,
                "phases": sorted({phase for event in case.events for phase in event.phases}),
                "steps": len(sequence),
                **outcome,
                "predicted_attack": outcome["score"] > threshold + TOLERANCE,
            }
    return results, threshold


def check_reproduction(results, threshold):
    reference = list(csv_rows(published_file("results/host_300s/inductive/trace_diagnostics.csv")))
    assert set(results) == {row["case_id"] for row in reference}
    counts = Counter()
    columns = ("score", "token_fitness", "unknown_activities", "missing_tokens", "remaining_tokens")
    for row in reference:
        current = results[row["case_id"]]
        for column in columns:
            assert math.isclose(float(row[column]), current[column], abs_tol=TOLERANCE), (row["case_id"], column)
        assert current["predicted_attack"] == (row["predicted_attack"] == "True")
        assert math.isclose(float(row["threshold"]), threshold, abs_tol=TOLERANCE)
        same_exact = str(current["exact_accept"]) == (row["exact_accept"] or "None")
        counts["exact_same" if same_exact else "exact_different_at_limit"] += 1
    return {"windows": len(reference), "threshold": threshold, **counts}


def prefix_replayer(model):
    """Find the first unusable label, accepting any reachable end marking."""
    net, initial, _ = model
    visible = {t.label for t in net.transitions if t.label is not None}

    @lru_cache(maxsize=4096)
    def outgoing(state):
        marking = Marking(dict(state))
        return tuple(
            (transition.label, frozenset(semantics.execute(transition, net, marking).items()))
            for transition in semantics.enabled_transitions(net, marking)
        )

    @lru_cache(maxsize=4096)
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

    @lru_cache(maxsize=4096)
    def advance(states, action):
        targets = frozenset(
            target for state in states for label, target in outgoing(state) if label == action
        )
        return None if len(targets) > PREFIX_STATE_LIMIT else silent_closure(targets)

    @lru_cache(maxsize=4096)
    def next_labels(states):
        return frozenset(label for state in states for label, _ in outgoing(state) if label is not None)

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
        return {
            "step": None,
            "reason": None,
            "status": "unknown" if states is None else "accept",
            "before": None,
        }

    return replay
