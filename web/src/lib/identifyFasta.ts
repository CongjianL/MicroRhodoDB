/** Submission limits reported by the identification server. */
export interface FastaLimits {
  max_bytes: number;
  max_sequences: number;
  min_length: number;
  max_length: number;
}

const CONTROL = /[\x00-\x08\x0a-\x1f\x7f-\x9f\u2028\u2029]/;
const BLANKS = /^[ \t]+|[ \t]+$/g;
const UTF8_ERROR = { code: "invalid_fasta", detail: "The FASTA is not UTF-8 text." };
export function fastaTooLarge(bytes: number) {
  return { code: "too_large", detail: `The FASTA exceeds ${bytes.toLocaleString("en-US")} bytes. Use the local option for larger batches.` };
}

type FastaIssue = { code: string; detail: string };
export type FastaSummary = { firstId: string; queries: number; residues: number };

export function checkFasta(text: string, limits: FastaLimits | null): FastaIssue | null {
  const result = inspectFasta(text, limits);
  return "code" in result ? result : null;
}

/** Keep the validation order in sync with the server so the same issue is shown first. */
export function inspectFasta(text: string, limits: FastaLimits | null): FastaIssue | FastaSummary {
  if (/[\uD800-\uDFFF]/u.test(text)) return UTF8_ERROR;
  if (limits && new TextEncoder().encode(text).length > limits.max_bytes) return fastaTooLarge(limits.max_bytes);

  const records: { header: string; lines: string[] }[] = [];
  // Only CR and LF end a line. Keeping other whitespace here lets the checks catch control characters.
  for (const raw of text.split(/\r\n?|\n/)) {
    const line = raw.replace(BLANKS, "");
    if (!line) continue;
    if (line.startsWith(">")) records.push({ header: line, lines: [] });
    else if (records.length) records[records.length - 1].lines.push(line.replace(/[ \t]+/g, ""));
    else return { code: "invalid_fasta", detail: "Start the FASTA with a header line (\u201c>ID …\u201d)." };
  }
  if (!records.length) return { code: "no_sequences", detail: "No FASTA sequences found." };
  if (limits && records.length > limits.max_sequences) {
    return { code: "too_many_sequences", detail: `Submit at most ${limits.max_sequences.toLocaleString("en-US")} sequences per job. Use the local option for larger batches.` };
  }
  const unsafe = records.findIndex(({ header }) => CONTROL.test(header));
  if (unsafe >= 0) return { code: "invalid_fasta", detail: `The header of sequence ${unsafe + 1} contains a control character.` };

  const ids = records.map(({ header }) => header.slice(1).match(/[^\p{White_Space}]+/u)?.[0] ?? "");
  const empty = ids.indexOf("");
  if (empty >= 0) return { code: "empty_id", detail: `The header of sequence ${empty + 1} needs a sequence ID.` };
  const seen = new Set<string>();
  const duplicates = new Set<string>();
  for (const id of ids) {
    if (seen.has(id)) duplicates.add(id);
    seen.add(id);
  }
  if (duplicates.size) {
    const names = [...duplicates].sort().slice(0, 10).map(queryName).join(", ");
    return { code: "duplicate_id", detail: `Use a unique ID for each sequence. The FASTA repeats ${names}.` };
  }
  let totalResidues = 0;
  for (const [i, { lines }] of records.entries()) {
    const sequence = lines.join("").toUpperCase();
    const name = queryName(ids[i]);
    if (/[^A-Z*]/.test(sequence)) {
      return { code: "invalid_residues", detail: `Sequence ${name} contains characters outside A–Z and *.` };
    }
    const residues = sequence.replace(/\*/g, "");
    if (!residues.length) return { code: "empty_sequence", detail: `Sequence ${name} has no residues.` };
    const bases = residues.match(/[ACGTUN]/g)?.length ?? 0;
    if (bases >= 0.9 * residues.length) {
      return { code: "nucleotide_sequence", detail: `Sequence ${name} looks like a nucleotide sequence. Submit translated protein sequences.` };
    }
    if (limits && residues.length < limits.min_length) {
      return { code: "sequence_too_short", detail: `Sequence ${name} needs at least ${limits.min_length.toLocaleString("en-US")} residues.` };
    }
    if (limits && residues.length > limits.max_length) {
      return { code: "sequence_too_long", detail: `Sequence ${name} exceeds ${limits.max_length.toLocaleString("en-US")} residues.` };
    }
    totalResidues += residues.length;
  }
  return { firstId: ids[0], queries: records.length, residues: totalResidues };
}

function queryName(id: string): string {
  const chars = Array.from(id);
  return JSON.stringify(chars.length > 60 ? chars.slice(0, 60).join("") + "…" : id);
}

export function decodeFasta(buffer: ArrayBuffer): string | null {
  try {
    // Preserve a leading BOM as the server's UTF-8 decoder does.
    return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(buffer);
  } catch {
    return null;
  }
}
