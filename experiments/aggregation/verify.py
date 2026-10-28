"""Сверка решений шести моделей и разборов трасс с выгрузками."""

import csv
import json
from collections import Counter

from run import ROOT, check_inputs


def verify():
    check_inputs()
    results = ROOT / "results"
    summary = json.loads((results / "summary.json").read_text("utf-8"))
    assert len(summary) == 6
    for model in summary:
        path = results / model["rule"] / model["miner"] / "trace_diagnostics.csv"
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == len({row["case_id"] for row in rows})
        for split in ("train", "calibration", "test"):
            counts = Counter()
            for row in rows:
                if row["split"] != split:
                    continue
                actual = row["actual_attack"] == "True"
                alarm = row["predicted_attack"] == "True"
                assert alarm == (float(row["score"]) > float(row["threshold"]) + 1e-12), row[
                    "case_id"
                ]
                counts[("T" if actual == alarm else "F") + ("P" if alarm else "N")] += 1
            for key in ("TP", "FP", "TN", "FN"):
                assert counts[key] == model[split][key], (path, split, key)
    examples = json.loads((results / "explanations/summary.json").read_text("utf-8"))
    assert len(examples) == 6 and all(item["alignment_verified"] for item in examples)
    print("Проверены шесть моделей и шесть выравниваний.")


if __name__ == "__main__":
    verify()
