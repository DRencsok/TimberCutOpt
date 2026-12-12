import pytest
from helpers import SECTION1, SECTION2, assert_valid, make_problem, stock_lengths

from cutopt.cp_sat import cp_sat
from cutopt.errors import CutOptError, NoStockForSectionError, PieceTooLongError, UnknownSolverError
from cutopt.greedy import greedycut
from cutopt.models import Piece, Problem, StockLength
from cutopt.solve import solve

# Solvers the shared tests below run against
SOLVERS = [greedycut, cp_sat]


@pytest.mark.parametrize("solver", SOLVERS)
def test_single_piece_single_board_no_kerf(solver):
    problem = make_problem(pieces=[(2000, 1)], stocks=[2400])
    result = solver(problem)
    assert_valid(result, problem)
    assert len(result) == 1
    assert result[0].cuts[0].length == 2000


@pytest.mark.parametrize("solver", SOLVERS)
def test_two_1200s_no_kerf_fits_single_2400(solver):
    problem = make_problem(pieces=[(1200, 2)], stocks=[2400])
    result = solver(problem)
    assert_valid(result, problem)
    assert len(result) == 1
    assert [p.length for p in result[0].cuts] == [1200, 1200]


@pytest.mark.parametrize("solver", SOLVERS)
def test_kerf_prevents_two_1200s_on_2400(solver):
    problem = make_problem(pieces=[(1200, 2)], stocks=[2400], kerf=3)
    result = solver(problem)
    assert_valid(result, problem)
    assert len(result) == 2


@pytest.mark.parametrize("solver", SOLVERS)
def test_one_2400_fits_one_2400_with_kerf(solver):
    problem = make_problem(pieces=[(2400, 1)], stocks=[2400], kerf=3)
    result = solver(problem)
    assert_valid(result, problem)
    assert len(result) == 1
    assert result[0].cuts[0].length == 2400


@pytest.mark.parametrize("solver", SOLVERS)
def test_exact_fit_with_kerf(solver):
    problem = make_problem(pieces=[(1200, 1), (1197, 1)], stocks=[2400], kerf=3)
    result = solver(problem)
    assert_valid(result, problem)
    assert len(result) == 1


@pytest.mark.parametrize("solver", SOLVERS)
def test_piece_longer_than_stock(solver):
    pieces = (
        Piece(SECTION1, "rafter", 2600, 1),
        Piece(SECTION1, "nogging", 801, 1),
    )
    stock = StockLength(SECTION1, 800)
    with pytest.raises(PieceTooLongError, match="Your longest board is 800"):
        solver(Problem((stock,), 0, pieces))


@pytest.mark.parametrize("solver", SOLVERS)
def test_piece_too_long_message_full_text(solver):
    pieces = (Piece(SECTION1, "ridge beam", 7200, 1),)
    stock = StockLength(SECTION1, 6000)
    with pytest.raises(
        PieceTooLongError, match="ridge beam is 7200 mm. Your longest board is 6000 mm."
    ):
        solver(Problem((stock,), 0, pieces))


@pytest.mark.parametrize("solver", SOLVERS)
def test_no_pieces_returns_empty_list(solver):
    problem = make_problem(pieces=[], stocks=[2400])
    result = solver(problem)
    assert_valid(result, problem)
    assert result == []


@pytest.mark.parametrize("solver", SOLVERS)
def test_no_stock_raises(solver):
    piece = Piece(SECTION1, "stud", 1475, 1)
    with pytest.raises(CutOptError, match="There is no stock to choose boards from"):
        solver(Problem((), 0, (piece,)))


@pytest.mark.parametrize("solver", SOLVERS)
def test_no_piece_and_no_stock_raises(solver):
    with pytest.raises(CutOptError, match="There is no stock to choose boards from"):
        solver(Problem((), 0, ()))


@pytest.mark.parametrize("solver", SOLVERS)
def test_different_sections_never_share_a_board(solver):
    pieces = (
        Piece(SECTION1, "stud", 1000, 1),
        Piece(SECTION2, "stud", 1000, 1),
    )
    stock = (
        StockLength(SECTION1, 4800),
        StockLength(SECTION2, 2400),
    )
    problem = Problem(stock, 0, pieces)
    result = solver(problem)
    assert_valid(result, problem)
    assert len(result) == 2


