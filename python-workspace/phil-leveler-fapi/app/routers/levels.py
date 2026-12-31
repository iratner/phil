from fastapi import APIRouter, Body
from typing import Any
from app.models.level import Level
from app.validator.validator import ValidationResult, validate_level

router = APIRouter(
    prefix="/levels",
    tags=["levels"],
    responses={404: {"description": "Not found"}},
)


@router.get("/")
async def get_levels():
    return {"levels": ["easy", "medium", "hard"]}


@router.get("/{level_id}")
async def get_level(level_id: str):
    return {"level_id": level_id, "details": "Level details here"}


@router.post("/validate")
def validate(level: Any = Body(), draft: bool = False) -> ValidationResult:
    """Report everything wrong with a level: an object with "floor" and "top" grids.

    An invalid level is a normal answer, not an HTTP error.  Set *draft* to allow
    Phil or the goal to be missing.
    """
    return validate_level(level, draft)


@router.post("/")
async def create_level(level: Level):
    return {"message": "Level created", "level": level}
