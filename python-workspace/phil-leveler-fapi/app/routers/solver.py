"""FastAPI router exposing the Phil level solver.

POST /solver/solve accepts a level (floor + top 2-D grids of BlockType values)
and returns the minimum number of player moves required to win, along with the
full move sequence.

See app/solver/solver.py for the full rule reference and algorithm details.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.models.level import Cell
from app.solver.solver import UnsupportedBlockError, solve
from app.validator.validator import check_form

router = APIRouter(prefix="/solver", tags=["solver"])


class LevelSolveRequest(BaseModel):
    """Input model for the solve endpoint.

    Both grids must have the same dimensions.  Each cell is either a BlockType
    string or a BlockSpec object (used to configure spike faces or a block's
    can_destroy_spike / is_destroyed_by_spike behaviour).  floor uses
    bottom-layer types (EMPTY, STATIC, HOLE, QUICKSAND, ICE_FLOOR, SPIKE_FLOOR)
    and top uses top-layer types (EMPTY, STATIC, PHIL, GOAL, MOVE_ONE, ICE,
    BUMPER, SPIKE).  The top grid must contain exactly one PHIL and one GOAL.

    Attributes:
        floor: 2-D array representing the bottom (floor) layer.
        top: 2-D array representing the top (block) layer.
        max_depth: Maximum player moves to explore before declaring unsolvable.
            Raise for complex levels; lower for faster timeouts on simpler ones.
    """

    floor: list[list[Cell]] = Field(
        description="2-D array of bottom-layer cells (BlockType string or BlockSpec)."
    )
    top: list[list[Cell]] = Field(
        description="2-D array of top-layer cells (BlockType string or BlockSpec). "
        "Must contain exactly one PHIL and one GOAL."
    )
    max_depth: int = Field(
        default=20,
        ge=1,
        le=100,
        description="Maximum player moves to explore (default 20).",
    )


class MoveResult(BaseModel):
    """A single player move in the solution sequence.

    Attributes:
        block_row: Row index of the block being pushed.
        block_col: Column index of the block being pushed.
        direction: Direction of the push: "up", "down", "left", or "right".
    """

    block_row: int
    block_col: int
    direction: str


class SolveResult(BaseModel):
    """Response from the solve endpoint.

    Attributes:
        solvable: True if a solution was found within max_depth moves.
        min_moves: Fewest player moves needed to win, or null if unsolvable.
        moves: Ordered list of moves that produce the shortest solution, or
            null if unsolvable.  Each move identifies the block and direction.
    """

    solvable: bool
    min_moves: Optional[int]
    moves: Optional[list[MoveResult]]


@router.post("/solve", response_model=SolveResult)
def solve_level(request: LevelSolveRequest) -> SolveResult:
    """Find the minimum number of player moves to win a Phil level.

    Accepts the level as two 2-D grids of BlockType values and runs BFS over
    all reachable game states up to *max_depth* player moves deep.  Returns
    the shortest move sequence that creates a walkable path from PHIL to GOAL.

    Returns HTTP 422 (Unprocessable Entity) if the level isn't well formed, with
    the validator's list of problems as the detail, or if it has a block the solver
    doesn't support.
    """
    problems = check_form(request.model_dump(include={"floor", "top"}))
    if problems:
        raise HTTPException(
            status_code=422, detail=[problem.model_dump() for problem in problems]
        )

    try:
        result = solve(
            floor_grid=request.floor,
            top_grid=request.top,
            max_depth=request.max_depth,
        )
    except UnsupportedBlockError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    if result["solvable"]:
        moves = [MoveResult(**m) for m in result["moves"]]
    else:
        moves = None

    return SolveResult(
        solvable=result["solvable"],
        min_moves=result["min_moves"],
        moves=moves,
    )
