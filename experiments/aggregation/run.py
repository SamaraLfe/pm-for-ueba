"""Сравнение трёх способов группировки событий DARPA 2000."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from experiment.report import build_report

ROOT = Path(__file__).resolve().parent
STAGES = (
    "read_data",
    "aggregate",
    "tune_inductive",
    "train_models",
    "controls",
    "model_quality",
    "explain",
    "plot_results",
)


def check_inputs():
    """Проверяем все файлы до перезаписи журнала."""
    data = ROOT / "data"
    for row in json.loads((data / "manifest.json").read_text("utf-8")):
        path = data / "raw" / row["file"]
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise SystemExit(f"Проверьте исходные данные в {path}. Источник {row['url']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--recompute", action="store_true", help="Заново подготовить журнал и обучить сети"
    )
    args = parser.parse_args()
    if args.recompute:
        check_inputs()
        if not shutil.which("dot"):
            parser.error("Установите Graphviz и добавьте dot в PATH.")
        env = dict(
            os.environ, PYTHONIOENCODING="utf-8", PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1"
        )
        for stage in STAGES:
            print(f"Этап {stage}", flush=True)
            subprocess.run(
                [sys.executable, "-m", f"experiment.{stage}"], cwd=ROOT, env=env, check=True
            )
    build_report()


if __name__ == "__main__":
    main()
