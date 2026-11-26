"""Уточнение меток сетевых обменов на пятиминутных трассах."""

import argparse
import gzip
import json
import shutil
from pathlib import Path

from experiment.report import draw_networks, render

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results/analysis.json.gz"


def run_experiment():
    from experiment.data import prepare
    from experiment.detection import diagnostic_windows, fit_and_evaluate
    from experiment.explanation import explain

    dataset = prepare()
    networks, outcomes, statistics, reference = fit_and_evaluate(dataset)
    results = {
        "audit": dataset.audit,
        "step_value": "maximum",
        "reference": reference,
        "scopes": dataset.scopes,
        "support": dataset.support,
        "budgets": dataset.budgets,
        "stats": statistics,
        "windows": diagnostic_windows(dataset, outcomes),
        "calibration": {
            name: [[case.key, rows[case.key]["score"]] for case in dataset.cases["calibration"]]
            for name, rows in outcomes.items()
        },
        "images": draw_networks(networks),
    }

    results["explanations"] = explain(dataset, networks, outcomes, statistics)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--recompute", action="store_true", help="Заново обучить сети и проверить решения"
    )
    if parser.parse_args().recompute:
        if not shutil.which("dot"):
            parser.error("Установите Graphviz и добавьте dot в PATH.")
        results = run_experiment()
        raw = json.dumps(results, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        RESULTS.parent.mkdir(exist_ok=True)
        RESULTS.write_bytes(gzip.compress(raw.encode(), mtime=0))
    with gzip.open(RESULTS, "rt", encoding="utf-8") as stream:
        render(ROOT / "report.html", json.load(stream))
    print(ROOT / "report.html")


if __name__ == "__main__":
    main()
