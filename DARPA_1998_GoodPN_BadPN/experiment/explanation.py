"""Replay selected test traces against the exported PNML models."""

import json
import re
import subprocess
from collections import Counter, defaultdict
from functools import lru_cache
from xml.etree import ElementTree as ET

STATE_LIMIT = 2048
SVG_NS = 'http://www.w3.org/2000/svg'
ET.register_namespace('', SVG_NS)


class Network:
    def __init__(self, path):
        net = ET.parse(path).find('net')
        self.places = {p.attrib['id']: p for p in net.findall('page/place')}
        self.labels = {}
        for transition in net.findall('page/transition'):
            tool = transition.find('toolspecific')
            self.labels[transition.attrib['id']] = (None if tool is not None and
                tool.get('activity') == '$invisible$' else transition.findtext('name/text'))
        self.initial = frozenset((key, int(place.findtext('initialMarking/text')))
            for key, place in self.places.items() if place.find('initialMarking/text') is not None)
        self.final = frozenset((place.get('idref'), int(place.findtext('text')))
            for place in net.findall('finalmarkings/marking/place'))
        self.arcs = [(arc.get('source'), arc.get('target'), int(arc.findtext('inscription/text', default='1')))
                     for arc in net.findall('page/arc')]
        self.required, self.produced = defaultdict(Counter), defaultdict(Counter)
        for source, target, weight in self.arcs:
            if source in self.places:
                self.required[target][source] = weight
            else:
                self.produced[source][target] = weight
        self.node_ids = {key: f'n{i}' for i, key in enumerate(sorted(set(self.places) | set(self.labels)))}

    @lru_cache(maxsize=4096)
    def outgoing(self, state):
        marking = Counter(dict(state))
        return tuple((key, frozenset((marking - self.required[key] + self.produced[key]).items()))
                     for key in sorted(self.labels) if self.required[key] <= marking)

    def closure(self, states):
        seen, pending = set(states), list(states)
        while pending:
            for key, target in self.outgoing(pending.pop()):
                if self.labels[key] is None and target not in seen:
                    seen.add(target)
                    if len(seen) > STATE_LIMIT:
                        return None
                    pending.append(target)
        return seen

    def replay(self, sequence):
        states, rows = self.closure({self.initial}), []
        for label in sequence:
            if states is None or not states:
                rows.append(dict(status='unknown' if states is None else 'after', nodes=[], available=[]))
                continue
            following = [(key, target) for state in states for key, target in self.outgoing(state)
                         if self.labels[key] is not None]
            matching = {key for key, _ in following if self.labels[key] == label}
            available = sorted({self.labels[key] for key, _ in following})
            all_matching = {key for key, value in self.labels.items() if value == label}
            status = 'match' if matching else 'blocked' if all_matching else 'unseen'
            rows.append(dict(status=status, nodes=sorted(self.node_ids[k] for k in matching or all_matching),
                             available=available))
            targets = {target for key, target in following if key in matching}
            states = None if len(targets) > STATE_LIMIT else self.closure(targets)
        end = 'unknown' if states is None else 'accept' if self.final in states else 'reject'
        return dict(steps=rows, end=end)

    def draw(self, output, namespace, *, label_text=None):
        source = self._dot(self.places, self.labels, self.arcs, label_text=label_text)
        xml = self._svg(namespace, self._graphviz(source))
        output.write_text(xml + '\n', encoding='utf-8')
        return xml

    def transition_diagrams(self, nodes):
        if not nodes:
            return {}
        transitions = {self.node_ids[key]: key for key in self.labels}
        sources = []
        for node in nodes:
            transition = transitions[node]
            arcs = [arc for arc in self.arcs if transition in arc[:2]]
            places = [place for place in self.places
                      if place in self.required[transition] or place in self.produced[transition]]
            sources.append(self._dot(places, [transition], arcs, wrap_labels=True))
        diagrams = re.findall(rb'<svg\b.*?</svg>', self._graphviz('\n'.join(sources)), re.DOTALL)
        return {node: self._svg(node, svg) for node, svg in zip(nodes, diagrams, strict=True)}

    def _dot(self, places, transitions, arcs, wrap_labels=False, label_text=None):
        rows = ['digraph {', 'graph [rankdir=LR, pad=0.15, nodesep=0.22, ranksep=0.25];',
                'node [fontname="Arial",fontsize=15,color="#4b5c68"];',
                'edge [color="#5c6974",arrowsize=0.58];']
        initial, final = dict(self.initial), dict(self.final)
        for key in places:
            shape = 'doublecircle' if key in final else 'circle'
            label = '●' if initial.get(key, 0) == 1 else str(initial[key]) if key in initial else ''
            rows.append(f'{self.node_ids[key]} [shape={shape},width=0.29,fixedsize=true,label={json.dumps(label, ensure_ascii=False)}];')
        for key in transitions:
            label = self.labels[key]
            if label is None:
                style = 'label="",style=filled,fillcolor="#68747d",width=0.10,height=0.23,fixedsize=true'
            else:
                text = (label_text(label) if label_text else label.replace(' [service_group', '\n[сервис ')
                        .replace('!=other', '≠ other').replace('=other', '= other'))
                if wrap_labels:
                    text = text.replace(' [', '\n[')
                style = f'label={json.dumps(text, ensure_ascii=False)},style="rounded,filled",fillcolor="#fff",margin=0.08'
            rows.append(f'{self.node_ids[key]} [shape=box,{style}];')
        for source, target, weight in arcs:
            annotation = f' [label="{weight}"]' if weight != 1 else ''
            rows.append(f'{self.node_ids[source]} -> {self.node_ids[target]}{annotation};')
        rows.append('}')
        return '\n'.join(rows)

    @staticmethod
    def _graphviz(source):
        result = subprocess.run(['dot', '-Tsvg'], input=source.encode(), capture_output=True, check=True)
        return result.stdout

    @staticmethod
    def _svg(namespace, source):
        svg = ET.fromstring(source)
        svg.set('role', 'img')
        svg.set('aria-label', f'Схема сети Петри {namespace}')
        for group in svg.findall(f'.//{{{SVG_NS}}}g'):
            group.set('id', f'{namespace}-{group.get("id")}')
            if group.get('class') == 'node':
                group.set('data-node', group.findtext(f'{{{SVG_NS}}}title'))
        return ET.tostring(svg, encoding='unicode')
