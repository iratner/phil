"""Pytest suite for app/validator and the places that use it."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.solver.solver import UnsupportedBlockError, solve
from app.validator.validator import validate_level, validate_text

PROJECT = Path(__file__).parent.parent
NAMES = {
    ".": "empty",
    "P": "phil",
    "G": "goal",
    "S": "move_one",
    "I": "ice",
    "B": "bumper",
    "X": "spread",
    "H": "hole",
    "F": "ice_floor",
}


def _grid(*rows):
    return [[NAMES[letter] for letter in row] for row in rows]


def _level(top, floor=None):
    return {
        "floor": _grid(*(floor or ["." * len(top[0])] * len(top))),
        "top": _grid(*top),
    }


def _problems(level, **kwargs):
    """The (code, layer, row, col) of each problem."""
    result = validate_level(level, **kwargs)
    assert result.valid == (not result.errors)
    return [(e.code.value, e.layer, e.row, e.col) for e in result.errors]


class TestForm:
    def test_valid(self):
        assert _problems(_level(["P.S", "BXG"], ["..H", "F.."])) == []

    @pytest.mark.parametrize("level", [None, [], "level", 5])
    def test_not_an_object(self, level):
        assert _problems(level) == [("not_an_object", None, None, None)]

    @pytest.mark.parametrize("grid", [None, "x", [], [[]], [["empty"], "x"]])
    def test_invalid_grid(self, grid):
        level = {"floor": grid, "top": _grid("PG")}
        assert _problems(level) == [("invalid_grid", "floor", None, None)]

    def test_missing_grid(self):
        assert _problems({"top": _grid("PG")}) == [
            ("invalid_grid", "floor", None, None)
        ]

    def test_uneven_row(self):
        level = {"floor": _grid("..", "."), "top": _grid("PG", "..")}
        assert _problems(level) == [("uneven_row", "floor", 1, None)]

    def test_size_mismatch(self):
        level = {"floor": _grid(".."), "top": _grid("PG.")}
        assert _problems(level) == [("size_mismatch", None, None, None)]

    def test_columns(self):
        assert _problems(_level(["P......G"])) == []
        codes = [p[:2] for p in _problems(_level(["P.......G"]))]
        assert codes == [("too_many_columns", "floor"), ("too_many_columns", "top")]

    def test_rows(self):
        assert _problems(_level(["PG"] + [".."] * 23)) == []
        codes = [p[:2] for p in _problems(_level(["PG"] + [".."] * 24))]
        assert codes == [("too_many_rows", "floor"), ("too_many_rows", "top")]

    @pytest.mark.parametrize("cell", [5, None, [], {}, {"type": 5}])
    def test_invalid_cell(self, cell):
        level = {"floor": [["empty", "empty", cell]], "top": _grid("PG.")}
        assert _problems(level) == [("invalid_cell", "floor", 0, 2)]

    def test_unknown_block(self):
        level = {"floor": _grid("..."), "top": [["phil", "lava", "goal"]]}
        assert _problems(level) == [("unknown_block", "top", 0, 1)]

    def test_wrong_layer(self):
        level = {"floor": _grid("..X"), "top": _grid("PGH")}
        assert _problems(level) == [
            ("wrong_layer", "floor", 0, 2),
            ("wrong_layer", "top", 0, 2),
        ]

    def test_settings(self):
        cell = {"type": "ice", "can_destroy_spike": False, "capacity": None}
        assert _problems({"floor": _grid("..."), "top": [["phil", cell, "goal"]]}) == []

    @pytest.mark.parametrize(
        "setting",
        [
            {"speed": 3},
            {"can_destroy_spike": "yes"},
            {"capacity": 0},
            {"spiked_faces": ["left"]},
        ],
    )
    def test_invalid_setting(self, setting):
        level = {
            "floor": _grid("..."),
            "top": [["phil", {"type": "ice", **setting}, "goal"]],
        }
        assert _problems(level) == [("invalid_setting", "top", 0, 1)]

    def test_reports_every_problem(self):
        level = {"floor": [["lava", "phil"]], "top": _grid("G.G")}
        assert [p[0] for p in _problems(level)] == [
            "unknown_block",
            "wrong_layer",
            "size_mismatch",
            "missing_phil",
            "multiple_goals",
        ]

    def test_invalid_json(self):
        result = validate_text('{\n"floor": [')
        assert not result.valid
        assert [e.code.value for e in result.errors] == ["invalid_json"]
        assert "line 2" in result.errors[0].message


class TestPhilAndGoal:
    def test_missing(self):
        assert _problems(_level(["..G"])) == [("missing_phil", "top", None, None)]
        assert _problems(_level(["P.."])) == [("missing_goal", "top", None, None)]

    def test_extra_ones_are_each_reported(self):
        assert _problems(_level(["PPG", "P.G"])) == [
            ("multiple_phils", "top", 0, 1),
            ("multiple_phils", "top", 1, 0),
            ("multiple_goals", "top", 1, 2),
        ]

    def test_counts_object_cells(self):
        level = {"floor": _grid("..."), "top": [["phil", {"type": "phil"}, "goal"]]}
        assert _problems(level) == [("multiple_phils", "top", 0, 1)]

    def test_draft_allows_none_but_not_two(self):
        assert _problems(_level(["..."]), draft=True) == []
        assert _problems(_level(["PP."]), draft=True) == [
            ("multiple_phils", "top", 0, 1)
        ]


class TestSolverRefusesSpread:
    def test_solve(self):
        level = _level(["PXG"])
        with pytest.raises(UnsupportedBlockError):
            solve(level["floor"], level["top"])


class TestApi:
    client = TestClient(app)

    def test_validate(self):
        response = self.client.post("/levels/validate", json=_level(["P.."]))
        assert response.status_code == 200
        assert response.json()["valid"] is False
        assert response.json()["errors"][0]["code"] == "missing_goal"

    def test_validate_draft(self):
        response = self.client.post("/levels/validate?draft=true", json=_level(["P.."]))
        assert response.json()["valid"] is True

    def test_solve_rejects_malformed_level(self):
        response = self.client.post("/solver/solve", json=_level(["PPG"]))
        assert response.status_code == 422
        assert response.json()["detail"][0]["code"] == "multiple_phils"

    def test_solve_rejects_spread(self):
        response = self.client.post("/solver/solve", json=_level(["PXG"]))
        assert response.status_code == 422
        assert "spread" in response.json()["detail"]

    def test_solve_still_works(self):
        response = self.client.post("/solver/solve", json=_level(["P.G"]))
        assert response.json() == {"solvable": True, "min_moves": 0, "moves": []}


class TestScripts:
    def _run(self, tmp_path, script, level, *args):
        path = tmp_path / "level.json"
        path.write_text(json.dumps(level))
        return subprocess.run(
            [sys.executable, PROJECT / script, *args, path],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_validate_level(self, tmp_path):
        run = self._run(tmp_path, "validate_level.py", _level(["P.."]))
        assert run.returncode == 1
        assert json.loads(run.stdout)["errors"][0]["code"] == "missing_goal"
        run = self._run(tmp_path, "validate_level.py", _level(["P.G"]))
        assert run.returncode == 0
        assert json.loads(run.stdout)["valid"] is True

    def test_solve_level(self, tmp_path):
        level = _level(["P.G"])
        level["top"][0][1] = {"type": "ice", "can_destroy_spike": False}
        level["floor"].append(["empty"] * 3)
        level["top"].append(["empty"] * 3)
        run = self._run(tmp_path, "solve_level.py", level, "--level")
        assert run.returncode == 0, run.stderr
        assert json.loads(run.stdout)["solvable"] is True

    @pytest.mark.parametrize("level", [_level(["P.."]), []])
    def test_solve_level_rejects_malformed_level(self, tmp_path, level):
        run = self._run(tmp_path, "solve_level.py", level, "--level")
        assert run.returncode == 1
        assert json.loads(run.stderr)["errors"]
