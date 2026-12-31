"""Checks that a Phil level is well formed, before the solver or the game uses it.

:func:`validate_level` takes the raw JSON value, so it can describe anything that
is wrong with it.  It reports every problem it finds rather than stopping at the
first.

It doesn't check whether the level can be won; that is the solver's job.
"""

import json
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from app.models.level import BlockSpec, BlockType

MAX_COLUMNS = 8
MAX_ROWS = 24

LayerName = Literal["floor", "top"]

LAYER_TYPES: dict[LayerName, frozenset[BlockType]] = {
    "floor": frozenset(
        {
            BlockType.EMPTY,
            BlockType.STATIC,
            BlockType.HOLE,
            BlockType.QUICKSAND,
            BlockType.ICE_FLOOR,
            BlockType.SPIKE_FLOOR,
        }
    ),
    "top": frozenset(
        {
            BlockType.EMPTY,
            BlockType.STATIC,
            BlockType.PHIL,
            BlockType.GOAL,
            BlockType.MOVE_ONE,
            BlockType.ICE,
            BlockType.BUMPER,
            BlockType.SPREAD,
            BlockType.SPIKE,
        }
    ),
}


class ProblemCode(str, Enum):
    """What kind of problem was found.  Stable, so callers can match on it."""

    INVALID_JSON = "invalid_json"
    NOT_AN_OBJECT = "not_an_object"
    INVALID_GRID = "invalid_grid"
    UNEVEN_ROW = "uneven_row"
    TOO_MANY_COLUMNS = "too_many_columns"
    TOO_MANY_ROWS = "too_many_rows"
    SIZE_MISMATCH = "size_mismatch"
    INVALID_CELL = "invalid_cell"
    UNKNOWN_BLOCK = "unknown_block"
    WRONG_LAYER = "wrong_layer"
    INVALID_SETTING = "invalid_setting"
    MISSING_PHIL = "missing_phil"
    MULTIPLE_PHILS = "multiple_phils"
    MISSING_GOAL = "missing_goal"
    MULTIPLE_GOALS = "multiple_goals"


class Problem(BaseModel):
    """One thing wrong with a level.  Rows and columns count from 0."""

    code: ProblemCode
    message: str = Field(description="The problem in plain words.")
    layer: LayerName | None = None
    row: int | None = None
    col: int | None = None


class ValidationResult(BaseModel):
    valid: bool
    errors: list[Problem]


def validate_text(text: str, draft: bool = False) -> ValidationResult:
    """Validate a level given as JSON text.  See :func:`validate_level`."""
    try:
        level = json.loads(text)
    except json.JSONDecodeError as error:
        problem = Problem(
            code=ProblemCode.INVALID_JSON,
            message=f"Invalid JSON on line {error.lineno}: {error.msg}.",
        )
        return ValidationResult(valid=False, errors=[problem])
    return validate_level(level, draft)


def validate_level(level: Any, draft: bool = False) -> ValidationResult:
    """Check that a level is well formed.

    Args:
        level: The parsed JSON: an object with "floor" and "top" grids.
        draft: Allow Phil or the goal to be missing.
    """
    errors = check_form(level, draft)
    return ValidationResult(valid=not errors, errors=errors)


def check_form(level: Any, draft: bool = False) -> list[Problem]:
    """Return every problem with the level's form.  See :func:`validate_level`."""
    if not isinstance(level, dict):
        return [
            Problem(
                code=ProblemCode.NOT_AN_OBJECT,
                message="The level must be an object with 'floor' and 'top' grids.",
            )
        ]

    errors: list[Problem] = []
    floor = _check_grid(level, "floor", errors)
    top = _check_grid(level, "top", errors)
    if floor is not None and top is not None:
        floor_size, top_size = (len(floor), len(floor[0])), (len(top), len(top[0]))
        if floor_size != top_size:
            errors.append(
                Problem(
                    code=ProblemCode.SIZE_MISMATCH,
                    message=f"'floor' is {floor_size[0]} rows by {floor_size[1]} columns "
                    f"but 'top' is {top_size[0]} by {top_size[1]}.",
                )
            )
    if top is not None:
        _check_count(
            top,
            BlockType.PHIL,
            "Phil",
            ProblemCode.MISSING_PHIL,
            ProblemCode.MULTIPLE_PHILS,
            draft,
            errors,
        )
        _check_count(
            top,
            BlockType.GOAL,
            "goal",
            ProblemCode.MISSING_GOAL,
            ProblemCode.MULTIPLE_GOALS,
            draft,
            errors,
        )
    return errors


