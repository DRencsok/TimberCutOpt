import csv
from pathlib import Path

import pytest

from cutopt.errors import CutOptError
from cutopt.io import read_cut_list, write_plan_csv, write_shopping_csv
from cutopt.metrics import ShoppingItem
from cutopt.models import CutPattern, Piece

EXAMPLES = Path(__file__).parent.parent / "examples"


def write_csv(tmp_path, text):
    path = tmp_path / "cut.csv"
    path.write_text(text, encoding="utf-8-sig")
    pieces = read_cut_list(path)
    return pieces


def test_read_cut_list(tmp_path):
    pieces = write_csv(
        tmp_path,
        "label,length,quantity,section\nstud,1950,2,47x100 C24\n",
    )
    assert pieces == (Piece(section="47x100 C24", label="stud", length=1950, quantity=2),)


def test_read_cut_list_multiple(tmp_path):
    pieces = write_csv(
        tmp_path,
        "label,length,quantity,section\nrafter,2400,1,47x100 C24\nstud,1780,1,47x150 C18",
    )
    assert pieces == (
        Piece(section="47x100 C24", label="rafter", length=2400, quantity=1),
        Piece(section="47x150 C18", label="stud", length=1780, quantity=1),
    )


def test_extra_headers(tmp_path):
    pieces = write_csv(
        tmp_path,
        "label,length,quantity,section,notes\nstud,1746,3,47x150 C18,Color-dark\n",
    )
    assert pieces == (Piece(section="47x150 C18", label="stud", length=1746, quantity=3),)


def test_missing_column(tmp_path):
    with pytest.raises(CutOptError, match="missing columns"):
        write_csv(tmp_path, "label,quantiy,section\nstud,1,47x100\n")


def test_non_integer_length(tmp_path):
    with pytest.raises(CutOptError, match="^row 3: length must be a whole number, got 'abc'$"):
        write_csv(
            tmp_path,
            "label,length,quantity,section\nstud,1950,1,47x150 C24\nstud,abc,1,47x100 C18\n ",
        )


def test_non_integer_quantity(tmp_path):
    with pytest.raises(CutOptError, match="^row 2: quantity must be a whole number, got '1.5'$"):
        write_csv(tmp_path, "label,length,quantity,section\nstud,1950,1.5,47x150 C24\n")


def test_zero_quantity(tmp_path):
    with pytest.raises(CutOptError, match="^row 2: quantity: must be bigger than 0, got 0$"):
        write_csv(tmp_path, "label,length,quantity,section\nstud,1950,0,47x150 C24\n")


def test_empty_section(tmp_path):
    with pytest.raises(CutOptError, match="^row 2: Section is a required field$"):
        write_csv(tmp_path, "label,length,quantity,section\nstud,1950,2,   \n")


def test_short_row(tmp_path):
    with pytest.raises(CutOptError, match="^row 2: quantity is missing$"):
        write_csv(tmp_path, "label,length,quantity,section\nstud,1950\n")


def test_empty_file(tmp_path):
    with pytest.raises(CutOptError, match="missing columns"):
        write_csv(tmp_path, "")


def test_spacing(tmp_path):
    pieces = write_csv(
        tmp_path,
        "  label,length , quantity, section, \nstud  ,1746,3 ,  47x150 C18\n",
    )
    assert pieces == (Piece(section="47x150 C18", label="stud", length=1746, quantity=3),)


def test_headers_only(tmp_path):
    pieces = write_csv(
        tmp_path,
        "label,length,quantity,section\n",
    )
    assert pieces == ()


def test_shed_example_is_readable():
    pieces = read_cut_list(EXAMPLES / "shed.csv")

    assert pieces == (
        Piece(label="wall stud", length=1950, quantity=16, section="47x100 C24"),
        Piece(label="nogging", length=550, quantity=12, section="47x100 C24"),
        Piece(label="rafter", length=2150, quantity=7, section="47x150 C24"),
    )


def test_negative_length_in_csv(tmp_path):
    with pytest.raises(CutOptError, match="^row 3: length: must be bigger than 0, got -1400$"):
        write_csv(
            tmp_path,
            "label,length,quantity,section\nstud,1950,4,47x150 C24\nstud,-1400,7,47x150 C24",
        )


def test_plan_csv_has_offcut_only_on_first_row_of_each_board(tmp_path):
    section = "47x100 C24"
    stud = Piece(section=section, label="stud", length=1950)
    rafter = Piece(section=section, label="rafter", length=2150)
    boards = [
        CutPattern(stock_length=4800, kerf=3, section=section, cuts=[stud, stud]),
        CutPattern(stock_length=2400, kerf=3, section=section, cuts=[rafter]),
    ]
    path = tmp_path / "plan.csv"

    write_plan_csv(boards, path)

    with open(path, newline="", encoding="utf-8-sig") as csvfile:
        rows = list(csv.DictReader(csvfile))
    # 4800 - 2 * 1950 - 2 * 3 = 894 and 2400 - 2150 - 3 = 247
    assert [(row["board"], row["offcut"]) for row in rows] == [
        ("1", "894"),
        ("1", ""),
        ("2", "247"),
    ]


def test_accents_and_bom(tmp_path):
    section = "47x100 C24"
    vazny_tram = Piece(section=section, label="väzný trám", length=1950)
    kliestina = Piece(section=section, label="klieština", length=2200)
    boards = [
        CutPattern(stock_length=4800, kerf=3, section=section, cuts=[vazny_tram, kliestina]),
    ]
    path = tmp_path / "plan.csv"

    write_plan_csv(boards, path)

    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with open(path, newline="", encoding="utf-8-sig") as csvfile:
        rows = list(csv.DictReader(csvfile))
    assert rows[0]["label"] == "väzný trám"
    assert rows[1]["label"] == "klieština"


def test_plan_csv_header_and_rows(tmp_path):
    section = "47x100 C24"
    stud = Piece(section=section, label="stud", length=1950)
    nogging = Piece(section=section, label="nogging", length=2200)
    boards = [
        CutPattern(stock_length=4800, kerf=3, section=section, cuts=[stud, nogging]),
    ]
    path = tmp_path / "plan.csv"

    write_plan_csv(boards, path)

    with open(path, newline="", encoding="utf-8-sig") as csvfile:
        reader = csv.DictReader(csvfile)
        fieldnames = reader.fieldnames
        rows = list(reader)
    assert fieldnames == ["board", "section", "stock_length", "label", "length", "offcut"]
    assert rows == [
        {
            "board": "1",
            "section": "47x100 C24",
            "stock_length": "4800",
            "label": "stud",
            "length": "1950",
            "offcut": "644",
        },
        {
            "board": "1",
            "section": "47x100 C24",
            "stock_length": "4800",
            "label": "nogging",
            "length": "2200",
            "offcut": "",
        },
    ]


def test_shopping_csv_header_and_rows(tmp_path):
    shopping_list = (
        ShoppingItem(section="47x100 C24", length=6000, quantity=6),
        ShoppingItem(section="47x150 C24", length=4800, quantity=3),
    )
    path = tmp_path / "shopping.csv"

    write_shopping_csv(shopping_list, path)

    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with open(path, newline="", encoding="utf-8-sig") as csvfile:
        reader = csv.DictReader(csvfile)
        fieldnames = reader.fieldnames
        rows = list(reader)
    assert fieldnames == ["section", "length", "quantity"]
    assert rows == [
        {"section": "47x100 C24", "length": "6000", "quantity": "6"},
        {"section": "47x150 C24", "length": "4800", "quantity": "3"},
    ]
