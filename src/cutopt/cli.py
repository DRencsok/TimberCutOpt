from collections import Counter
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from .defaults import DEFAULT_KERF, DEFAULT_STOCK_LENGTHS
from .errors import CutOptError
from .io import parse_stock, read_cut_list, write_plan_csv, write_shopping_csv
from .metrics import Metrics
from .models import Problem
from .solve import SOLVERS
from .solve import solve as run_solver

app = typer.Typer()
console = Console()

SOLVER_NAMES = ", ".join(SOLVERS)
DEFAULT_STOCK_TEXT = ",".join(str(length) for length in DEFAULT_STOCK_LENGTHS)


@app.callback()
def main():
    """Turn a timber cut list into a cutting plan with minimal waste"""


@app.command()
def solve(
    cut_list: Annotated[
        Path,
        typer.Argument(help="CSV with label,length,quantity,section", exists=True, dir_okay=False),
    ],
    stock: Annotated[
        str, typer.Option(help="Comma-separated stock lengths in mm")
    ] = DEFAULT_STOCK_TEXT,
    kerf: Annotated[int, typer.Option(help="Saw blade width in mm")] = DEFAULT_KERF,
    solver: Annotated[
        str, typer.Option(help=f"Pick the solver from the available solvers: {SOLVER_NAMES}")
    ] = "greedy",
    time_limit: Annotated[
        float | None,
        typer.Option(
            min=0,
            help="Time limit for the cp_sat solver in seconds (cp_sat only, ignored by greedy)",
        ),
    ] = None,
    plan_csv: Annotated[
        Path | None,
        typer.Option(help="Path to where to save the cutting plan csv file", dir_okay=False),
    ] = None,
    shopping_csv: Annotated[
        Path | None,
        typer.Option(help="Path to where to save the shopping list csv file", dir_okay=False),
    ] = None,
):
    """Optimise a cut list and print the cutting plan, shopping list and summary.

    Stock lengths apply to every section in the cut list.
    """
    if plan_csv:
        plan_csv = _with_csv_suffix(plan_csv)
    if shopping_csv:
        shopping_csv = _with_csv_suffix(shopping_csv)

    paths = [path.resolve() for path in (cut_list, plan_csv, shopping_csv) if path]
    if len(set(paths)) < len(paths):
        raise typer.BadParameter(
            "The cut list, --plan-csv and --shopping-csv must be different files."
        )

    try:
        pieces = read_cut_list(cut_list)
        problem = Problem.with_stock_lengths(pieces, parse_stock(stock), kerf)
        boards = run_solver(problem, solver, time_limit)
    except CutOptError as error:
        console.print(f"[bold red]Error: {error}[/bold red]")
        raise typer.Exit(code=1) from None

    metrics = Metrics.from_boards(boards)
    _print_plan(boards)
    _print_shopping_list(metrics)
    _print_summary(metrics)

    try:
        if plan_csv:
            write_plan_csv(boards, plan_csv)
            _print_saved("cutting plan", plan_csv)
        if shopping_csv:
            write_shopping_csv(metrics.shopping_list, shopping_csv)
            _print_saved("shopping list", shopping_csv)
    except OSError as e:
        console.print(f"[bold red]Error could not save the file: {e} [/bold red]")
        raise typer.Exit(code=1) from None


def _print_plan(boards):
    """Print one row per board: its section, stock length, cuts and offcut."""
    table = Table(title="Cutting Plan")
    table.add_column("Id")
    table.add_column("Section")
    table.add_column("Stock")
    table.add_column("Cuts")
    table.add_column("Offcut (mm)", justify="center")
    for i, board in enumerate(boards, start=1):
        table.add_row(
            str(i),
            board.section,
            str(board.stock_length),
            _format_cuts(board),
            str(board.offcut),
        )
    console.print(table)


def _print_shopping_list(metrics):
    """Print how many boards of each section and stock length to buy."""
    table = Table(title="Shopping List")
    table.add_column("Section")
    table.add_column("Length")
    table.add_column("Quantity")
    for item in metrics.shopping_list:
        table.add_row(item.section, str(item.length), str(item.quantity))
    console.print(table)


def _print_summary(metrics):
    """Print the board count, timber totals and waste."""
    table = Table(title="Summary")
    table.add_column("Boards")
    table.add_column("Stock length total")
    table.add_column("Piece length total")
    table.add_column("Waste")
    table.add_column("Waste %")
    table.add_row(
        str(metrics.board_count),
        str(metrics.stock_length_total),
        str(metrics.piece_length_total),
        str(metrics.waste),
        f"{metrics.waste_percent:.2f}",
    )
    console.print(table)


def _format_cuts(board):
    """Describe a board's cuts as text, grouping identical pieces,
    e.g. 'stud 1950 x2, nogging 550'."""

    counter = Counter((piece.label, piece.length) for piece in board.cuts)
    parts = []
    for (label, length), count in counter.items():
        if count == 1:
            parts.append(f"{label} {length}")
        else:
            parts.append(f"{label} {length} x{count}")
    return ", ".join(parts)


def _print_saved(name, path):
    console.print(f"Saved the {name} to {path.resolve()}", soft_wrap=True, markup=False)


def _with_csv_suffix(path):
    if path.suffix == "":
        return path.with_suffix(".csv")
    return path


if __name__ == "__main__":
    app()
