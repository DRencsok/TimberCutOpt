import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Self

from .errors import CutOptError


def _normalise_section(section: str) -> str:
    section = " ".join(section.split()).upper()
    return re.sub(r"(?<=\d)X(?=\d)", "x", section)


@dataclass(frozen=True)
class Piece:
    section: str
    label: str
    length: int
    quantity: int = 1

    def __post_init__(self):
        object.__setattr__(self, "section", _normalise_section(self.section))
        if not self.section:
            raise CutOptError("Section is a required field")

        if self.length <= 0:
            raise CutOptError(f"length: must be bigger than 0, got {self.length}")
        if self.quantity <= 0:
            raise CutOptError(f"quantity: must be bigger than 0, got {self.quantity}")


@dataclass(frozen=True)
class StockLength:
    section: str
    length: int
    quantity: int | None = None

    def __post_init__(self):
        object.__setattr__(self, "section", _normalise_section(self.section))
        if not self.section:
            raise CutOptError("Section is a required field")

        if self.length <= 0:
            raise CutOptError(f"length: must be bigger than 0, got {self.length}")

        if self.quantity is not None and self.quantity <= 0:
            raise CutOptError(f"stock quantity: must be bigger than 0, got {self.quantity}")


@dataclass(frozen=True)
class Problem:
    stock: tuple[StockLength, ...]
    kerf: int
    pieces: tuple[Piece, ...]

    def __post_init__(self):
        if self.kerf < 0:
            raise CutOptError(f"kerf must be 0 or more, got {self.kerf}")

    @classmethod
    def with_stock_lengths(cls, pieces: Iterable[Piece], lengths: Iterable[int], kerf: int) -> Self:
        """Build a Problem that offers every stock length in every section the pieces use.

        Args:
            pieces: The pieces to cut.
            lengths: The stock lengths in mm, offered in every section.
            kerf: The saw blade width in mm.

        Returns:
            The Problem. Sections are sorted, so the stock comes out in the same
            order every time.
        """
        pieces = tuple(pieces)
        lengths = tuple(lengths)
        sections = sorted({piece.section for piece in pieces})
        stock = tuple(
            StockLength(section=section, length=length)
            for section in sections
            for length in lengths
        )
        return cls(stock=stock, kerf=kerf, pieces=pieces)


@dataclass
class CutPattern:
    stock_length: int
    kerf: int
    section: str
    cuts: list[Piece] = field(default_factory=list)

    @property
    def used_length(self) -> int:
        if not self.cuts:
            return 0
        return sum(piece.length for piece in self.cuts) + (len(self.cuts) - 1) * self.kerf

    @property
    def offcut(self) -> int:
        if not self.cuts:
            return self.stock_length
        return max(self.stock_length - self.used_length - self.kerf, 0)
