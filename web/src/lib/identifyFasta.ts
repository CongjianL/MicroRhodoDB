/** Browser pre-check for the default limits in server/src/mrdb_server/fasta.py. */
export const FASTA_LIMITS = { bytes: 1_000_000, queries: 500, minLength: 30, maxLength: 5000 } as const;

const CONTROL = /[\x00-\x08\x0a-\x1f\x7f-\x9f\u2028\u2029]/;
const BLANKS = /^[ \t]+|[ \t]+$/g;
const UTF8_ERROR = { code: "invalid_fasta", detail: "The FASTA is not UTF-8 text." };
export const FASTA_TOO_LARGE = { code: "too_large", detail: "The FASTA exceeds 1 MB (1,000,000 bytes). Use the local option for larger batches." };

type FastaIssue = { code: string; detail: string };

/** Keep the validation order in sync with the server so the same issue is shown first. */
export function checkFasta(text: string): FastaIssue | null {
  if (/[\uD800-\uDFFF]/u.test(text)) return UTF8_ERROR;
  if (new TextEncoder().encode(text).length > FASTA_LIMITS.bytes) return FASTA_TOO_LARGE;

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
  if (records.length > FASTA_LIMITS.queries) {
    return { code: "too_many_sequences", detail: "Submit at most 500 sequences per job. Use the local option for larger batches." };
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
    if (residues.length < FASTA_LIMITS.minLength) {
      return { code: "sequence_too_short", detail: `Sequence ${name} needs at least 30 residues.` };
    }
    if (residues.length > FASTA_LIMITS.maxLength) {
      return { code: "sequence_too_long", detail: `Sequence ${name} exceeds 5,000 residues.` };
    }
  }
  return null;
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
