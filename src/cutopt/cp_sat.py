"""Exact CP-SAT solver for the 1D cutting stock problem."""

from collections import defaultdict

from ortools.sat.python import cp_model

from .defaults import DEFAULT_TIME_LIMIT
from .greedy import greedycut
from .metrics import Metrics
from .models import CutPattern, Problem


def cp_sat(
    problem: Problem, time_limit: float = DEFAULT_TIME_LIMIT, gap_limit: float = 0.01
) -> list[CutPattern]:
    """Solve a cutting problem with Google OR-Tools' CP-SAT solver.

    Greedy runs first: it validates the input, and its board count per section
    is the most boards CP-SAT may use. Each section is solved separately,
    minimising the total stock length bought.

    Args:
        problem: The pieces to cut, the available stock lengths and the kerf.
        time_limit: The maximum time limit for the CP-SAT solver, in seconds per section.
        gap_limit: Stop once the plan is proven to be within this fraction of the
            best possible plan (0.01 = 1 %). 0 means keep going until the plan is
            proven best. Whichever of the two limits is reached first stops the solver.

    Returns:
        The boards for all sections in one list. An empty list if there are no pieces.

    Raises:
        CutOptError, NoStockForSectionError, PieceTooLongError: Same as greedycut.
    """

    cutpattern = greedycut(problem)
    boards_by_section = defaultdict(list)

    for board in cutpattern:
        boards_by_section[board.section].append(board)

    result = []

    # Expand boards by sections and add its pieces
    for section, boards in boards_by_section.items():
        # Longest first, to match the board order the model requires below
        boards = sorted(boards, key=lambda board: board.stock_length, reverse=True)
        section_pieces = []
        for board in boards:
            for piece in board.cuts:
                section_pieces.append(piece)

        # Identical lengths are interchangeable, so the model only counts them
        pieces_by_length = defaultdict(list)
        for piece in section_pieces:
            pieces_by_length[piece.length].append(piece)
        distinct_lengths = sorted(pieces_by_length, reverse=True)
        num_distinct = len(distinct_lengths)

        section_lengths = [stock.length for stock in problem.stock if stock.section == section]
        num_lengths = len(section_lengths)
        num_pieces = len(section_pieces)
        greedy_total = Metrics.from_boards(boards).stock_length_total

        # The best plan never buys more than greedy, and every board is at least
        # the shortest stock length, so it never needs more boards than this
        num_boards = min(num_pieces, greedy_total // min(section_lengths))

        # How many pieces of each distinct length go on each board
        model = cp_model.CpModel()
        longest_stock = max(section_lengths)
        count = []
        for length in distinct_lengths:
            quantity = len(pieces_by_length[length])
            # Never more than all of them, nor more than fit on the longest stock
            fits_on_longest = (longest_stock + problem.kerf) // (length + problem.kerf)
            most_per_board = min(quantity, fits_on_longest)
            row = []
            for b in range(num_boards):
                row.append(model.new_int_var(0, most_per_board, f"count_{length}_{b}"))
            count.append(row)

        for i, row in enumerate(count):
            model.add(sum(row) == len(pieces_by_length[distinct_lengths[i]]))

        # Create a 2D Table with boards and their stock lengths
        use = []
        for b in range(num_boards):
            board_row = []
            for s in range(num_lengths):
                board_row.append(model.new_bool_var(f"use_{b}_{s}"))
            use.append(board_row)

        for row in use:
            model.add(sum(row) <= 1)

        # Hint for cp_sat so it starts where greedy stopped
        length_index = {length: i for i, length in enumerate(distinct_lengths)}
        greedy_count = [[0] * num_boards for _ in range(num_distinct)]
        for b, board in enumerate(boards):
            for piece in board.cuts:
                greedy_count[length_index[piece.length]][b] += 1

        for i in range(num_distinct):
            for b in range(num_boards):
                model.add_hint(count[i][b], greedy_count[i][b])

        # Boards greedy didn't use are hinted as not bought
        for b in range(num_boards):
            for s in range(num_lengths):
                if b < len(boards) and boards[b].stock_length == section_lengths[s]:
                    model.add_hint(use[b][s], 1)
                else:
                    model.add_hint(use[b][s], 0)

        # Sum of board's used lengths cannot be bigger than the board's length
        for b in range(num_boards):
            left = sum(
                (distinct_lengths[i] + problem.kerf) * count[i][b] for i in range(num_distinct)
            )
            right = sum((section_lengths[s] + problem.kerf) * use[b][s] for s in range(num_lengths))

            model.add(left <= right)

        # Boards are interchangeable, so keep them ordered longest first.
        # Unused boards (length 0) end up last, and CP-SAT doesn't have to
        # rule out every reordering of the same plan.
        board_length = [
            sum(section_lengths[s] * use[b][s] for s in range(num_lengths))
            for b in range(num_boards)
        ]
        for b in range(num_boards - 1):
            model.add(board_length[b] >= board_length[b + 1])

        # Add a goal to minimize the timber bought
        total = sum(board_length)
        # On a tie in timber bought, fewer boards win. The board count can never
        # reach num_boards + 1, so it can't outweigh a single mm of timber.
        boards_used = sum(use[b][s] for b in range(num_boards) for s in range(num_lengths))
        model.minimize(total * (num_boards + 1) + boards_used)

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = time_limit
        solver.parameters.relative_gap_limit = gap_limit
        status = solver.solve(model)

        # No plan found in time, so keep greedy's boards for this section
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            result.extend(boards)
            continue

        # CP-SAT is worse than greedy, so append greedy's boards
        # On a tie in timber, keep greedy's plan if it has fewer boards
        if (solver.value(total), solver.value(boards_used)) > (greedy_total, len(boards)):
            result.extend(boards)
            continue

        # Hand out the actual pieces, so labels stay with the boards they're cut from
        remaining = {length: list(pieces) for length, pieces in pieces_by_length.items()}

        for b in range(num_boards):
            for s in range(num_lengths):
                if solver.value(use[b][s]) == 1:
                    cuts = []
                    for i, length in enumerate(distinct_lengths):
                        for _ in range(solver.value(count[i][b])):
                            cuts.append(remaining[length].pop())
                    result.append(
                        CutPattern(
                            stock_length=section_lengths[s],
                            kerf=problem.kerf,
                            section=section,
                            cuts=sorted(cuts, key=lambda piece: piece.length, reverse=True),
                        )
                    )
    return result
