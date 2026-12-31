"""CLI script — check that a Phil level is well formed.

Usage
-----
    python validate_level.py level.json
    python validate_level.py level.json --draft    # Phil or the goal can be missing

Prints the result to stdout as JSON, and exits with 1 if the level is invalid:
    {
      "valid": false,
      "errors": [
        {"code": "missing_goal", "message": "The level has no goal.", "layer": "top"}
      ]
    }

See app/validator/validator.py for what is checked.
"""

import argparse
import sys
from pathlib import Path

from app.validator.validator import validate_text


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Check that a Phil level is well formed.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("level", type=Path, help='JSON file with "floor" and "top".')
    parser.add_argument(
        "--draft", action="store_true", help="Allow Phil or the goal to be missing."
    )
    args = parser.parse_args()
    result = validate_text(args.level.read_text(), draft=args.draft)
    print(result.model_dump_json(indent=2, exclude_none=True))
    sys.exit(0 if result.valid else 1)


if __name__ == "__main__":
    main()
