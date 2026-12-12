"""Построение, проверка и экспорт сетей для выбранных вариантов трасс."""

from collections import defaultdict, deque
from copy import deepcopy

import pm4py
from pm4py.objects.petri_net import semantics
from pm4py.objects.petri_net.obj import Marking, PetriNet
from pm4py.objects.petri_net.utils import petri_utils


def size(model):
    net, _, _ = model
    silent = sum(t.label is None for t in net.transitions)
    return dict(
        places=len(net.places),
        arcs=len(net.arcs),
        visible=len(net.transitions) - silent,
        silent=silent,
    )


def bounded_workflow(model, *, state_limit=4096):
    """При исчерпании лимита состояний результат проверки остаётся неопределённым."""
    net, initial, final = model
    sources = {p for p in net.places if not p.in_arcs}
    sinks = {p for p in net.places if not p.out_arcs}
    if set(initial) != sources or set(final) != sinks or len(sources) != 1 or len(sinks) != 1:
        return False
    if sum(initial.values()) != 1 or sum(final.values()) != 1:
        return False
    nodes = set(net.places) | set(net.transitions)

    def reachable(start, forwards):
        reached, pending = set(start), list(start)
        while pending:
            node = pending.pop()
            others = (
                {a.target for a in node.out_arcs} if forwards else {a.source for a in node.in_arcs}
            )
            pending.extend(others - reached)
            reached.update(others)
        return reached

    if reachable(sources, True) != nodes or reachable(sinks, False) != nodes:
        return False
    final_state = frozenset(final.items())
    first = frozenset(initial.items())
    end = next(iter(sinks))
    incoming, fired = defaultdict(set), set()
    seen, queued = {first}, deque([first])
    while queued:
        state = queued.popleft()
        marking = Marking(dict(state))
        if marking[end] and state != final_state:
            return False
        enabled = semantics.enabled_transitions(net, marking)
        if not enabled and state != final_state:
            return False
        for transition in enabled:
            following = frozenset(semantics.execute(transition, net, marking).items())
            incoming[following].add(state)
            fired.add(transition)
            if following not in seen:
                seen.add(following)
                queued.append(following)
                if len(seen) > state_limit:
                    return None
    if final_state not in seen or fired != net.transitions:
        return False
    can_finish, queued = {final_state}, deque([final_state])
    while queued:
        predecessors = incoming[queued.popleft()] - can_finish
        can_finish.update(predecessors)
        queued.extend(predecessors)
    return seen == can_finish


def export_network(model, path):
    """Назначаем уникальные идентификаторы PNML даже при пустых именах узлов."""
    net, initial, final = deepcopy(model)
    for index, place in enumerate(sorted(net.places, key=lambda p: p.name)):
        place.name = f"p_{index}"

    def transition_order(transition):
        return (
            transition.name,
            transition.label or "",
            sorted((arc.source.name, arc.weight) for arc in transition.in_arcs),
            sorted((arc.target.name, arc.weight) for arc in transition.out_arcs),
        )

    for index, transition in enumerate(sorted(net.transitions, key=transition_order)):
        transition.name = f"t_{index}"
    pm4py.write_pnml(net, initial, final, str(path))
    exported = pm4py.read_pnml(str(path))
    if size(exported) != size(model):
        raise ValueError(f"Exported PNML does not preserve the model size: {path}")


def variants_net(sequences):
    """Сеть принимает только отобранные варианты обучающих трасс."""
    tree = {}
    for sequence in sorted(set(sequences)):
        branch = tree
        for label in sequence:
            branch = branch.setdefault(label, {})
        branch[None] = {}
    net = PetriNet("training_variants")
    final = petri_utils.add_place(net, name="end")
    states = {}

    def suffix(branch):
        terminal = None in branch
        children = tuple(
            (label, suffix(target))
            for label, target in sorted(
                ((label, target) for label, target in branch.items() if label is not None)
            )
        )
        if terminal and not children:
            return final
        signature = (terminal, children)
        if signature not in states:
            place = petri_utils.add_place(net, name=f"p_{len(states)}")
            states[signature] = place
            outgoing = (*children, (None, final)) if terminal else children
            for label, target in outgoing:
                transition = petri_utils.add_transition(
                    net, name=f"t_{len(net.transitions)}", label=label
                )
                petri_utils.add_arc_from_to(place, transition, net)
                petri_utils.add_arc_from_to(transition, target, net)
        return states[signature]

    initial = suffix(tree)
    return net, Marking({initial: 1}), Marking({final: 1})
