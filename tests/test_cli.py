from pathlib import Path

import pytest
from rich.text import Text
from typer.testing import CliRunner

from cutopt.cli import app
from cutopt.solve import SOLVERS

runner = CliRunner()

EXAMPLES = Path(__file__).parent.parent / "examples"

# Two 1200 mm pieces exactly fill a 2400 mm board, but only when the kerf is 0
TWO_HALVES = "label,length,quantity,section\nbeam,1200,2,47x100 C24\n"


def write_cut_list(tmp_path, text):
    """Write a cut list CSV into pytest's temporary folder and return its path as a string."""
    path = tmp_path / "cuts.csv"
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_shed_example_with_greedy():
    shed = str(EXAMPLES / "shed.csv")
    result = runner.invoke(app, ["solve", shed, "--stock", "2400,3600,4800", "--solver", "greedy"])
    assert result.exit_code == 0, result.output


def test_default_solver_prints_all_tables(tmp_path):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    result = runner.invoke(app, ["solve", cut_list])
    assert result.exit_code == 0, result.output
    for title in ("Cutting Plan", "Shopping List", "Summary"):
        assert title in result.output


@pytest.mark.parametrize("solver", SOLVERS)
def test_every_solver_runs(tmp_path, solver):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    result = runner.invoke(app, ["solve", cut_list, "--stock", "2400", "--solver", solver])
    assert result.exit_code == 0, result.output
    assert "beam 1200" in result.output


def test_unknown_solver_exits_with_error(tmp_path):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    result = runner.invoke(app, ["solve", cut_list, "--solver", "nonsense"])
    assert result.exit_code == 1
    # A crash also exits with 1, so check it was our handler that stopped the program
    assert isinstance(result.exception, SystemExit)
    assert "nonsense" in result.output
    for name in SOLVERS:
        assert name in result.output


def test_missing_cut_list_is_usage_error(tmp_path):
    result = runner.invoke(app, ["solve", str(tmp_path / "missing.csv")])
    assert result.exit_code == 2


def test_zero_kerf_fits_both_pieces_on_one_board(tmp_path):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    result = runner.invoke(app, ["solve", cut_list, "--stock", "2400", "--kerf", "0"])
    assert result.exit_code == 0, result.output
    assert "beam 1200 x2" in result.output
    assert "0.00" in result.output


def test_kerf_forces_a_second_board(tmp_path):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    result = runner.invoke(app, ["solve", cut_list, "--stock", "2400", "--kerf", "3"])
    assert result.exit_code == 0, result.output
    assert "x2" not in result.output
    assert "50.00" in result.output


def test_time_limit_passes(tmp_path):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    result = runner.invoke(app, ["solve", cut_list])
    assert result.exit_code == 0, result.output


def test_negative_time_limit(tmp_path):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    result = runner.invoke(app, ["solve", cut_list, "--solver", "cp_sat", "--time-limit", "-1"])
    assert result.exit_code == 2, result.output
    assert "time-limit" in Text.from_ansi(result.output).plain


def test_zero_time_limit(tmp_path):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    result = runner.invoke(app, ["solve", cut_list, "--solver", "cp_sat", "--time-limit", "0"])
    assert result.exit_code == 0, result.output


def test_greedy_with_time_limit(tmp_path):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    result = runner.invoke(app, ["solve", cut_list, "--solver", "greedy", "--time-limit", "1"])
    assert result.exit_code == 0, result.output


def test_plan_csv_cannot_replace_the_cut_list(tmp_path):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    result = runner.invoke(app, ["solve", cut_list, "--solver", "greedy", "--plan-csv", cut_list])
    assert result.exit_code == 2, result.output
    assert Path(cut_list).read_text(encoding="utf-8") == TWO_HALVES


def test_both_csv_save_successfully(tmp_path):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    result = runner.invoke(
        app,
        [
            "solve",
            cut_list,
            "--solver",
            "greedy",
            "--plan-csv",
            str(tmp_path / "plan.csv"),
            "--shopping-csv",
            str(tmp_path / "shopping.csv"),
        ],
    )
    assert result.exit_code == 0, result.output
    assert (tmp_path / "plan.csv").exists()
    assert (tmp_path / "shopping.csv").exists()
    output = Text.from_ansi(result.output).plain
    assert f"Saved the cutting plan to {(tmp_path / 'plan.csv').resolve()}" in output
    assert f"Saved the shopping list to {(tmp_path / 'shopping.csv').resolve()}" in output


def test_missing_suffix_adds_csv(tmp_path):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    result = runner.invoke(app, ["solve", cut_list, "--plan-csv", str(tmp_path / "plan")])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "plan.csv").exists()
    assert not (tmp_path / "plan").exists()


def test_missing_folder_exits_with_error(tmp_path):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    plan = tmp_path / "missing" / "plan.csv"
    result = runner.invoke(app, ["solve", cut_list, "--plan-csv", str(plan)])
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert "could not save" in result.output
    assert not plan.exists()


def test_added_suffix_cannot_replace_the_cut_list(tmp_path):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    # "cuts" becomes "cuts.csv", which is the cut list itself
    result = runner.invoke(app, ["solve", cut_list, "--plan-csv", str(tmp_path / "cuts")])
    assert result.exit_code == 2, result.output
    assert "different" in Text.from_ansi(result.output).plain
    assert Path(cut_list).read_text(encoding="utf-8") == TWO_HALVES


def test_plan_and_shopping_csv_cannot_be_the_same_file(tmp_path):
    cut_list = write_cut_list(tmp_path, TWO_HALVES)
    same = str(tmp_path / "same.csv")
    result = runner.invoke(app, ["solve", cut_list, "--plan-csv", same, "--shopping-csv", same])
    assert result.exit_code == 2, result.output
    assert "different" in Text.from_ansi(result.output).plain
    assert not Path(same).exists()
