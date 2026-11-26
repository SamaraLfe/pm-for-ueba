"""Сверка разбиения и показателей четырёх сетей с решениями по трассам."""

import gzip
import hashlib
import json
from collections import Counter

from run import ROOT, RESULTS
from experiment.data import baseline_file


def verify():
    with gzip.open(RESULTS, "rt", encoding="utf-8") as file:
        data = json.load(file)
    for name, digest in data["audit"]["sha256"].items():
        assert hashlib.sha256(baseline_file(name)).hexdigest() == digest, name
    windows = data["windows"]
    assert (
        len(windows)
        == len({row["id"] for row in windows})
        == data["audit"]["splits"]["test"]["cases"]
    )
    assert len(data["stats"]) == 4
    for model, result in data["stats"].items():
        counts = Counter()
        for row in windows:
            actual = bool(row["phases"])
            score, alarm, *_ = row["models"][model]
            assert alarm == (score > result["cutoff"] + 1e-12)
            counts[("T" if actual == alarm else "F") + ("P" if alarm else "N")] += 1
        for key in ("TP", "FP", "TN", "FN"):
            assert counts[key] == result["splits"]["test"][key], (model, key)
    html = (ROOT / "report.html").read_text(encoding="utf-8")
    payload = html.split('<script id="experiment" type="application/json">')[1].split("</script>")[
        0
    ]
    assert json.loads(payload) == data
    print(f"Проверены четыре сети и {len(windows)} тестовых трасс.")


if __name__ == "__main__":
    verify()
