export const FIELDS = ["label", "length", "quantity", "section"];

const CHECKS = {
  label: (value) => /^.{1,200}$/.test(value),
  length: (value) => /^\d+$/.test(value) && value >= 1 && value <= 20000,
  quantity: (value) => /^\d+$/.test(value) && value >= 1 && value <= 500,
  section: (value) => /^.{1,50}$/.test(value),
};

export function parseCsv(text) {
  const records = [];
  let cells = [];
  let cell = "";
  let line = 1;
  let startLine = 1;
  let inQuotes = false;

  for (let i = 0; i < text.length; i++) {
    const char = text[i];

    if (inQuotes) {
      if (char === '"' && text[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (char === '"') {
        inQuotes = false;
      } else {
        if (char === "\n") line++;
        cell += char;
      }
    } else if (char === '"' && cell === "") {
      inQuotes = true;
    } else if (char === ",") {
      cells.push(cell);
      cell = "";
    } else if (char === "\n") {
      cells.push(cell);
      if (cells.length > 1 || cells[0] !== "") {
        records.push({ line: startLine, cells });
      }
      cells = [];
      cell = "";
      line++;
      startLine = line;
    } else if (char === "\r") {
      continue;
    } else {
      cell += char;
    }
  }
  if (cell !== "" || cells.length > 0) {
    cells.push(cell);
    records.push({ line: startLine, cells });
  }
  return records;
}

// Must match the CSV format of the CLI, src/cutopt/io.py (decision 44).
const PLAN_COLUMNS = [
  "board",
  "section",
  "stock_length",
  "label",
  "length",
  "offcut",
];
const SHOPPING_LIST_COLUMNS = ["section", "length", "quantity"];

function toCell(value) {
  const text = String(value ?? "");
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

function toCsv(columns, rows) {
  const lines = [
    columns,
    ...rows.map((row) => columns.map((column) => row[column])),
  ];
  return lines.map((cells) => cells.map(toCell).join(",") + "\r\n").join("");
}

export function planToCsv(boards) {
  const rows = [];
  for (const [boardIndex, board] of boards.entries()) {
    for (const [cutIndex, cut] of board.cuts.entries()) {
      rows.push({
        board: boardIndex + 1,
        section: board.section,
        stock_length: board.stock_length,
        label: cut.label,
        length: cut.length,
        offcut: cutIndex === 0 ? board.offcut : "",
      });
    }
  }
  return toCsv(PLAN_COLUMNS, rows);
}

export function shoppingListToCsv(shoppingList) {
  return toCsv(SHOPPING_LIST_COLUMNS, shoppingList);
}

export function validateRecords([header, ...rows], maxRows) {
  const columns = header?.cells.map((name) => name.trim()) ?? [];
  const missing = FIELDS.filter((field) => !columns.includes(field));
  if (missing.length > 0) {
    return { pieces: [], errors: [`Missing columns: ${missing.join(", ")}.`] };
  }
  if (rows.length < 1 || rows.length > maxRows) {
    return {
      pieces: [],
      errors: [
        `The file must have 1 to ${maxRows} pieces, it has ${rows.length}.`,
      ],
    };
  }

  const errors = [];
  const pieces = rows.map(({ line, cells }) => {
    const piece = {};
    for (const field of FIELDS) {
      piece[field] = (cells[columns.indexOf(field)] ?? "").trim();
      if (!CHECKS[field](piece[field])) {
        errors.push(`Line ${line}: ${field} is missing or invalid.`);
      }
    }
    return piece;
  });
  return { pieces, errors };
}
