"""CLI for generating ShopStream simulated failure scenarios:  python -m simlab <command>"""
from __future__ import annotations

import argparse
import sys

from .scenarios import SCENARIOS, build_scenario, generate_all


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="simlab", description="Simulated data-platform failure generator (separate from k8s-copilot)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="list available failure scenarios")

    gen = sub.add_parser("generate", help="generate evidence store(s) on disk")
    gen.add_argument("--out", default="examples/scenarios", help="output directory root")
    gen.add_argument("--scenario", help="generate only one named scenario")

    args = ap.parse_args(argv)
    if args.cmd == "list":
        for name, (desc, _) in SCENARIOS.items():
            print(f"{name}: {desc}")
        return 0

    if args.scenario:
        path = build_scenario(args.scenario, args.out)
        print(f"Generated {args.scenario} -> {path}")
    else:
        paths = generate_all(args.out)
        for p in paths:
            print(f"Generated {p.name} -> {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
