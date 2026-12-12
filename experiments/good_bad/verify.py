"""Сверка выводов отчёта с тестовой выгрузкой и исходными архивами."""

import csv
import gzip
import hashlib
import json
import re
from math import isclose, isfinite
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent


def verify():
    html = (ROOT / "report.html").read_text(encoding="utf-8")
    body, scripts = html.split('<script id="experiment-data" type="application/json">')
    payload = json.loads(scripts.split("</script>", 1)[0])
    data = payload["balanced"]
    source_dir = ROOT / "data"
    if any((source_dir / name).exists() for name in data["archives"]):
        for name, digest in data["archives"].items():
            assert hashlib.sha256((source_dir / name).read_bytes()).hexdigest() == digest, name
    for href in [*payload["links"].values(), *re.findall('href="([^"]+)"', body)]:
        if href.startswith("#"):
            assert f'id="{href[1:]}"' in body, href
        elif not href.startswith("https://"):
            assert (ROOT / unquote(href)).is_file(), href
    for key, svg in payload["diagrams"].items():
        ElementTree.fromstring(svg)
        ElementTree.parse(ROOT / payload["links"][key + ".pnml"])
    with gzip.open(
        ROOT / payload["links"]["balanced_test.csv.gz"], "rt", encoding="utf-8"
    ) as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == data["partitions"]["test"]["cases"]
    threshold = data["selected"]["validation"]["cutoff"]
    alarms = [row for row in rows if float(row["good_fitness"]) < threshold]
    matches = [row for row in alarms if json.loads(row["pattern_spans"])]
    for key, selected in [("good", alarms), ("pair", matches)]:
        expected = data["test"][key]
        episodes = {e for row in selected for e in row["incidents"].split("|") if e}
        assert len(episodes) == expected["episodes"]
        assert sum(not row["incidents"] for row in selected) == expected["FP"]
        assert len(selected) == expected["TP"] + expected["FP"]
        print(key, len(episodes), expected["FP"])
    for example in data["test"]["examples"]:
        assert abs(1 - example["fitness_detail"]["score"] - example["good_fitness"]) < 1e-10
        assert len(example["sequence"]) == len(example["step_incidents"])
    for group in [payload["metric_comparison"], *payload["extended"].values()]:
        assert group["archives"] == data["archives"]
    if "feature_importance" in payload:
        importance = payload["feature_importance"]
        assert importance["archives"] == data["archives"]
        assert importance["models"]["gini"]["trees"] == data["trees"]
        assert importance["models"]["gini"]["test"] == data["test"]["good"]
        for model in importance["models"].values():
            assert model["validation"]["FPR"] <= 0.05
            for part in ("validation", "test"):
                evidence = model[part + "_bad"]
                assert evidence["localized"] <= evidence["matched"] <= model[part]["episodes"]
        for features in importance["ranking"].values():
            assert len(features) == len(data["features"])
            assert all(a["iv"] >= b["iv"] for a, b in zip(features, features[1:]))
            for feature in features:
                categories = feature["categories"]
                assert all(isfinite(row["woe"]) and row["contribution"] >= 0 for row in categories)
                assert isclose(sum(row["attack_share"] for row in categories), 1)
                assert isclose(sum(row["background_share"] for row in categories), 1)
                assert isclose(sum(row["contribution"] for row in categories), feature["iv"])
        if "woe_selection" in importance:
            for label, root in importance["models"]["woe_gini"]["trees"].items():
                ranked = importance["woe_selection"].get(label, [])
                assert len(ranked) <= 5
                assert all(a["score"] >= b["score"] for a, b in zip(ranked, ranked[1:]))
                allowed = {row["feature"] for row in ranked}
                nodes = [root]
                while nodes:
                    node = nodes.pop()
                    if "feature" in node:
                        assert node["feature"] in allowed, (label, node["feature"])
                        nodes.extend((node["same"], node["other"]))
    print("Проверено трасс", len(rows), "и примеров", len(data["test"]["examples"]))


if __name__ == "__main__":
    verify()
