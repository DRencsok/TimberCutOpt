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
