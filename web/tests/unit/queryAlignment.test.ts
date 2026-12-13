import { describe, expect, it } from "vitest";
import { alignedFasta, parseQueryAlignment, regionWindow, residueNumbers } from "../../src/lib/queryAlignment";

describe("query alignment FASTA", () => {
  const query = "sample|a";
  const block = `>${query}|query start=71\nDa.T-P\n>${query}|bacteriorhodopsin start=98\nD..TGP\n>${query}|MRDB000001 start=20\nDx.T-P\n`;

  it("reads the requested consecutive block, including headers with pipes, CRLF and wrapped rows", () => {
    const rows = parseQueryAlignment(`>other|query start=1\nAAAA\n${block.replace("Da.T-P", "Da.\nT-P")}>other2|query start=1\nBBBB\n`
      .replaceAll("\n", "\r\n"), query);
    expect(rows).toEqual([
      { name: "query", start: 71, sequence: "Da.T-P" },
      { name: "bacteriorhodopsin", start: 98, sequence: "D..TGP" },
      { name: "MRDB000001", start: 20, sequence: "Dx.T-P" },
    ]);
    expect(alignedFasta(query, rows)).toBe(block);
    expect(parseQueryAlignment(block, "sample")).toEqual([]);
    expect(parseQueryAlignment(block.replace("D..TGP", "D..T"), query)).toEqual([]);
    expect(parseQueryAlignment(block.replace("Dx.T-P", "Dx.<-P"), query)).toEqual([]);
  });

  it("counts inserts as residues and skips both gap types", () => {
    const [queryRow, reference] = parseQueryAlignment(block, query);
    expect(residueNumbers(queryRow)).toEqual([71, 72, null, 73, null, 74]);
    expect(residueNumbers(reference)).toEqual([98, null, null, 99, 100, 101]);
  });

  it("finds a padded helix/site window in alignment columns and clips to the block", () => {
    const [row] = parseQueryAlignment(block, query);
    const numbers = residueNumbers(row);
    expect(regionWindow(numbers, [3], [71, 72], 1)).toEqual({ start: 0, end: 5 });
    expect(regionWindow(numbers, [5], undefined, 1)).toEqual({ start: 4, end: 6 });
    expect(regionWindow(numbers, [2], undefined, 1)).toEqual({ start: 1, end: 4 }); // key column with a query gap
    expect(regionWindow(numbers, [999], [81, 89])).toBeNull();
  });
});
