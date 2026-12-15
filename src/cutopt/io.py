import csv

from .errors import CutOptError
from .models import Piece

REQUIRED = {"label", "length", "quantity", "section"}
PLAN_COLUMNS = ("board", "section", "stock_length", "label", "length", "offcut")
SHOPPING_LIST_COLUMNS = ("section", "length", "quantity")


def read_cut_list(path) -> tuple[Piece, ...]:
    with open(path, newline="", encoding="utf-8-sig") as csvfile:
        reader = csv.DictReader(csvfile)

        # Error checking
        reader.fieldnames = [name.strip() for name in reader.fieldnames or []]
        columns = set(reader.fieldnames)
        missing = REQUIRED - columns
        if missing:
            raise CutOptError(f"missing columns: {', '.join(sorted(missing))}")

        pieces = []
        for i, row in enumerate(reader, start=2):
            label = _cell(row, "label", i).strip()
            length = _whole_number(row, "length", i)
            quantity = _whole_number(row, "quantity", i)
            section = _cell(row, "section", i).strip()
            try:
                piece = Piece(label=label, length=length, quantity=quantity, section=section)
            except CutOptError as error:
                raise CutOptError(f"row {i}: {error}") from None
            pieces.append(piece)
        return tuple(pieces)


def write_plan_csv(boards, path) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=PLAN_COLUMNS)
        writer.writeheader()
        for board_id, board in enumerate(boards, start=1):
            for cut_number, cut in enumerate(board.cuts, start=1):
                row = {
                    "board": board_id,
                    "section": board.section,
                    "stock_length": board.stock_length,
                    "label": cut.label,
                    "length": cut.length,
                }
                if cut_number == 1:
                    row["offcut"] = board.offcut
                writer.writerow(row)


def write_shopping_csv(shopping_list, path) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=SHOPPING_LIST_COLUMNS)
        writer.writeheader()
        for item in shopping_list:
            writer.writerow(
                {"section": item.section, "length": item.length, "quantity": item.quantity}
            )


def _cell(row, field, row_number) -> str:
    value = row[field]
    if value is None:
        raise CutOptError(f"row {row_number}: {field} is missing")
    return value


def _whole_number(row, field, row_number) -> int:
    value = _cell(row, field, row_number)
    try:
        return int(value)
    except ValueError:
        raise CutOptError(
            f"row {row_number}: {field} must be a whole number, got {value!r}"
        ) from None


def parse_stock(text) -> list[int]:
    try:
        stock_ints = [int(part) for part in text.split(",")]
    except ValueError:
        raise CutOptError(f"Expected integers, got {text}") from None
    else:
        return stock_ints
