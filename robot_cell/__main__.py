"""Command line entry points for the dashboard and reproducible experiments."""

from argparse import ArgumentParser
import json
from pathlib import Path

from .dashboard import export_demo, serve
from .experiments import export_comparison, scenario_study
from .simulation import Config, compare


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    server = commands.add_parser("serve", help="open the interactive local dashboard")
    server.add_argument("--port", type=int, default=8000)
    server.add_argument("--open", action="store_true", help="launch the default web browser")
    study = commands.add_parser("experiments", help="run three scenarios over ten matched seeds")
    study.add_argument("--output", type=Path, default=Path("runs/experiments"))

    comparison = commands.add_parser("compare", help="simulate both policies and export CSV")
    comparison.add_argument("--config", type=Path)
    comparison.add_argument("--output", type=Path, default=Path("runs/nominal"))
    demo = commands.add_parser("demo", help="export a standalone HTML playback")
    demo.add_argument("--config", type=Path)
    demo.add_argument("--output", type=Path, default=Path("pick_and_place_demo.html"))

    args = parser.parse_args()
    try:
        if args.command == "serve":
            serve(args.port, args.open)
            return
        if args.command == "experiments":
            for row in scenario_study(args.output):
                print(f"{row['scenario']:7} {row['policy']:14} "
                      f"{row['throughput_per_min_mean']:.2f} parts/min")
            print(f"Study results written to {args.output}")
            return

        config = Config(**json.loads(args.config.read_text(encoding="utf-8"))) if args.config else Config()
        if args.command == "demo":
            export_demo(args.output, config)
            print(f"Open {args.output} in a browser.")
            return

        runs = compare(config)
        export_comparison(args.output, runs)
        for run in runs:
            result = run.metrics()
            print(f"{run.policy.value:14} {result['completed']:4} placed, "
                  f"{result['rejected']:4} rejected, {result['throughput_per_min']:.2f} parts/min")
        print(f"Comparison written to {args.output}")
    except (OSError, OverflowError, TypeError, ValueError) as error:
        parser.exit(2, f"Error: {error}\n")


if __name__ == "__main__":
    main()
