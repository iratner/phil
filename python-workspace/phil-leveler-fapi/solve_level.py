#!/usr/bin/env python3
"""CLI script — find the minimum number of moves to solve a Phil level.

Usage
-----
Single JSON file with "floor" and "top" keys:
    python solve_level.py --level level.json

Separate files for each layer:
    python solve_level.py --floor floor.json --top top.json

Optional flags:
    --max-depth N           BFS depth limit (default: 20)

Output
------
Prints a JSON object to stdout:
    {
      "solvable": true,
      "min_moves": 3,
      "moves": [
        {"block_row": 2, "block_col": 4, "direction": "left"},
        ...
      ]
    }

Cell values must match the BlockType enum strings defined in
app/models/level.py.  Valid floor values: "empty", "static", "hole",
"quicksand", "ice_floor".  Valid top values: "empty", "static", "phil",
"goal", "move_one", "ice", "bumper", "spike".

The level is checked first.  If it isn't well formed, the problems are printed to
stderr as JSON; run validate_level.py for the full report.

Example level.json
------------------
{
  "floor": [
    ["empty", "empty", "empty"],
    ["empty", "hole",  "empty"],
    ["empty", "empty", "empty"]
  ],
  "top": [
    ["phil",     "empty",    "empty"],
    ["move_one", "empty",    "empty"],
    ["empty",    "empty",    "goal"]
  ]
}
"""

import argparse
import json
import sys

# Allow running from the repo root without installing the package.
import os
sys.path.insert(0, os.path.dirname(__file__))

from app.models.level import BlockSpec
from app.solver.solver import UnsupportedBlockError, solve
from app.validator.validator import check_form


def _parse_grid(raw: list[list]) -> list[list]:
    """Turn a valid grid's object cells into BlockSpecs.  Names stay as they are."""
    return [
        [BlockSpec(**cell) if isinstance(cell, dict) else cell for cell in row]
        for row in raw
    ]


def main() -> None:
    """Entry point — parse arguments, run solver, print JSON result."""
    parser = argparse.ArgumentParser(
        description="Find the minimum moves to solve a Phil level.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--level",
        metavar="FILE",
        help='JSON file with "floor" and "top" keys.',
    )
    parser.add_argument(
        "--floor",
        metavar="FILE",
        help="JSON file containing the floor (bottom layer) 2-D array.",
    )
    parser.add_argument(
        "--top",
        metavar="FILE",
        help="JSON file containing the top-layer 2-D array.",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=20,
        metavar="N",
        help="BFS depth limit in player moves (default: 20).",
    )

    args = parser.parse_args()

    # --- Load raw grids ---

    if args.level:
        with open(args.level) as f:
            level = json.load(f)
    elif args.floor and args.top:
        with open(args.floor) as f:
            floor = json.load(f)
        with open(args.top) as f:
            top = json.load(f)
        level = {"floor": floor, "top": top}
    else:
        parser.error("Provide --level OR both --floor and --top.")
        return  # unreachable; satisfies type checkers

    # --- Validate ---

    problems = check_form(level)
    if problems:
        errors = [problem.model_dump(exclude_none=True) for problem in problems]
        print(json.dumps({"errors": errors}, indent=2), file=sys.stderr)
        sys.exit(1)

    # --- Solve ---

    try:
        result = solve(
            floor_grid=_parse_grid(level["floor"]),
            top_grid=_parse_grid(level["top"]),
            max_depth=args.max_depth,
        )
    except UnsupportedBlockError as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
