import csv

from .errors import CutOptError
from .models import Piece, StockLength

REQUIRED = {"label", "length", "quantity", "section"}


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


def stock_for_sections(sections, lengths):
    return tuple(
        StockLength(section=section, length=length) for section in sections for length in lengths
    )
