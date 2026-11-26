"""Build the experiment report or render the results already embedded in it."""

import argparse
import sys
from pathlib import Path

sys.dont_write_bytecode = True

from experiment.report import draw_networks, read_results, render

ROOT = Path(__file__).resolve().parent


def run_experiment(output):
    from experiment.data import prepare
    from experiment.detection import diagnostic_windows, fit_and_evaluate
    from experiment.explanation import explain

    dataset = prepare()
    networks, outcomes, statistics, reference = fit_and_evaluate(dataset)
    previous = read_results(output) if output.exists() else {}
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
    same_inputs = (
        previous.get("step_value") == results["step_value"]
        and previous.get("audit") == dataset.audit
        and previous.get("support") == dataset.support
    )
    if same_inputs and "replicates" in previous:
        results["replicates"] = previous["replicates"]
    results["explanations"] = explain(dataset, networks, outcomes, statistics)
    render(output, results)
    print(f"{len(results['windows'])} test windows, {len(results['explanations']['rows'])} explanations")


def add_repeats(output):
    from experiment.data import prepare
    from experiment.detection import repeat_discovery

    results = read_results(output)
    dataset = prepare()
    if results["audit"] != dataset.audit or results["support"] != dataset.support:
        raise ValueError("Повторные запуски требуют тех же данных и границ признаков.")
    results["replicates"] = repeat_discovery(dataset)
    render(output, results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--render", action="store_true", help="Render the results saved in --output.")
    mode.add_argument("--repeats", action="store_true", help="Add repeat runs to the report in --output.")
    parser.add_argument("--output", type=Path, default=ROOT / "report.html", help="Path to the HTML file.")
    arguments = parser.parse_args()
    output = arguments.output.resolve()
    if arguments.render:
        render(output, read_results(output))
    elif arguments.repeats:
        add_repeats(output)
    else:
        run_experiment(output)
    print(output)


if __name__ == "__main__":
    main()
