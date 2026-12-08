import { describe, expect, it } from "vitest";
import { checkFasta, decodeFasta } from "../../src/lib/identifyFasta";

// Same valid query and cases as tests/test_identify_server.py.
const SEQ = "MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQAPILSRVGDGTQDNLSGAEK";
const fasta = (...records: [string, string][]) => records.map(([id, sequence]) => `>${id}\n${sequence}\n`).join("");
const many = (n: number) => fasta(...Array.from({ length: n }, (_, i): [string, string] => [`s${i}`, SEQ]));
const limits = { max_bytes: 1_000_000, max_sequences: 500, min_length: 30, max_length: 5000 };

describe("FASTA pre-check", () => {
  it.each([
    ["empty", "", "no_sequences"],
    ["blank", "\n\n", "no_sequences"],
    ["first line without a header", `${SEQ}\n`, "invalid_fasta"],
    ["empty ID", fasta(["", SEQ]), "empty_id"],
    ["spaces instead of an ID", fasta(["   ", SEQ]), "empty_id"],
    ["empty sequence", ">q1\n", "empty_sequence"],
    ["NUL in header", fasta(["a\x00b", SEQ]), "invalid_fasta"],
    ["form feed in header", fasta(["a\x0cb desc", SEQ]), "invalid_fasta"],
    ["escape in header", fasta(["a\x1bb", SEQ]), "invalid_fasta"],
    ["unicode line separator in header", fasta(["a\u2028", SEQ]), "invalid_fasta"],
    ["vertical tab in sequence", fasta(["a", SEQ.slice(0, 20) + "\x0b" + SEQ.slice(20)]), "invalid_residues"],
    ["NUL in sequence", fasta(["a", SEQ + "\x00"]), "invalid_residues"],
    ["too many sequences", many(501), "too_many_sequences"],
    ["short sequence", fasta(["short", "M".repeat(29)]), "sequence_too_short"],
    ["long sequence", fasta(["long", "M".repeat(5001)]), "sequence_too_long"],
    ["gaps", fasta(["gappy", SEQ.slice(0, 20) + "--" + SEQ.slice(20)]), "invalid_residues"],
    ["digits", fasta(["digits", SEQ + "12"]), "invalid_residues"],
    ["DNA", fasta(["dna", "ATGGCTAGCTAGGATCGATCGTAGCTAGCTAGCTAGGCTAGCTAGCGATCGA"]), "nucleotide_sequence"],
    ["RNA", fasta(["rna", "AUGGCUAGCUAGGAUCGAUCGUAGCUAGCUAGCUAGGCUAGCUAGCGAUCGA"]), "nucleotide_sequence"],
    ["repeated ID", fasta(["dup one", SEQ], ["dup two", SEQ]), "duplicate_id"],
    ["only stops", fasta(["stars", "***"]), "empty_sequence"],
    ["invalid UTF-16", fasta(["a\ud800", SEQ]), "invalid_fasta"],
  ])("rejects %s under the same rule as the server", (_, text, code) => {
    const result = checkFasta(text, limits);
    expect(result?.code).toBe(code);
    expect(result?.detail).not.toContain(SEQ);
  });

  it.each([
    ["inclusive length limits", fasta(["min", "M".repeat(30)], ["max", "M".repeat(5000)])],
    ["inclusive query limit", many(500)],
    ["tab in header", fasta(["q1\tdescription", SEQ])],
    ["CRLF, CR, leading and embedded blanks, lowercase and stops", `\r\n  >q1\r\na * m\t${SEQ.toLowerCase()}\r`],
    ["Unicode IDs separated by non-ASCII whitespace", fasta(["é😀\u00a0description", SEQ])],
    ["89% nucleotide letters", fasta(["q", "A".repeat(89) + "M".repeat(11)])],
  ])("accepts %s", (_, text) => expect(checkFasta(text, limits)).toBeNull());

  it("enforces the advertised bounds and leaves unadvertised bounds to the server", () => {
    const short = fasta(["short", "M".repeat(29)]);
    expect(checkFasta(short, null)).toBeNull();
    expect(checkFasta(short, { ...limits, min_length: 29 })).toBeNull();
    expect(checkFasta(many(501), { ...limits, max_sequences: 501 })).toBeNull();
    expect(checkFasta(fasta(["long", "M".repeat(5001)]), { ...limits, max_length: 5001 })).toBeNull();
    expect(checkFasta(short, { ...limits, min_length: 29, max_bytes: 1 })?.code).toBe("too_large");
  });

  it("measures the raw text in UTF-8 bytes and takes the exact limit", () => {
    const query = fasta(["q", SEQ]);
    const remaining = limits.max_bytes - query.length;
    const padded = query.replace(">q", ">q " + "é".repeat(Math.floor((remaining - 1) / 2)) + " ".repeat((remaining - 1) % 2));
    expect(new TextEncoder().encode(padded)).toHaveLength(limits.max_bytes);
    expect(checkFasta(padded, limits)).toBeNull();
    expect(checkFasta(padded + "\n", limits)?.code).toBe("too_large");
    expect(checkFasta(padded + "\n", { ...limits, max_bytes: limits.max_bytes + 1 })).toBeNull();
  });

  it("refuses invalid UTF-8 uploads and preserves a leading BOM for server parity", () => {
    expect(decodeFasta(Uint8Array.of(255, 254).buffer)).toBeNull();
    const text = "\uFEFF" + fasta(["q", SEQ]);
    expect(decodeFasta(new TextEncoder().encode(text).buffer)).toBe(text);
    expect(checkFasta(text, limits)?.code).toBe("invalid_fasta");
  });
});
