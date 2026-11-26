"""Сборка интерактивного отчёта со ссылками на исходный код."""

import ast
import base64
import json
import shutil
from html import escape
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "report"
SCRIPT_FILES = ("common.js", "results.js", "explanations.js", "interactions.js")


def listing(filename, functions):
    """Выводим в отчёт ровно те функции, которые определены в исходном файле."""
    lines = (ROOT / filename).read_text(encoding="utf-8").splitlines()
    nodes = {
        node.name: node
        for node in ast.parse("\n".join(lines)).body
        if isinstance(node, ast.FunctionDef)
    }
    fragments = []
    for name in functions.split():
        node = nodes[name]
        start = min([node.lineno] + [item.lineno for item in node.decorator_list])
        fragments.append("\n".join(lines[start - 1 : node.end_lineno]))
    code = escape("\n\n".join(fragments))
    return (
        f'<details class="source"><summary>Код · {escape(functions.replace(" ", ", "))}</summary>'
        f'<p><a href="{filename}">Открыть {filename}</a></p>'
        f'<pre tabindex="0"><code>{code}</code></pre></details>'
    )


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
        code_design=listing("run.py", "run_experiment"),
        code_data=listing("experiment/data.py", "load_cases collapse"),
        code_features=listing("experiment/data.py", "load_exchanges feature_support"),
        code_labels=listing("experiment/data.py", "step_values label_sequence"),
        code_net=listing("experiment/replay.py", "discover_model evaluate"),
        code_fit=listing("experiment/detection.py", "fit_and_evaluate"),
        code_metrics=listing(
            "experiment/detection.py",
            "curve at_budget paired_decisions omit_time_blocks model_statistics",
        ),
        code_prefix=listing("experiment/replay.py", "prefix_replayer"),
        code_location=listing("experiment/explanation.py", "location_metrics"),
        code_change=listing("experiment/explanation.py", "alternative_labels score_change_metrics"),
        code_example=listing("experiment/explanation.py", "explain_model compact_view"),
        code_summary=listing("experiment/explanation.py", "summarize"),
    )
    temporary = path.with_suffix(".html.tmp")
    temporary.write_text(html, encoding="utf-8", newline="\n")
    temporary.replace(path)
