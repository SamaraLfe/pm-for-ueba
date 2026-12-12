"""Сборка отчёта и повторный расчёт по двум неделям DARPA 1998."""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
ARCHIVES = (
    (
        "truth-week1.tar.gz",
        "Truth_Week_1.llist.tar.gz",
        "09af541a0030ca651622b420cc5ec508f5f9f30d864f64105041d30085902ba3",
    ),
    (
        "truth-week2.tar.gz",
        "Truth_Week_2.llist.tar.gz",
        "b03a15658e752de619a1e9fe2226a223485a13e4bd3bddd9c5fef0224a6688f3",
    ),
)


def calculate(data, results):
    from experiment import good_coverage, good_coverage_context, iv_evaluation, metric_comparison
    from experiment.balanced import run_balanced
    from experiment.extended_evaluation import ablation, compare_search, geometry

    with TemporaryDirectory(dir=ROOT) as folder:
        selection = Path(folder)
        good_coverage.run(data, selection)
        good_coverage_context.run(data, selection)
        run_balanced(data, results / "balanced", selection)
    metrics = results / "metrics" / "comparison.json"
    metric_comparison.run(data, metrics)
    directory = results / "extended"
    ablation(data, directory / "ablation.json", metrics)
    for seconds, service in ((60, False), (300, False), (600, False), (300, True)):
        geometry(data, directory / f"traces-{seconds}-{int(service)}.json", seconds, service)
    compare_search(data, directory / "search.json")
    iv_evaluation.run(data, results / "feature_importance" / "comparison.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--recompute", action="store_true", help="Повторить расчёт по исходным архивам."
    )
    mode.add_argument(
        "--feature-importance", action="store_true", help="Пересчитать сравнение WoE и IV."
    )
    args = parser.parse_args()
    if args.recompute or args.feature_importance:
        if os.environ.get("PYTHONHASHSEED") != "0":
            env = dict(os.environ, PYTHONHASHSEED="0", TQDM_DISABLE="1", PYTHONIOENCODING="utf-8")
            flag = "--recompute" if args.recompute else "--feature-importance"
            subprocess.run(
                [sys.executable, "-B", str(Path(__file__).resolve()), flag], env=env, check=True
            )
            return
        if args.recompute and not shutil.which("dot"):
            parser.error("Установите Graphviz и добавьте dot в PATH.")
        for name, original, digest in ARCHIVES:
            if not (ROOT / "data" / name).is_file():
                parser.error(
                    f"Сохраните https://archive.ll.mit.edu/ideval/data/1998/{original} в data/{name}"
                )
            if hashlib.sha256((ROOT / "data" / name).read_bytes()).hexdigest() != digest:
                parser.error(f"Ошибка проверки SHA-256 для {name}")
        if args.recompute:
            calculate(ROOT / "data", ROOT / "results")
        else:
            from experiment.iv_evaluation import run

            run(ROOT / "data", ROOT / "results" / "feature_importance" / "comparison.json")
    from experiment.report import build

    build(ROOT, redraw=args.recompute)
    print(ROOT / "report.html")


if __name__ == "__main__":
    main()
