"""Assemble the standalone HTML report from results and presentation files."""

import base64
import json
import re
import shutil
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "report"
DATA_SCRIPT = re.compile(r'<script id="experiment" type="application/json">(.*?)</script>', re.S)
SCRIPT_FILES = ("common.js", "results.js", "explanations.js", "interactions.js")


def read_results(path):
    html = path.read_text(encoding="utf-8")
    match = DATA_SCRIPT.search(html)
    if match is None:
        raise ValueError(f"В отчёте нет данных эксперимента: {path}")
    return json.loads(match.group(1))


def draw_networks(networks):
    from pm4py.visualization.petri_net import visualizer

    if not shutil.which("dot"):
        raise RuntimeError("Для построения схем требуется Graphviz (dot в PATH).")
    images = {}
    for name, network in networks.items():
        diagram = visualizer.apply(*network, parameters={"rankdir": "LR"}).pipe(format="svg")
        images[name] = "data:image/svg+xml;base64," + base64.b64encode(diagram).decode("ascii")
    return images


def render(path, results):
    template = Template((SOURCE / "template.html").read_text(encoding="utf-8"))
    data = json.dumps(results, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    script = "\n\n".join((SOURCE / name).read_text(encoding="utf-8") for name in SCRIPT_FILES)
    html = template.substitute(
        data=data.replace("<", "\\u003c"),
        style=(SOURCE / "style.css").read_text(encoding="utf-8"),
        script=script,
    )
    temporary = path.with_suffix(".html.tmp")
    temporary.write_text(html, encoding="utf-8")
    temporary.replace(path)