def _check_grid(
    level: dict, layer: LayerName, errors: list[Problem]
) -> list[list[Any]] | None:
    """Check one grid's shape and cells.  Returns None if it isn't a grid at all."""
    grid = level.get(layer)
    if (
        not isinstance(grid, list)
        or not grid
        or not all(isinstance(row, list) for row in grid)
        or not grid[0]
    ):
        errors.append(
            Problem(
                code=ProblemCode.INVALID_GRID,
                message=f"'{layer}' must be a list of rows, each a list of cells.",
                layer=layer,
            )
        )
        return None

    columns = len(grid[0])
    if columns > MAX_COLUMNS:
        errors.append(
            Problem(
                code=ProblemCode.TOO_MANY_COLUMNS,
                message=f"'{layer}' has {columns} columns, but the most allowed is "
                f"{MAX_COLUMNS}.",
                layer=layer,
            )
        )
    if len(grid) > MAX_ROWS:
        errors.append(
            Problem(
                code=ProblemCode.TOO_MANY_ROWS,
                message=f"'{layer}' has {len(grid)} rows, but the most allowed is "
                f"{MAX_ROWS}.",
                layer=layer,
            )
        )
    for r, row in enumerate(grid):
        if len(row) != columns:
            errors.append(
                Problem(
                    code=ProblemCode.UNEVEN_ROW,
                    message=f"'{layer}' row {r} has {len(row)} cells, but row 0 has "
                    f"{columns}.",
                    layer=layer,
                    row=r,
                )
            )
        for c, cell in enumerate(row):
            _check_cell(cell, layer, r, c, errors)
    return grid


def _check_cell(
    cell: Any, layer: LayerName, row: int, col: int, errors: list[Problem]
) -> None:
    def report(code: ProblemCode, message: str) -> None:
        errors.append(
            Problem(
                code=code,
                message=f"'{layer}' row {row}, column {col}: {message}",
                layer=layer,
                row=row,
                col=col,
            )
        )

    name = _block_name(cell)
    if name is None:
        report(
            ProblemCode.INVALID_CELL,
            "expected a block name or an object with a 'type'.",
        )
        return
    try:
        block_type = BlockType(name)
    except ValueError:
        report(ProblemCode.UNKNOWN_BLOCK, f"unknown block '{name}'.")
        return
    if block_type not in LAYER_TYPES[layer]:
        other = "top" if layer == "floor" else "floor"
        report(ProblemCode.WRONG_LAYER, f"'{name}' can only go in '{other}'.")

    if isinstance(cell, dict):
        for key in cell.keys() - BlockSpec.model_fields.keys():
            report(ProblemCode.INVALID_SETTING, f"unknown setting '{key}'.")
        try:
            # Strict, so that "yes" isn't taken for true.  Only JSON input can be
            # strict and still turn names into enum members.
            BlockSpec.model_validate_json(json.dumps(cell), strict=True)
        except ValidationError as error:
            for detail in error.errors():
                setting = ".".join(str(part) for part in detail["loc"])
                report(ProblemCode.INVALID_SETTING, f"'{setting}': {detail['msg']}.")


def _check_count(
    top: list[list[Any]],
    block_type: BlockType,
    label: str,
    missing: ProblemCode,
    multiple: ProblemCode,
    draft: bool,
    errors: list[Problem],
) -> None:
    """Report a missing block, or each one after the first."""
    found = [
        (r, c)
        for r, row in enumerate(top)
        for c, cell in enumerate(row)
        if _block_name(cell) == block_type.value
    ]
    if not found and not draft:
        errors.append(
            Problem(code=missing, message=f"The level has no {label}.", layer="top")
        )
    for r, c in found[1:]:
        errors.append(
            Problem(
                code=multiple,
                message=f"Extra {label} at row {r}, column {c}: the first is at row "
                f"{found[0][0]}, column {found[0][1]}, and only one is allowed.",
                layer="top",
                row=r,
                col=c,
            )
        )


def _block_name(cell: Any) -> str | None:
    """Return the cell's block name, or None if it isn't written like a cell."""
    name = cell.get("type") if isinstance(cell, dict) else cell
    if isinstance(name, BlockType):
        return name.value
    return name if isinstance(name, str) else None
