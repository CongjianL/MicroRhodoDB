export interface AlignmentRow {
  name: string;
  start: number;
  sequence: string;
}

export function parseQueryAlignment(text: string, query: string): AlignmentRow[] {
  const rows: AlignmentRow[] = [];
  let row: AlignmentRow | undefined;
  for (const line of text.split(/\r?\n/)) {
    if (line.startsWith(">")) {
      const match = /^>(\S+)\|(query|bacteriorhodopsin|MRDB\d{6}) start=([1-9]\d*)$/.exec(line.trimEnd());
      if (match?.[1] !== query) {
        if (rows.length) break;
        continue;
      }
      row = { name: match[2], start: Number(match[3]), sequence: "" };
      rows.push(row);
    } else if (row) {
      row.sequence += line.trim();
    }
  }
  const length = rows[0]?.sequence.length;
  if (rows[0]?.name !== "query" || !length || new Set(rows.map((item) => item.name)).size !== rows.length
    || rows.some((item) => !Number.isSafeInteger(item.start) || item.sequence.length !== length || !/^[A-Za-z.-]+$/.test(item.sequence))) return [];
  return rows;
}

export function residueNumbers(row: AlignmentRow): (number | null)[] {
  let position = row.start;
  return Array.from(row.sequence, (residue) => residue === "." || residue === "-" ? null : position++);
}

export type AlignmentWindow = { start: number; end: number }; // zero-based, end exclusive

export function regionWindow(numbers: readonly (number | null)[], siteColumns: readonly number[],
  helix?: readonly [number, number], padding = 7): AlignmentWindow | null {
  const columns = [...siteColumns];
  if (helix) {
    numbers.forEach((number, i) => {
      if (number !== null && number >= helix[0] && number <= helix[1]) columns.push(i);
    });
  }
  const valid = columns.filter((column) => column >= 0 && column < numbers.length);
  if (!valid.length) return null;
  return { start: Math.max(0, Math.min(...valid) - padding), end: Math.min(numbers.length, Math.max(...valid) + padding + 1) };
}

export function alignedFasta(query: string, rows: readonly AlignmentRow[]): string {
  return rows.map((row) => `>${query}|${row.name} start=${row.start}\n${row.sequence}\n`).join("");
}