@pytest.mark.parametrize("solver", SOLVERS)
def test_section_without_stock_raises(solver):
    piece = Piece(SECTION1, "stud", 2400, 1)
    stock = StockLength(SECTION2, 2400)
    with pytest.raises(NoStockForSectionError, match="No stock for section"):
        solver(Problem((stock,), 0, (piece,)))


@pytest.mark.parametrize("solver", SOLVERS)
def test_too_long_check_if_uses_own_section(solver):
    piece = Piece(SECTION1, "rafter", 3000, 1)
    stocks = (
        StockLength(SECTION1, 2400),
        StockLength(SECTION2, 4800),
    )
    problem = Problem(stocks, 0, (piece,))
    with pytest.raises(PieceTooLongError, match="Your longest board is 2400"):
        solver(problem)


@pytest.mark.parametrize("solver", SOLVERS)
def test_shrinks(solver):
    problem = make_problem(pieces=[(1950, 1)], stocks=[2400, 4800], kerf=3)
    result = solver(problem)
    assert_valid(result, problem)
    assert result[0].stock_length == 2400


@pytest.mark.parametrize("solver", SOLVERS)
def test_picks_the_middle(solver):
    problem = make_problem(pieces=[(1700, 2)], stocks=[2400, 3600, 4800], kerf=3)
    result = solver(problem)
    assert_valid(result, problem)
    assert result[0].stock_length == 3600


@pytest.mark.parametrize("solver", SOLVERS)
def test_keeps_a_full_board(solver):
    problem = make_problem(pieces=[(4700, 1)], stocks=[2400, 4800])
    result = solver(problem)
    assert_valid(result, problem)
    assert result[0].stock_length == 4800


@pytest.mark.parametrize("solver", SOLVERS)
def test_splits_onto_two_shorter_boards_when_they_buy_less(solver):
    problem = make_problem(pieces=[(2400, 2)], stocks=[6000, 2400], kerf=3)
    result = solver(problem)
    assert_valid(result, problem)
    assert stock_lengths(result) == [2400, 2400]


@pytest.mark.parametrize("solver", SOLVERS)
def test_split_can_mix_stock_lengths(solver):
    problem = make_problem(pieces=[(3000, 1), (2400, 1)], stocks=[6000, 3000, 2400], kerf=3)
    result = solver(problem)
    assert_valid(result, problem)
    assert stock_lengths(result) == [2400, 3000]


@pytest.mark.parametrize("solver", SOLVERS)
def test_keeps_one_board_when_splitting_buys_more(solver):
    problem = make_problem(pieces=[(1900, 3)], stocks=[6000, 4000, 2400], kerf=3)
    result = solver(problem)
    assert_valid(result, problem)
    assert stock_lengths(result) == [6000]


@pytest.mark.parametrize("solver", SOLVERS)
def test_fewer_boards_win_a_tie(solver):
    # One 6000 board or two 3000 boards both buy 6000 mm
    problem = make_problem(pieces=[(2900, 2)], stocks=[6000, 3000], kerf=3)
    result = solver(problem)
    assert_valid(result, problem)
    assert stock_lengths(result) == [6000]


@pytest.mark.parametrize("solver", SOLVERS)
def test_fewer_boards_win_a_tie_after_shrinking(solver):
    # One 2400 board or two 1200 boards both buy 2400 mm
    problem = make_problem(pieces=[(1200, 1), (500, 1)], stocks=[3000, 2400, 1200], kerf=3)
    result = solver(problem)
    assert_valid(result, problem)
    assert stock_lengths(result) == [2400]


def test_unknown_solver_raises():
    with pytest.raises(
        UnknownSolverError, match="Solver named banana is not valid, try greedy, cp_sat"
    ):
        solve(make_problem(pieces=[(1000, 1)], stocks=[2400]), "banana")


@pytest.mark.parametrize("name", ["greedy", "cp_sat"])
def test_solve_runs_the_named_solver(name):
    problem = make_problem(pieces=[(1200, 2), (2000, 1)], stocks=[2400])
    result = solve(problem, name)
    assert_valid(result, problem)
    assert stock_lengths(result) == [2400, 2400]


@pytest.mark.parametrize("name", ["greedy", "cp_sat"])
def test_solve_accepts_a_time_limit_for_every_solver(name):
    problem = make_problem(pieces=[(1200, 2)], stocks=[2400])
    result = solve(problem, name, time_limit=1)
    assert stock_lengths(result) == [2400]
