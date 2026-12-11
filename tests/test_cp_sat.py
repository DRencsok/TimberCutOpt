import random
from collections import Counter
from pathlib import Path

import pytest
from helpers import SECTION1, assert_valid, make_problem, stock_lengths

from cutopt.cp_sat import cp_sat
from cutopt.greedy import greedycut
from cutopt.io import parse_stock, read_cut_list, stock_for_sections
from cutopt.metrics import Metrics
from cutopt.models import Piece, Problem, StockLength

EXAMPLES = Path(__file__).parent.parent / "examples"


def test_beats_greedy():
    problem = make_problem(pieces=[(2500, 1), (2000, 1), (1500, 3), (1000, 1)], stocks=[5000])
    result = cp_sat(problem)
    assert_valid(result, problem)
    assert len(result) == 2
    assert len(greedycut(problem)) == 3


def test_uses_more_boards_than_greedy_when_that_buys_less():
    problem = make_problem(
        pieces=[(2500, 2), (1200, 1), (1100, 1)], stocks=[4800, 3000, 2400], kerf=3
    )
    result = cp_sat(problem)
    assert_valid(result, problem)
    assert len(greedycut(problem)) == 2
    assert stock_lengths(result) == [2400, 3000, 3000]


def test_never_worse_than_greedy():
    pieces = read_cut_list(EXAMPLES / "shed.csv")
    sections = {p.section for p in pieces}
    lengths = parse_stock("2400,3600,4800")
    stocks = stock_for_sections(sections, lengths)
    problem = Problem(stock=stocks, kerf=3, pieces=pieces)
    cp_sat_boards = cp_sat(problem)
    greedy_boards = greedycut(problem)
    assert_valid(cp_sat_boards, problem)
    assert_valid(greedy_boards, problem)

    cp_sat_total = Metrics.from_boards(cp_sat_boards).stock_length_total
    greedy_total = Metrics.from_boards(greedy_boards).stock_length_total
    assert greedy_total >= cp_sat_total


def test_keeps_labels_when_labels_share_a_length():
    problem = Problem(
        stock=(StockLength(SECTION1, 2400), StockLength(SECTION1, 3600)),
        kerf=3,
        pieces=(
            Piece(SECTION1, "stud", 1200, 3),
            Piece(SECTION1, "nogging", 1200, 2),
            Piece(SECTION1, "rafter", 2000, 1),
        ),
    )
    result = cp_sat(problem)
    assert_valid(result, problem)

    cut_labels = Counter((piece.label, piece.length) for board in result for piece in board.cuts)
    assert cut_labels == {("stud", 1200): 3, ("nogging", 1200): 2, ("rafter", 2000): 1}


def test_gap_limit_zero_still_finds_best_plan():
    problem = make_problem(pieces=[(2500, 1), (2000, 1), (1500, 3), (1000, 1)], stocks=[5000])
    result = cp_sat(problem, gap_limit=0)
    assert_valid(result, problem)
    assert len(result) == 2


@pytest.mark.slow
def test_gap_limit_returns_valid_plan_on_mid_size_problem():
    rng = random.Random(0)
    pieces = [(rng.randrange(300, 3001, 50), 1) for _ in range(100)]
    problem = make_problem(pieces=pieces, stocks=[2400, 3600, 4800, 6000], kerf=3)
    result = cp_sat(problem, time_limit=2, gap_limit=0.01)
    assert_valid(result, problem)
