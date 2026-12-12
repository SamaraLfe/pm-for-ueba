"""Сборка отчёта из измерений, сетей Петри и примеров трасс."""

import json
import os
import re
from pathlib import Path
from urllib.parse import quote

from .explanation import Network
from .source_listings import source_file, stage_code

SOURCE = Path(__file__).resolve().parents[1] / "report"


def relative_link(path, output):
    return quote(Path(os.path.relpath(path, output.parent)).as_posix(), safe="/")


def build(root, *, redraw=False):
    directory = root / "results"
    output = root / "report.html"
    payload = dict(diagrams={}, links={})
    diagrams, links = payload["diagrams"], payload["links"]
    balanced_dir = directory / "balanced"
    if not (balanced_dir / "balanced.json").is_file():
        raise FileNotFoundError("Нет результатов основной модели")
    from .balanced import label_conditions
    from .data import LITERATURE_FEATURES

    balanced = json.loads((balanced_dir / "balanced.json").read_text(encoding="utf-8"))
    labels = label_conditions(balanced["trees"])
    balanced["label_conditions"] = labels
    balanced["features"] = LITERATURE_FEATURES
    names = ["balanced_good"]
    if balanced["test"]["bad_size"]:
        names.append("balanced_bad")
    names.extend("balanced_bad_" + family for family in balanced["test"]["family_networks"])
    paired = {name: Network(balanced_dir / f"{name}.pnml") for name in names}
    for name in names:
        svg = balanced_dir / f"{name}.svg"
        if redraw or not svg.exists():
            paired[name].draw(
                svg, name, label_text=lambda label: "\n".join(labels.get(label, [label]))
            )
        diagrams[name] = svg.read_text(encoding="utf-8").strip()
        for ext in ("svg", "pnml"):
            links[f"{name}.{ext}"] = relative_link(balanced_dir / f"{name}.{ext}", output)
    for example in balanced["test"]["examples"]:
        example["good_replay"] = paired["balanced_good"].replay(example["sequence"])
        if example["hits"] and "balanced_bad" in paired:
            example["bad_replays"] = {
                name.removeprefix("balanced_"): [
                    network.replay(example["sequence"][start:end])
                    for start, end, _ in example["hits"]
                ]
                for name, network in paired.items()
                if name.startswith("balanced_bad")
            }
    for name in ("balanced.json", "balanced_test.csv.gz"):
        links[name] = relative_link(balanced_dir / name, output)
    payload["balanced"] = balanced
    metric_path = directory / "metrics" / "comparison.json"
    payload["metric_comparison"] = json.loads(metric_path.read_text(encoding="utf-8"))
    links["metrics-comparison.json"] = relative_link(metric_path, output)
    iv_path = directory / "feature_importance" / "comparison.json"
    payload["feature_importance"] = json.loads(iv_path.read_text(encoding="utf-8"))
    links["feature-importance.json"] = relative_link(iv_path, output)
    extended_dir = directory / "extended"
    names = ("ablation", "traces-60-0", "traces-300-0", "traces-600-0", "traces-300-1", "search")
    paths = {name: extended_dir / f"{name}.json" for name in names}
    payload["extended"] = {
        name: json.loads(path.read_text(encoding="utf-8")) for name, path in paths.items()
    }
    links.update(
        {f"extended-{name}.json": relative_link(path, output) for name, path in paths.items()}
    )
    render_diagnostic(output, payload)


def render_diagnostic(path, payload):
    source_file.cache_clear()
    chapters = {
        "DATA": ("Подготовка трасс и разбиение", "experiment/pipeline.py", ("load_partitions",)),
        "BAD": (
            "Отбор фрагментов и обучение BadPN",
            "experiment/diagnostic.py",
            ("rank_patterns", "fit_bad_after_good", "pair_metrics"),
        ),
        "TEST": (
            "Расчёт метрик и выбор тестовых примеров",
            "experiment/diagnostic.py",
            ("evaluate",),
        ),
        "REPLAY": (
            "Пошаговое воспроизведение по сети Петри",
            "experiment/explanation.py",
            ("Network.replay",),
        ),
        "BALANCED": (
            "Выбор GoodPN и построение BadPN",
            "experiment/balanced.py",
            ("run_balanced",),
        ),
        "TREES": (
            "Расчёт прироста Джини и кодирование шагов",
            "experiment/good_coverage.py",
            ("learn_trees", "encode"),
        ),
        "METRICS": (
            "Ранжирование меток и последовательный отбор расщеплений",
            "experiment/metric_comparison.py",
            ("rank_events", "run"),
        ),
        "IV": ("Расчёт WoE и IV со сглаживанием", "experiment/feature_scores.py", ("woe_iv",)),
        "EXTENDED": (
            "Контрольный эксперимент, исключение типов и проверка локализации",
            "experiment/extended_evaluation.py",
            ("localized", "ablation", "geometry", "compare_search"),
        ),
    }
    scripts = ["common.js", "balanced.js", "metric_comparison.js", "extended.js"]
    scripts.append("feature_importance.js")
    replacements = {
        "STYLE": (SOURCE / "style.css").read_text(encoding="utf-8"),
        "SCRIPT": "\n".join((SOURCE / name).read_text(encoding="utf-8") for name in scripts),
        "DATA_JSON": json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace(
            "<", "\\u003c"
        ),
        **{
            f"{key}_SOURCE": stage_code(*listing, path.resolve())
            for key, listing in chapters.items()
        },
    }
    template = (SOURCE / "template.html").read_text(encoding="utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        re.sub(r"@@([A-Z_]+)@@", lambda m: replacements[m[1]], template),
        encoding="utf-8",
        newline="\n",
    )
