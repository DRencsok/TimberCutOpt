"""One entry point that runs a solver by name, shared by the CLI and the API."""

from .cp_sat import cp_sat
from .errors import UnknownSolverError
from .greedy import greedycut
from .models import CutPattern, Problem

SOLVERS = ("greedy", "cp_sat")


def solve(problem: Problem, solver: str, time_limit: float | None = None) -> list[CutPattern]:
    """Run the named solver. time_limit is per section and only used by cp_sat.

    Args:
        problem: The pieces to cut, the available stock lengths and the kerf.
        solver: The solver's name, one of SOLVERS.
        time_limit: Seconds per section for cp_sat. None uses cp_sat's default.
            Greedy ignores it.

    Returns:
        The boards for all sections in one list.

    Raises:
        UnknownSolverError: If no solver has that name. The message lists
            the valid names.
    """
    if solver == "greedy":
        return greedycut(problem)
    if solver == "cp_sat":
        return cp_sat(problem) if time_limit is None else cp_sat(problem, time_limit)
    raise UnknownSolverError(f"Solver named {solver} is not valid, try {', '.join(SOLVERS)}")
