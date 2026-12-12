"""CSV export and matched-seed scenario comparisons."""

from dataclasses import asdict, replace
from pathlib import Path
from statistics import mean, stdev
import csv
import json

from .simulation import Config, Policy, Run, compare

SCENARIOS = {"light": 10.0, "nominal": 7.0, "heavy": 4.5}
SEEDS = range(42, 52)
EXPERIMENT_HORIZON = 360.0
EXPERIMENT_METRICS = (
    "throughput_per_min", "mean_wait_s", "mean_flow_s", "mean_cycle_s",
    "utilization_pct", "mean_queue", "completed", "rejected", "unfinished",
)


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def export_comparison(path: Path, runs: list[Run]) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "config.json").write_text(json.dumps(asdict(runs[0].config), indent=2) + "\n",
                                      encoding="utf-8")
    write_csv(path / "summary.csv", [run.metrics() for run in runs])
    write_csv(path / "events.csv", [
        {"policy": run.policy.value, **asdict(event)}
        for run in runs for event in run.events
    ])
    write_csv(path / "parts.csv", [
        {"policy": run.policy.value, **asdict(part), "status": part.status}
        for run in runs for part in run.parts
    ])


def scenario_study(path: Path) -> list[dict]:
    per_run = []
    aggregate = []
    deltas = []
    for scenario, interval in SCENARIOS.items():
        by_policy = {policy: [] for policy in Policy}
        for seed in SEEDS:
            config = replace(Config(), horizon=EXPERIMENT_HORIZON, arrival_interval=interval,
                             seed=seed)
            for run in compare(config):
                row = {"scenario": scenario, "seed": seed, "arrival_interval_s": interval,
                       **run.metrics()}
                by_policy[run.policy].append(row)
                per_run.append(row)

        for policy, runs in by_policy.items():
            row = {"scenario": scenario, "policy": policy.value, "replications": len(runs)}
            for metric in EXPERIMENT_METRICS:
                samples = [run[metric] for run in runs]
                row[f"{metric}_mean"] = mean(samples)
                row[f"{metric}_sd"] = stdev(samples)
            aggregate.append(row)

        baseline = by_policy[Policy.RETURN_HOME]
        alternative = by_policy[Policy.STAY_AT_PLACE]
        for metric in EXPERIMENT_METRICS:
            differences = [stay[metric] - home[metric] for home, stay in
                           zip(baseline, alternative, strict=True)]
            deltas.append({"scenario": scenario, "metric": metric,
                           "difference_mean": mean(differences),
                           "difference_sd": stdev(differences)})

    path.mkdir(parents=True, exist_ok=True)
    write_csv(path / "per_run.csv", per_run)
    write_csv(path / "aggregate.csv", aggregate)
    write_csv(path / "paired_differences.csv", deltas)
    return aggregate
